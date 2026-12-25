//! Japanese operation evidence and pairwise reranking over local public snapshots.
use super::*;
use serde::Deserialize;
use std::{
    collections::{BTreeSet, HashMap},
    fs::File,
    path::PathBuf,
};
type Vector = [f64; 5];
#[derive(Default)]
pub struct Context {
    weights: Vector,
    postings: HashMap<[char; 3], Vec<usize>>,
    families: Vec<u32>,
}
fn grams(s: &str) -> BTreeSet<[char; 3]> {
    let chars = s.chars().collect::<Vec<_>>();
    chars
        .windows(3)
        .filter(|w| {
            w.iter()
                .any(|c| ('ァ'..='ヶ').contains(c) || ('一'..='龥').contains(c))
        })
        .map(|w| [w[0], w[1], w[2]])
        .collect()
}
fn family(s: &str) -> u32 {
    [
        "マスク|maskedarray|masktype",
        "レコード|recarray|record",
        "行列|matrix",
        "多項式|polynomial",
        "ベクトル|simd",
        "符号なし|unsigned",
        "非同期|async",
        "所有権|owned",
        "接続|connection",
        "文字列|string",
        "読み取り専用|readonly",
        "引数|parameter",
        "要素ごと|element-wise",
        "乱数|random",
        "インデックス|index",
        "ポインタ|pointer",
        "配列|ndarray",
        "イベント|event",
        "取得|get",
        "設定|set",
    ]
    .iter()
    .enumerate()
    .fold(0, |mask, (i, g)| {
        if g.split('|').any(|k| s.contains(k)) {
            mask | (1 << i)
        } else {
            mask
        }
    })
}
impl Context {
    pub fn load(path: PathBuf) -> Result<Self> {
        let weights: Vector = serde_json::from_reader(File::open(path)?)?;
        Ok(Self {
            weights,
            ..Self::default()
        })
    }
    pub fn add(&mut self, d: &Value, title: &str, text: &str) {
        let id = self.families.len();
        self.families.push(family(&title.to_lowercase()));
        let mut unique = grams(&text.chars().take(650).collect::<String>());
        unique.extend(grams(title));
        for hint in d["intents"]
            .as_array()
            .into_iter()
            .flatten()
            .filter_map(Value::as_str)
        {
            unique.extend(grams(hint));
        }
        for key in unique {
            self.postings.entry(key).or_default().push(id);
        }
    }
    fn features(&self, q: &str) -> Vec<Vector> {
        let mut out = vec![[0.; 5]; self.families.len()];
        let mut total = 0.;
        for gram in grams(q) {
            if let Some(ids) = self.postings.get(&gram) {
                let weight = ((out.len() + 1) as f64 / ids.len() as f64).ln();
                total += weight;
                for &id in ids {
                    out[id][0] += weight;
                    out[id][1] += 1.;
                    out[id][2] = out[id][2].max(weight);
                }
            }
        }
        let requested = family(&q.to_lowercase());
        for (v, &doc) in out.iter_mut().zip(&self.families) {
            v[0] /= total.max(1.);
            v[1] = v[1].min(8.) / 8.;
            v[2] /= 10.;
            v[3] = (doc & requested).count_ones() as f64 / requested.count_ones().max(1) as f64;
            v[4] = f64::from(requested & 3 != 0 && doc & 3 != 0 && (doc & requested) & 3 == 0);
        }
        out
    }
    pub fn scores(&self, q: &str) -> Vec<f64> {
        self.features(q)
            .iter()
            .map(|v| dot(v, &self.weights).clamp(-4., 4.))
            .collect()
    }
}
fn dot(a: &Vector, b: &Vector) -> f64 {
    a.iter().zip(b).map(|(x, y)| x * y).sum()
}
#[derive(Deserialize)]
struct Label {
    id: String,
    query: String,
    gold: Vec<String>,
}
#[derive(Deserialize, PartialEq)]
struct Row {
    id: String,
    urls: Vec<String>,
    #[serde(default)]
    shortlist: Option<Vec<String>>,
}
pub fn train(hard: bool, paths: Vec<PathBuf>) -> Result<()> {
    if paths.len() < 3 || paths.len().is_multiple_of(2) {
        return Err(if hard {
            "fit-misses INDEX LABELS TRACE ..."
        } else {
            "fit-context INDEX LABELS TRACE ..."
        }
        .into());
    }
    let mut context = Context::default();
    let mut map = HashMap::new();
    for line in BufReader::new(File::open(&paths[0])?).lines() {
        let row: Value = serde_json::from_str(&line?)?;
        let Some(d) = native_search::snapshot_doc(&row) else {
            continue;
        };
        let u = d["url"].as_str().ok_or("missing url")?;
        let key = metrics::canonical(u).to_owned();
        if map.contains_key(&key) {
            continue;
        }
        map.insert(key, context.families.len());
        context.add(
            d,
            d["title"]
                .as_str()
                .or_else(|| d["meta"]["title"].as_str())
                .unwrap_or(u),
            d["content"]
                .as_str()
                .or_else(|| d["summary"].as_str())
                .ok_or("missing body")?,
        );
    }
    let mut pairs = Vec::<Vector>::new();
    for pair in paths[1..].chunks_exact(2) {
        let labels: Vec<Label> = serde_json::from_reader(File::open(&pair[0])?)?;
        let rows: Vec<Row> = serde_json::from_reader(File::open(&pair[1])?)?;
        if labels.is_empty()
            || rows.is_empty()
            || !rows.len().is_multiple_of(labels.len())
            || rows
                .iter()
                .zip(rows.iter().skip(labels.len()))
                .any(|(a, b)| a != b)
        {
            return Err("invalid trace rounds".into());
        }
        for (l, r) in labels.iter().zip(rows) {
            if l.id != r.id || l.gold.is_empty() {
                return Err("invalid labels".into());
            }
            let v = context.features(&positive(&l.query));
            let get = |u: &str| {
                map.get(metrics::canonical(u))
                    .map(|&i| v[i])
                    .ok_or("missing training document")
            };
            let good = get(&l.gold[0])?;
            let missed = !r.urls.iter().any(|u| learn::accepted(&l.gold, u));
            let shortlist = r.audited(hard)?;
            let early = !shortlist.iter().any(|u| learn::accepted(&l.gold, u));
            if hard && shortlist.is_empty() && !r.urls.is_empty() {
                return Err("missing shortlist".into());
            }
            let negatives = if hard && missed && early {
                shortlist
            } else {
                &r.urls
            };
            for u in negatives
                .iter()
                .take(5)
                .filter(|u| !learn::accepted(&l.gold, u))
            {
                let bad = get(u)?;
                let pair = std::array::from_fn(|i| good[i] - bad[i]);
                pairs.push(pair);
                if hard && missed {
                    pairs.push(pair);
                }
                if hard && missed && !early {
                    pairs.push(pair);
                }
            }
        }
    }
    if pairs.is_empty() {
        return Err("no negative examples".into());
    }
    let mut weights = [0.; 5];
    for _ in 0..30 {
        for x in &pairs {
            let scale = 1. / (1. + dot(x, &weights).exp());
            for i in 0..5 {
                weights[i] += 0.025 * (x[i] * scale - 0.005 * weights[i]);
            }
        }
    }
    if hard && let Some(prior) = std::env::var_os("KWR_CONTEXT_PRIOR") {
        let base: Vector = serde_json::from_reader(File::open(prior)?)?;
        weights = std::array::from_fn(|i| 0.85 * base[i] + 0.15 * weights[i]);
    }
    serde_json::to_writer(io::stdout().lock(), &weights)?;
    Ok(())
}
#[test]
fn distinguish_receiver_and_hint() {
    let mut c = Context::default();
    c.add(
        &json!({"intents":["要素を取り出す"]}),
        "numpy.record.size",
        "size",
    );
    c.add(&json!({}), "numpy.ma.MaskedArray.size", "size");
    let x = c.features("レコードから要素を取り出す");
    assert!(x[0][0] > x[1][0] && x[0][3] > x[1][3] && x[1][4] > x[0][4]);
}
#[test]
fn mixed_case_query_matches_lowercase_title() {
    let mut c = Context::default();
    c.add(&json!({}), "numpy.ma.MaskedArray.size", "size");
    c.add(&json!({}), "numpy.record.size", "size");
    let f = c.features("MaskedArrayのサイズを取得したい");
    assert_eq!(f, c.features("maskedarrayのサイズを取得したい"));
    assert!(f[0][3] > f[1][3] && f[1][4] > 0.);
}

impl Row {
    fn audited(&self, hard: bool) -> Result<&[String]> {
        match self.shortlist.as_deref() {
            Some(v) => Ok(v),
            None if hard => Err("missing shortlist".into()),
            None => Ok(&[]),
        }
    }
}
#[test]
fn optional_trace_shortlist() {
    for row in [
        json!({"id":"x","urls":[]}),
        json!({"id":"x","urls":[],"shortlist":null}),
    ] {
        let r: Row = serde_json::from_value(row).unwrap();
        assert!(r.audited(false).is_ok());
        assert!(r.audited(true).is_err());
    }
}
