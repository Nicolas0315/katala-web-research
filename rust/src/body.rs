//! Pairwise logistic ranking on excerpt, title and intent overlap.
use super::*;
use serde::{Deserialize, Serialize};
use std::{collections::HashMap, fs::File, path::PathBuf};
type Features = [f64; 5];
#[derive(Default, Serialize, Deserialize)]
pub struct Model {
    weights: Features,
}
pub struct Passage {
    words: HashSet<String>,
    lead: HashSet<String>,
    title: HashSet<String>,
    goal: intent::Goal,
}
impl Passage {
    pub fn new(title: &str, excerpt: &str) -> Self {
        let terms = |s: &str| native_search::tokens(s).into_iter().collect();
        Self {
            words: terms(excerpt),
            lead: terms(&excerpt.chars().take(90).collect::<String>()),
            title: terms(title),
            goal: intent::Goal::parse(excerpt),
        }
    }
    fn features(&self, keys: &[String], goal: intent::Goal) -> Features {
        let mut x = [0.; 5];
        for k in keys {
            if self.words.contains(k) {
                x[0] += 1.;
                if k.chars().count() >= 3 {
                    x[1] += 1.;
                }
            }
            if self.lead.contains(k) {
                x[2] += 1.;
            }
            if self.title.contains(k) {
                x[3] += 1.;
            }
        }
        for v in &mut x[..4] {
            *v /= keys.len().max(1) as f64;
        }
        x[4] = goal.affinity(self.goal) * 10.;
        x
    }
}
impl Model {
    pub fn predict(&self, p: &Passage, keys: &[String], goal: intent::Goal) -> f64 {
        self.weights
            .iter()
            .zip(p.features(keys, goal))
            .map(|(w, x)| w * x)
            .sum::<f64>()
    }
    fn fit(rows: &[Features]) -> Self {
        let mut w = [0.; 5];
        for _ in 0..40 {
            for x in rows {
                let diff: f64 = w.iter().zip(x).map(|(a, b)| a * b).sum();
                for (a, b) in w.iter_mut().zip(x) {
                    *a += 0.04 * (b / (1. + diff.exp()) - 0.005 * *a);
                }
            }
        }
        Self { weights: w }
    }
}
#[derive(Deserialize)]
struct Label {
    id: String,
    query: String,
    gold: Vec<String>,
}
#[derive(Deserialize)]
struct Trace {
    id: String,
    urls: Vec<String>,
}
pub fn train(by_domain: bool, first: bool, paths: Vec<PathBuf>) -> Result<()> {
    if paths.len() < 3 || paths.len().is_multiple_of(2) {
        return Err("fit-body CORPUS LABELS TRACE ...".into());
    }
    let mut docs = HashMap::new();
    for line in BufReader::new(File::open(&paths[0])?).lines() {
        let r: Value = serde_json::from_str(&line?)?;
        let Some(r) = native_search::snapshot_doc(&r) else {
            continue;
        };
        let u = r["url"].as_str().ok_or("missing URL")?;
        let text = r["content"]
            .as_str()
            .or_else(|| r["summary"].as_str())
            .ok_or("missing body")?;
        docs.entry(metrics::canonical(u).to_owned())
            .or_insert_with(|| {
                (
                    r["title"].as_str().unwrap_or(u).to_owned(),
                    text.chars().take(360).collect::<String>(),
                )
            });
    }
    let mut pairs = Vec::new();
    let mut groups = std::collections::BTreeMap::<String, Vec<Features>>::new();
    for chunk in paths[1..].chunks_exact(2) {
        let labels: Vec<Label> = serde_json::from_reader(File::open(&chunk[0])?)?;
        let rows: Vec<Trace> = serde_json::from_reader(File::open(&chunk[1])?)?;
        if labels.is_empty() || rows.is_empty() || !rows.len().is_multiple_of(labels.len()) {
            return Err("invalid training trace".into());
        }
        if (first || by_domain)
            && rows
                .iter()
                .zip(rows.iter().skip(labels.len()))
                .any(|(a, b)| a.id != b.id || a.urls != b.urls)
        {
            return Err("inconsistent rounds".into());
        }
        for (l, r) in labels.into_iter().zip(rows) {
            if l.id != r.id {
                return Err("training id mismatch".into());
            }
            let query = positive(&l.query);
            let mut keys = native_search::tokens(&query);
            keys.sort();
            keys.dedup();
            let goal = intent::Goal::parse(&query);
            let feature = |url: &str| -> Result<Features> {
                let (title, text) = docs
                    .get(metrics::canonical(url))
                    .ok_or("training URL absent")?;
                Ok(Passage::new(title, text).features(&keys, goal))
            };
            let start = pairs.len();
            let good = feature(l.gold.first().ok_or("missing label")?)?;
            if first {
                if let Some(url) = r.urls.first().filter(|u| !learn::accepted(&l.gold, u)) {
                    let other = feature(url)?;
                    pairs.push(std::array::from_fn(|i| good[i] - other[i]));
                }
                continue;
            }
            let mut before_gold = true;
            for url in r.urls.iter().take(5) {
                if learn::accepted(&l.gold, url) {
                    before_gold = false;
                    continue;
                }
                let other = feature(url)?;
                let diff = std::array::from_fn(|i| good[i] - other[i]);
                pairs.push(diff);
                if before_gold {
                    pairs.push(diff);
                }
            }
            if by_domain {
                let u = url::Url::parse(&l.gold[0])?;
                let host = u
                    .host_str()
                    .ok_or("host")?
                    .trim_start_matches("www.")
                    .to_owned();
                groups
                    .entry(host)
                    .or_default()
                    .extend_from_slice(&pairs[start..]);
            }
        }
    }
    if pairs.is_empty() {
        return Err("no negative examples".into());
    }
    if by_domain {
        let models = groups
            .into_iter()
            .filter(|(_, v)| v.len() >= 12)
            .map(|(h, v)| (h, Model::fit(&v)))
            .collect::<std::collections::BTreeMap<_, _>>();
        if models.is_empty() {
            return Err("not enough domain pairs".into());
        }
        serde_json::to_writer(std::io::stdout().lock(), &models)?;
        return Ok(());
    }
    eprintln!("{} training pairs", pairs.len());
    serde_json::to_writer(std::io::stdout().lock(), &Model::fit(&pairs))?;
    Ok(())
}
#[test]
fn training_prefers_relevant_passage() {
    let m = Model::fit(&[[0.8, 0.3, 0.7, 0.1, 0.2]; 8]);
    let q = "接続を閉じる";
    let keys = native_search::tokens(q);
    let goal = intent::Goal::parse(q);
    assert!(
        m.predict(&Passage::new("", q), &keys, goal)
            > m.predict(&Passage::new("", "画面表示"), &keys, goal)
    );
}
