use super::*;
use candle_core::{DType, Device, Tensor};
use candle_nn::VarBuilder;
use candle_transformers::models::modernbert::{
    Config, ModernBert, ModernBertForSequenceClassification as Classifier,
};
use sha2::{Digest, Sha256};
use std::{fs, path::Path};
use tokenizers::Tokenizer;
fn read(dir: &Path, base: bool) -> Result<(Tokenizer, Config, VarBuilder<'static>)> {
    let mut tok = Tokenizer::from_file(dir.join("tokenizer.json")).map_err(|e| e.to_string())?;
    let mut config: Value = serde_json::from_slice(&fs::read(dir.join("config.json"))?)?;
    if !base {
        tok.with_truncation(Some(tokenizers::TruncationParams {
            max_length: 40,
            ..Default::default()
        }))
        .map_err(|e| e.to_string())?;
        config["label2id"] = json!({"LABEL_0":"0"});
    }
    let cfg: Config = serde_json::from_value(config)?;
    let tensors = candle_core::safetensors::load(dir.join("model.safetensors"), &Device::Cpu)?;
    let vb = VarBuilder::from_tensors(
        if base {
            tensors
                .into_iter()
                .map(|(k, v)| (format!("model.{k}"), v))
                .collect()
        } else {
            tensors
        },
        DType::F32,
        &Device::Cpu,
    );
    Ok((tok, cfg, vb))
}
fn batch(
    tok: &Tokenizer,
    requests: &[(&str, Option<&str>)],
    limit: usize,
) -> Result<(Tensor, Tensor)> {
    let mut rows = Vec::new();
    for &(q, doc) in requests {
        let enc = match doc {
            Some(d) => tok.encode((q, d), true),
            None => tok.encode(q, true),
        }
        .map_err(|e| e.to_string())?;
        let mut ids = enc.get_ids().to_vec();
        if ids.len() > limit {
            ids[limit - 1] = *ids.last().unwrap();
            ids.truncate(limit)
        }
        rows.push(ids);
    }
    let width = rows.iter().map(Vec::len).max().ok_or("empty batch")?;
    let mut mask = Vec::new();
    for row in &mut rows {
        mask.extend((0..width).map(|i| u32::from(i < row.len())));
        row.resize(width, 3);
    }
    Ok((
        Tensor::new(rows, &Device::Cpu)?,
        Tensor::from_vec(mask, (requests.len(), width), &Device::Cpu)?,
    ))
}
pub struct Models {
    tok: Tokenizer,
    encoder: ModernBert,
    pair: Tokenizer,
    rank: Classifier,
    vecs: Vec<Vec<f32>>,
}
impl Models {
    fn vectors(&self, texts: &[String]) -> Result<Vec<Vec<f32>>> {
        let (x, m) = batch(
            &self.tok,
            &texts.iter().map(|s| (s.as_str(), None)).collect::<Vec<_>>(),
            64,
        )?;
        let mut y = self
            .encoder
            .forward(&x, &m)?
            .broadcast_mul(&m.unsqueeze(2)?.to_dtype(DType::F32)?)?
            .sum(1)?
            .to_vec2::<f32>()?;
        for row in &mut y {
            let n = row.iter().map(|x| x * x).sum::<f32>().sqrt();
            if !n.is_finite() || n == 0. {
                return Err("bad vector".into());
            }
            for x in row {
                *x /= n
            }
        }
        Ok(y)
    }
    pub fn load(dir: &Path, cache: &Path, docs: &[String]) -> Result<Self> {
        let base = dir.join("ruri-v3-30m");
        let (tok, cfg, vb) = read(&base, true)?;
        let encoder = ModernBert::load(vb, &cfg)?;
        let (pair, c, v) = read(&dir.join("japanese-reranker-tiny-v2"), false)?;
        let rank = Classifier::load(v, &c)?;
        let mut s = Self {
            tok,
            encoder,
            pair,
            rank,
            vecs: vec![],
        };
        fs::create_dir_all(cache)?;
        let mut key = Sha256::new();
        key.update(b"mean64-v2");
        for f in ["config.json", "tokenizer.json", "model.safetensors"] {
            key.update(fs::read(base.join(f))?)
        }
        for group in docs.chunks(16) {
            let mut h = key.clone();
            h.update(serde_json::to_vec(group)?);
            let file = cache.join(format!("{:x}.json", h.finalize()));
            let rows: Vec<Vec<f32>> = if file.exists() {
                serde_json::from_slice(&fs::read(file)?)?
            } else {
                let rows = s.vectors(group)?;
                let mut tmp = tempfile::NamedTempFile::new_in(cache)?;
                serde_json::to_writer(&mut tmp, &rows)?;
                tmp.persist(file)?;
                rows
            };
            if rows.len() != group.len() || rows.iter().any(|r| r.len() != cfg.hidden_size) {
                return Err("invalid cache".into());
            }
            s.vecs.extend(rows);
        }
        Ok(s)
    }
    pub fn score(&self, q: &str, score: &mut [f64]) -> Result<()> {
        let v = self.vectors(&[format!("検索クエリ: {q}")])?.remove(0);
        let peak = score.iter().copied().fold(1., f64::max);
        for (s, row) in score.iter_mut().zip(&self.vecs) {
            *s = 0.045 * *s / peak + f64::from(dot(row, &v));
        }
        Ok(())
    }
    pub fn refine(&self, q: &str, docs: &[String], hits: &mut [(usize, f64)]) -> Result<()> {
        if hits.is_empty() {
            return Ok(());
        }
        let entries = hits
            .iter()
            .map(|(i, _)| (q, Some(docs[*i].as_str())))
            .collect::<Vec<_>>();
        let (x, m) = batch(&self.pair, &entries, 40)?;
        let logits = self.rank.forward(&x, &m)?.flatten_all()?.to_vec1::<f32>()?;
        for ((_, s), v) in hits.iter_mut().zip(logits) {
            *s += 0.009 * f64::from(v)
        }
        Ok(())
    }
}

#[test]
#[ignore = "requires local reranker weights in KWR_MODELS"]
fn long_query_retains_document_tokens() -> Result<()> {
    let dir = std::path::PathBuf::from(std::env::var_os("KWR_MODELS").unwrap());
    let (tok, _, _) = read(&dir.join("japanese-reranker-tiny-v2"), false)?;
    let q = "検索したい文章".repeat(60);
    let (x, _) = batch(&tok, &[(&q, Some("犬")), (&q, Some("海"))], 64)?;
    let rows = x.to_vec2::<u32>()?;
    assert_ne!(rows[0], rows[1]);
    Ok(())
}

// Separate lanes let the compiler vectorize without fast-math.
fn dot(a: &[f32], b: &[f32]) -> f32 {
    let (x, xt) = a.as_chunks::<8>();
    let (y, yt) = b.as_chunks::<8>();
    let mut lanes = [0f32; 8];
    for (l, r) in x.iter().zip(y) {
        for j in 0..8 {
            lanes[j] += l[j] * r[j];
        }
    }
    lanes.iter().sum::<f32>() + xt.iter().zip(yt).map(|(l, r)| l * r).sum::<f32>()
}
#[test]
fn tail_contributes_to_similarity() {
    assert_eq!(dot(&[1.; 13], &[2.; 13]), 26.);
}
