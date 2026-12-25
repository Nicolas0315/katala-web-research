use super::*;
use candle_core::{DType, Device, Tensor};
use candle_nn::VarBuilder;
use candle_transformers::models::modernbert::{
    Config, ModernBert, ModernBertForSequenceClassification as Legacy,
};
use sha2::{Digest, Sha256};
use std::{fs, path::Path};
use tokenizers::Tokenizer;
fn read(dir: &Path, base: bool) -> Result<(Tokenizer, Config, VarBuilder<'static>)> {
    let mut tok = Tokenizer::from_file(dir.join("tokenizer.json")).map_err(|e| e.to_string())?;
    let mut config: Value = serde_json::from_slice(&fs::read(dir.join("config.json"))?)?;
    if !base {
        tok.with_truncation(Some(tokenizers::TruncationParams {
            max_length: 32,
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
        row.resize(width, tok.token_to_id("<pad>").unwrap_or(3));
    }
    Ok((
        Tensor::new(rows, &Device::Cpu)?,
        Tensor::from_vec(mask, (requests.len(), width), &Device::Cpu)?,
    ))
}
enum Encoder {
    Ruri(Box<ModernBert>),
    E5(Box<candle_transformers::models::bert::BertModel>),
}
type Deferred = (
    std::path::PathBuf,
    std::path::PathBuf,
    Vec<String>,
    std::sync::OnceLock<std::result::Result<Box<Models>, String>>,
);
pub struct Models {
    deferred: Option<Deferred>,
    directions: Vec<(Vec<f32>, Vec<f32>)>,
    weights: Vec<f32>,
    tok: Tokenizer,
    encoder: Encoder,
    reranker: Option<(Tokenizer, Classifier)>,
    vecs: Vec<f32>,
    adaptive: bool,
    secondary: Option<Box<Models>>,
    selective: Option<(Tokenizer, Classifier)>,
}
impl Models {
    fn vectors(&self, texts: &[String]) -> Result<Vec<Vec<f32>>> {
        let (x, m) = batch(
            &self.tok,
            &texts.iter().map(|s| (s.as_str(), None)).collect::<Vec<_>>(),
            64,
        )?;
        let mut y = match &self.encoder {
            Encoder::Ruri(model) => model.forward(&x, &m)?,
            Encoder::E5(model) => model.forward(&x, &x.zeros_like()?, Some(&m))?,
        }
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
        let choice = std::env::var("KWR_ENCODER").unwrap_or_else(|_| "ruri".into());
        if !matches!(choice.as_str(), "ruri" | "e5-small" | "hybrid" | "adaptive") {
            return Err("unknown KWR_ENCODER".into());
        }
        let mut model = Self::single(dir, cache, docs, choice == "e5-small", true)?;
        model.adaptive = choice == "adaptive";
        if model.adaptive {
            model.deferred = Some((dir.into(), cache.into(), docs.to_vec(), Default::default()));
        } else if choice == "hybrid" {
            model.secondary = Some(Box::new(Self::single(dir, cache, docs, true, false)?));
        }
        Ok(model)
    }
    fn single(
        dir: &Path,
        cache: &Path,
        docs: &[String],
        use_e5: bool,
        primary: bool,
    ) -> Result<Self> {
        let base = dir.join(if use_e5 { "e5-small" } else { "ruri-v3-30m" });
        let (tok, hidden, encoder) = if use_e5 {
            use candle_transformers::models::bert;
            let tok =
                Tokenizer::from_file(base.join("tokenizer.json")).map_err(|e| e.to_string())?;
            let cfg: bert::Config = serde_json::from_slice(&fs::read(base.join("config.json"))?)?;
            let weights =
                candle_core::safetensors::load(base.join("model.safetensors"), &Device::Cpu)?;
            let vb = VarBuilder::from_tensors(weights, DType::F32, &Device::Cpu);
            (
                tok,
                cfg.hidden_size,
                Encoder::E5(Box::new(bert::BertModel::load(vb, &cfg)?)),
            )
        } else {
            let (tok, cfg, vb) = read(&base, true)?;
            (
                tok,
                cfg.hidden_size,
                Encoder::Ruri(Box::new(ModernBert::load(vb, &cfg)?)),
            )
        };
        let reranker = if primary && std::env::var("KWR_XLM").as_deref() == Ok("1") {
            Some(multilingual(dir)?)
        } else if primary {
            let (pair, c, v) = read(&dir.join("japanese-reranker-tiny-v2"), false)?;
            Some((
                pair,
                if std::env::var_os("KWR_GUIDE").is_some() {
                    Classifier::load(v, &c)?
                } else {
                    Classifier::Legacy(Box::new(Legacy::load(v, &c)?))
                },
            ))
        } else {
            None
        };
        let mut s = Self {
            tok,
            encoder,
            reranker,
            deferred: None,
            directions: Vec::new(),
            weights: Vec::new(),
            adaptive: false,
            secondary: None,
            selective: if primary && std::env::var("KWR_SELECTIVE").as_deref() == Ok("1") {
                if std::env::var("KWR_XLM").as_deref() == Ok("1") {
                    return Err("choose one multilingual mode".into());
                }
                Some(multilingual(dir)?)
            } else {
                None
            },
            vecs: Vec::with_capacity(docs.len() * hidden),
        };
        fs::create_dir_all(cache)?;
        let mut key = Sha256::new();
        key.update(if use_e5 {
            "e5-passage64-v1"
        } else {
            "mean64-v2"
        });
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
                let rows = if use_e5 {
                    s.vectors(
                        &group
                            .iter()
                            .map(|d| format!("passage: {}", d.trim_start_matches("検索文書: ")))
                            .collect::<Vec<_>>(),
                    )?
                } else {
                    s.vectors(group)?
                };
                let mut tmp = tempfile::NamedTempFile::new_in(cache)?;
                serde_json::to_writer(&mut tmp, &rows)?;
                tmp.persist(file)?;
                rows
            };
            if rows.len() != group.len() || rows.iter().any(|r| r.len() != hidden) {
                return Err("invalid cache".into());
            }
            s.vecs.extend(rows.into_iter().flatten());
        }
        Ok(s)
    }
    pub fn score(
        &self,
        q: &str,
        score: &mut [f64],
        bilingual: bool,
    ) -> Result<(Vec<f64>, Vec<f64>)> {
        let (dense, aux) = if self.adaptive {
            let first = self.similarities(q)?;
            let extra = if uncertain(&first) {
                {
                    let enriched;
                    let query = if bilingual {
                        enriched = super::contracts::bilingual(q);
                        &enriched
                    } else {
                        q
                    };
                    let (dir, cache, docs, cell) = self.deferred.as_ref().ok_or("missing E5")?;
                    cell.get_or_init(|| {
                        Self::single(dir, cache, docs, true, false)
                            .map(Box::new)
                            .map_err(|e| e.to_string())
                    })
                    .as_ref()
                    .map_err(Clone::clone)?
                    .similarities(query)?
                }
            } else {
                Vec::new()
            };
            (first, extra)
        } else if let Some(other) = &self.secondary {
            std::thread::scope(|scope| -> Result<_> {
                let second = scope.spawn(|| other.similarities(q).map_err(|e| e.to_string()));
                let first = self.similarities(q)?;
                let aux = second.join().map_err(|_| "secondary encoder failed")??;
                Ok((first, aux))
            })?
        } else {
            (self.similarities(q)?, Vec::new())
        };
        let peak = score.iter().copied().fold(1., f64::max);
        for (i, (s, d)) in score.iter_mut().zip(&dense).enumerate() {
            *s = 0.045 * *s / peak + d + aux.get(i).map_or(0., |v| 0.30 * (v - 0.8));
        }
        Ok((dense, aux))
    }
    fn query_text(&self, q: &str) -> String {
        query_prefix(matches!(self.encoder, Encoder::E5(_)), q)
    }
    fn similarities(&self, q: &str) -> Result<Vec<f64>> {
        let v = self.vectors(&[self.query_text(q)])?.remove(0);

        let mut v = v;
        if !self.directions.is_empty() {
            let mut top: Vec<_> = self
                .directions
                .iter()
                .map(|(key, delta)| (dot(key, &v), delta))
                .collect();
            top.sort_by(|a, b| b.0.total_cmp(&a.0));
            for (sim, delta) in top.into_iter().take(4) {
                let weight = 0.12 * (sim - 0.55).max(0.);
                for (x, d) in v.iter_mut().zip(delta) {
                    *x += weight * d;
                }
            }
        }
        if !self.weights.is_empty() {
            if v.len() != self.weights.len() {
                return Err("invalid adapter dimension".into());
            }
            for (x, w) in v.iter_mut().zip(&self.weights) {
                *x *= w;
            }
            let norm = dot(&v, &v).sqrt().max(1e-8);
            for x in &mut v {
                *x /= norm;
            }
        }
        let dense: Vec<_> = self
            .vecs
            .chunks_exact(v.len())
            .map(|row| f64::from(dot(row, &v)))
            .collect();

        Ok(dense)
    }
    pub fn refine(
        &self,
        q: &str,
        docs: &[String],
        sources: &[(String, String, String)],
        hits: &mut [(usize, f64)],
        guide: Option<&guide::Guide>,
    ) -> Result<()> {
        if hits.is_empty() {
            return Ok(());
        }
        let mut entries = hits
            .iter()
            .map(|(i, _)| (q, Some(docs[*i].as_str())))
            .collect::<Vec<_>>();
        // Keep a separate evidence view so generated intents cannot fill the entire pair.
        let n = hits.len();
        for (id, _) in hits.iter().take(3) {
            entries.push((q, Some(sources[*id].2.as_str())));
        }
        let (pair, rank) = self.reranker.as_ref().ok_or("missing reranker")?;
        let (x, m) = batch(pair, &entries, 32)?;
        let logits = rank.forward(&x, &m)?.flatten_all()?.to_vec1::<f32>()?;
        for (i, (id, s)) in hits.iter_mut().enumerate() {
            let v = match logits.get(n + i) {
                Some(raw) => 0.75 * logits[i] + 0.25 * raw,
                None => logits[i],
            };
            let scale = guide
                .filter(|_| !matches!(rank, Classifier::Multilingual(_)))
                .and_then(|g| g.scales.get(pairwise::family(&sources[*id].0)))
                .copied()
                .unwrap_or(1.);
            *s += if guide.is_some() {
                0.0045 * scale * f64::from(v)
            } else {
                0.009 * f64::from(v)
            }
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

fn uncertain(scores: &[f64]) -> bool {
    let (mut top, mut second) = (f64::NEG_INFINITY, f64::NEG_INFINITY);
    for &x in scores {
        if x > top {
            second = top;
            top = x;
        } else if x > second {
            second = x;
        }
    }
    scores.len() > 1 && top - second < 0.004
}
#[test]
fn dense_margin_gate() {
    assert!(uncertain(&[0.71, 0.2, 0.711]));
    assert!(!uncertain(&[0.2, 0.6]));
    assert!(!uncertain(&[]));
}

impl Models {
    pub fn adapt(&mut self, docs: &[(String, String, String)], path: &Path) -> Result<()> {
        let pairs: Vec<[String; 3]> = serde_json::from_reader(fs::File::open(path)?)?;
        let ids = docs
            .iter()
            .enumerate()
            .map(|(i, d)| (metrics::canonical(&d.0), i))
            .collect::<std::collections::HashMap<_, _>>();
        if pairs.is_empty() {
            return Err("empty contrast set".into());
        }
        for chunk in pairs.chunks(16) {
            let texts = chunk
                .iter()
                .map(|p| self.query_text(&positive(&p[0])))
                .collect::<Vec<_>>();
            for (v, p) in self.vectors(&texts)?.iter().zip(chunk) {
                let offset = |s: &str| {
                    ids.get(metrics::canonical(s))
                        .map(|i| i * v.len())
                        .ok_or("unknown training page")
                };
                let a = offset(&p[1])?;
                let b = offset(&p[2])?;
                if a == b {
                    return Err("duplicate contrast".into());
                }
                if std::env::var("KWR_RANK30").as_deref() == Ok("1") && self.directions.len() < 2048
                {
                    let delta = (0..v.len())
                        .map(|i| self.vecs[a + i] - self.vecs[b + i])
                        .collect();
                    self.directions.push((v.clone(), delta));
                }
                if self.weights.is_empty() {
                    self.weights = vec![1.; v.len()];
                }
                for (i, w) in self.weights.iter_mut().enumerate() {
                    *w =
                        (*w + 2.0 * v[i] * (self.vecs[a + i] - self.vecs[b + i])).clamp(0.65, 1.35);
                }
            }
        }
        Ok(())
    }
}

fn query_prefix(e5: bool, q: &str) -> String {
    if e5 {
        format!("query: {q}")
    } else {
        format!("検索クエリ: {q}")
    }
}
#[test]
fn encoder_specific_query_format() {
    assert_eq!(query_prefix(true, "検索"), "query: 検索");
    assert_eq!(query_prefix(false, "検索"), "検索クエリ: 検索");
}

pub struct Frozen(Tokenizer, Classifier);
impl Frozen {
    pub fn load(dir: &Path) -> Result<Self> {
        let (tok, c, v) = read(&dir.join("japanese-reranker-tiny-v2"), false)?;
        Ok(Self(tok, Classifier::load(v, &c)?))
    }
    pub fn score(&self, q: &str, ids: &[usize], views: &[String]) -> Result<Vec<f64>> {
        let pairs = ids
            .iter()
            .map(|&i| (q, Some(views[i].as_str())))
            .collect::<Vec<_>>();
        let (x, m) = batch(&self.0, &pairs, 32)?;
        let values = self.1.forward(&x, &m)?.flatten_all()?.to_vec1::<f32>()?;
        if values.len() != ids.len() || values.iter().any(|x| !x.is_finite()) {
            return Err("invalid scores".into());
        }
        Ok(values.into_iter().map(f64::from).collect())
    }
}

// Candle's classification wrapper applies softmax over the label axis.
// A scalar reranker needs its pre-softmax regression score.
enum Classifier {
    Multilingual(
        Box<candle_transformers::models::xlm_roberta::XLMRobertaForSequenceClassification>,
    ),
    Legacy(Box<Legacy>),
    Scalar(Box<Scalar>),
}
struct Scalar {
    encoder: ModernBert,
    dense: candle_nn::Linear,
    norm: candle_nn::LayerNorm,
    output: candle_nn::Linear,
}
impl Classifier {
    fn load(v: VarBuilder<'static>, c: &Config) -> Result<Self> {
        let h = c.hidden_size;
        Ok(Self::Scalar(Box::new(Scalar {
            encoder: ModernBert::load(v.clone(), c)?,
            dense: candle_nn::linear_no_bias(h, h, v.pp("head.dense"))?,
            norm: candle_nn::layer_norm_no_bias(h, c.layer_norm_eps, v.pp("head.norm"))?,
            output: candle_nn::linear(h, 1, v.pp("classifier"))?,
        })))
    }
    fn forward(&self, x: &Tensor, m: &Tensor) -> candle_core::Result<Tensor> {
        use candle_core::IndexOp;
        match self {
            Self::Multilingual(model) => model.forward(x, m, &x.zeros_like()?),
            Self::Legacy(model) => model.forward(x, m),
            Self::Scalar(model) => model
                .encoder
                .forward(x, m)?
                .i((.., 0, ..))?
                .contiguous()?
                .apply(&model.dense)?
                .gelu_erf()?
                .apply(&model.norm)?
                .apply(&model.output),
        }
    }
}

fn multilingual(dir: &Path) -> Result<(Tokenizer, Classifier)> {
    let dir = dir.join("mmarco-mMiniLMv2-L12-H384-v1");
    let mut tok = Tokenizer::from_file(dir.join("tokenizer.json")).map_err(|e| e.to_string())?;
    tok.with_truncation(Some(tokenizers::TruncationParams {
        max_length: 32,
        ..Default::default()
    }))
    .map_err(|e| e.to_string())?;
    let config = serde_json::from_slice(&fs::read(dir.join("config.json"))?)?;
    let tensors = candle_core::safetensors::load(dir.join("model.safetensors"), &Device::Cpu)?;
    let vb = VarBuilder::from_tensors(tensors, DType::F32, &Device::Cpu);
    Ok((
        tok,
        Classifier::Multilingual(Box::new(
            candle_transformers::models::xlm_roberta::XLMRobertaForSequenceClassification::new(
                1, &config, vb,
            )?,
        )),
    ))
}
fn close_leaders(hits: &[(usize, f64)]) -> bool {
    hits.len() >= 2 && (hits[0].1 - hits[1].1).abs() < 0.002
}
impl Models {
    pub fn resolve_tie(
        &self,
        q: &str,
        views: &[String],
        hits: &mut [(usize, f64)],
        related: bool,
    ) -> Result<bool> {
        let Some((tok, model)) = &self.selective else {
            return Ok(false);
        };
        if !close_leaders(hits)
            && !(related && hits.len() >= 2 && (hits[0].1 - hits[1].1).abs() < 0.012)
        {
            return Ok(false);
        }
        let batch_rows = hits[..2]
            .iter()
            .map(|(i, _)| (q, Some(views[*i].as_str())))
            .collect::<Vec<_>>();
        let (x, m) = batch(tok, &batch_rows, 32)?;
        let scores = model.forward(&x, &m)?.flatten_all()?.to_vec1::<f32>()?;
        if scores.len() != 2 || scores.iter().any(|x| !x.is_finite()) {
            return Err("invalid multilingual logits".into());
        }
        let change =
            (if related { 0.007 } else { 0.0015 }) * f64::from((scores[0] - scores[1]).tanh());
        order_pair(hits, change);
        Ok(true)
    }
}
#[test]
fn selective_only_for_close_leaders() {
    assert!(!close_leaders(&[(1, 1.)]));
    assert!(!close_leaders(&[(1, 1.), (2, 0.95)]));
    assert!(close_leaders(&[(1, 1.), (2, 0.999)]));
}

// The second model decides only which document occupies each leading slot.
// Preserve calibrated scores at the boundary with unscored documents.
fn order_pair(hits: &mut [(usize, f64)], change: f64) {
    if hits[1].1 - change > hits[0].1 + change {
        let (a, b) = hits.split_at_mut(1);
        std::mem::swap(&mut a[0].0, &mut b[0].0);
    }
}
#[test]
fn tie_cannot_promote_unscored_third() {
    let mut hits = [(1, 1.0), (2, 0.9999), (3, 0.9998)];
    order_pair(&mut hits, -0.0014);
    assert_eq!(hits, [(2, 1.0), (1, 0.9999), (3, 0.9998)]);
}
