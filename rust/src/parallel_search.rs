//! Independent term index and sparse contrasts from prior incorrect leaders.
use super::*;
use std::collections::{BTreeMap, BTreeSet, HashMap};
#[derive(Default)]
pub struct Channel {
    postings: HashMap<String, Vec<(usize, f64)>>,
    lengths: Vec<f64>,
    contrasts: HashMap<String, BTreeMap<String, f64>>,
    paths: Vec<Vec<String>>,
}
fn route(url: &str) -> Vec<String> {
    let mut v = native_search::tokens(&url.rsplit('/').take(3).collect::<Vec<_>>().join("/"));
    v.retain(|s| {
        s.len() >= 3
            && !matches!(
                s.as_str(),
                "html" | "docs" | "reference" | "www" | "org" | "com"
            )
    });
    v.sort();
    v.dedup();
    v
}
impl Channel {
    pub fn add(&mut self, url: &str, title: &str, body: &str) {
        let id = self.lengths.len();
        self.paths.push(route(url));
        let mut counts = HashMap::new();
        for (text, weight) in [(body, 1.), (title, 3.)] {
            for word in native_search::tokens(text) {
                if !word.is_ascii() || word.len() > 2 {
                    *counts.entry(word).or_insert(0.) += weight;
                }
            }
        }
        self.lengths.push(counts.len().max(1) as f64);
        for (term, n) in counts {
            self.postings.entry(term).or_default().push((id, n));
        }
    }
    pub fn train(&mut self, pairs: Vec<[String; 3]>) {
        for [query, good, bad] in pairs {
            let a = route(&good);
            let b = route(&bad);
            for term in native_search::tokens(&positive(&query))
                .into_iter()
                .collect::<BTreeSet<_>>()
            {
                let weights = self.contrasts.entry(term).or_default();
                for (path, other, sign) in [(&a, &b, 1.), (&b, &a, -1.)] {
                    for token in path {
                        if !other.contains(token) {
                            *weights.entry(token.clone()).or_default() += sign;
                        }
                    }
                }
            }
        }
    }
    pub fn retrieve(&self, q: &str) -> Vec<(usize, f64)> {
        if self.lengths.is_empty() {
            return vec![];
        }
        let mut keys = native_search::tokens(q);
        for (jp, en) in [
            ("有効期限", "expire ttl"),
            ("文字列", "string"),
            ("キー", "key"),
            ("削除", "delete remove"),
            ("追加", "add append"),
            ("一覧", "list"),
            ("依存", "dependencies dependency"),
            ("パッケージ", "package"),
            ("インストール", "install"),
            ("公開", "publish"),
            ("配列", "array"),
            ("コンテナ", "container"),
            ("イメージ", "image"),
            ("ビルド", "build"),
            ("非同期", "async"),
            ("待機", "wait"),
            ("型", "type"),
            ("状態", "state status"),
            ("接続", "connection connect"),
            ("実行", "run execute"),
            ("取得", "get return"),
            ("設定", "configuration config"),
        ] {
            if q.contains(jp) {
                keys.extend(en.split_whitespace().map(String::from))
            }
        }
        keys.sort();
        keys.dedup();
        let n = self.lengths.len() as f64;
        let avg = self.lengths.iter().sum::<f64>() / n;
        let mut scores = vec![0.; self.lengths.len()];
        for word in keys {
            if let Some(list) = self.postings.get(&word) {
                let idf = ((n + 1.) / (list.len() as f64 + 0.5)).ln();
                for &(id, f) in list {
                    scores[id] +=
                        idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * self.lengths[id] / avg));
                }
            }
        }
        let mut out: Vec<_> = scores
            .into_iter()
            .enumerate()
            .filter(|x| x.1 > 0.)
            .collect();
        let cmp = |a: &(usize, f64), b: &(usize, f64)| b.1.total_cmp(&a.1).then(a.0.cmp(&b.0));
        if out.len() > 16 {
            out.select_nth_unstable_by(16, cmp);
            out.truncate(16)
        }
        out.sort_by(cmp);
        out
    }
    pub fn rank(&self, q: &str, hits: &mut [(usize, f64)]) {
        if self.contrasts.is_empty() {
            return;
        }
        let mut deltas = BTreeMap::new();
        for k in native_search::tokens(q)
            .into_iter()
            .collect::<BTreeSet<_>>()
        {
            if let Some(ws) = self.contrasts.get(&k) {
                for (t, v) in ws {
                    if *v != 0. {
                        *deltas.entry(t).or_insert(0.) += v.signum();
                    }
                }
            }
        }
        for (id, s) in hits {
            let value = self.paths[*id]
                .iter()
                .filter_map(|k| deltas.get(k))
                .sum::<f64>();
            *s += 0.004 * value.clamp(-6., 6.);
        }
    }
}
pub fn mine(paths: Vec<std::path::PathBuf>) -> Result<()> {
    if paths.is_empty() || !paths.len().is_multiple_of(2) {
        return Err("expected LABELS TRACE pairs".into());
    }
    let mut out = BTreeSet::new();
    for files in paths.chunks_exact(2) {
        let labels: Vec<Value> = serde_json::from_reader(std::fs::File::open(&files[0])?)?;
        let traces: Vec<Value> = serde_json::from_reader(std::fs::File::open(&files[1])?)?;
        for row in labels {
            let id = row["id"].as_str().ok_or("missing id")?;
            let trace = traces
                .iter()
                .find(|r| r["id"] == id)
                .ok_or("missing trace")?;
            let gold: Vec<String> = serde_json::from_value(row["gold"].clone())?;
            let target = gold.first().ok_or("empty gold")?;
            let q = row["query"].as_str().ok_or("missing query")?;
            let origin = url::Url::parse(target)?.origin();
            for r in trace["urls"].as_array().ok_or("missing results")? {
                let candidate = r.as_str().ok_or("missing URL")?;
                if learn::accepted(&gold, candidate) {
                    break;
                }
                if url::Url::parse(candidate)?.origin() == origin {
                    out.insert([q.to_string(), target.clone(), candidate.to_owned()]);
                    break;
                }
            }
        }
    }
    if out.is_empty() {
        return Err("no hard negatives".into());
    }
    serde_json::to_writer(std::io::stdout().lock(), &out)?;
    Ok(())
}
#[test]
fn independent_terms_and_contrast() {
    let mut c = Channel::default();
    c.add("/append", "append", "string");
    c.add("/delete", "delete", "key");
    assert_eq!(c.retrieve("文字列を追加")[0].0, 0);
    c.train(vec![["追加".into(), "/append".into(), "/delete".into()]]);
    let mut h = [(0, 0.), (1, 0.)];
    c.rank("追加", &mut h);
    assert!(h[0].1 > h[1].1);
}

#[test]
fn cancelled_contrast_is_neutral() {
    let mut c = Channel::default();
    let a = "https://example.org/alpha";
    let b = "https://example.org/bravo";
    c.add(a, "", "");
    c.train(vec![
        ["query".into(), a.into(), b.into()],
        ["query".into(), b.into(), a.into()],
    ]);
    let mut hits = [(0, 1.)];
    c.rank("query", &mut hits);
    assert_eq!(hits[0].1, 1.);
}
