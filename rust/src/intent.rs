//! Supervised character n-gram classifier for operation descriptions.
//! A domain vote can promote an existing match, never exclude one.
use super::*;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Deserialize)]
struct Example {
    query: String,
    url: String,
}

#[derive(Default, Serialize, Deserialize)]
pub struct Model {
    domains: Vec<String>,
    counts: BTreeMap<String, BTreeMap<usize, usize>>,
}
impl Model {
    fn train(rows: Vec<Example>) -> Result<Self> {
        let mut m = Self::default();
        for x in rows {
            let u = url::Url::parse(&x.url)?;
            let host = u.host_str().ok_or("missing host")?;
            let id = m.domains.iter().position(|x| x == host).unwrap_or_else(|| {
                m.domains.push(host.into());
                m.domains.len() - 1
            });
            for t in native_search::tokens(&positive(&x.query))
                .into_iter()
                .collect::<HashSet<_>>()
            {
                *m.counts.entry(t).or_default().entry(id).or_default() += 1;
            }
        }
        if m.domains.is_empty() {
            return Err("empty training set".into());
        }
        Ok(m)
    }
    pub fn predict(&self, keys: &[String]) -> Option<(&str, f64)> {
        let mut votes = vec![0.; self.domains.len()];
        let mut total = 0.;
        for key in keys {
            if let Some(row) = self.counts.get(key) {
                let n: f64 = row.values().map(|v| *v as f64).sum();
                let weight = if key.chars().count() >= 3 { 2. } else { 1. } / (1. + n / 40.);
                for (&id, &c) in row {
                    *votes.get_mut(id)? += weight * c as f64 / n;
                }
                total += weight;
            }
        }
        if total < 2. {
            return None;
        }
        let (i, &top) = votes.iter().enumerate().max_by(|a, b| a.1.total_cmp(b.1))?;
        votes[i] = 0.;
        let margin = (top - votes.into_iter().fold(0., f64::max)) / total;
        (margin > 0.08).then_some((&self.domains[i], margin.min(0.6)))
    }
}
pub fn fit(path: &std::path::Path) -> Result<()> {
    let model = Model::train(serde_json::from_reader(std::fs::File::open(path)?)?)?;
    serde_json::to_writer(std::io::stdout().lock(), &model)?;
    Ok(())
}
#[test]
fn intent_abstains_on_unseen_terms() {
    let m = Model::train(vec![Example {
        query: "画像を圧縮".into(),
        url: "https://example.org/a".into(),
    }])
    .unwrap();
    assert_eq!(
        m.predict(&native_search::tokens("画像を圧縮")).unwrap().0,
        "example.org"
    );
    assert!(m.predict(&native_search::tokens("再起動")).is_none());
}
