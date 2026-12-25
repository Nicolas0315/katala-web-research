//! Learn preferences between the top five using only features available at inference.
use super::*;
use serde::Deserialize;
use std::{fs::File, path::PathBuf};
type Features = [f64; 5];
#[derive(Deserialize)]
struct Label {
    id: String,
    query: String,
    gold: Vec<String>,
}
#[derive(Deserialize, PartialEq)]
struct Trace {
    id: String,
    urls: Vec<String>,
    shortlist: Vec<String>,
}
type Groups = std::collections::BTreeMap<String, Features>;
pub struct Model(Features, Groups);
pub(super) fn family(url: &str) -> &'static str {
    for (prefix, f) in [
        ("https://doc.rust-lang.org/", "rust"),
        ("https://numpy.org/", "numpy"),
        ("https://developer.mozilla.org/ja/docs/Web/API/", "api"),
        ("https://developer.mozilla.org/ja/docs/Web/CSS/", "css"),
        ("https://docs.kernel.org/", "linux"),
    ] {
        if url.starts_with(prefix) {
            return f;
        }
    }
    "other"
}

pub fn cues(q: &str, url: &str) -> f64 {
    let Ok(u) = url::Url::parse(url) else {
        return 0.;
    };
    let path = u.path();
    let dictionary: &[(&str, &str)] = match u.host_str() {
        Some("developer.mozilla.org") if path.contains("/Web/API/") => &[
            ("イベント", "event"),
            ("通知", "event|notification"),
            ("取得", "get"),
            ("設定", "set"),
            ("音声", "audio|speech"),
            ("動画", "video"),
            ("再生", "play"),
            ("停止", "stop|pause"),
            ("位置", "position|location"),
            ("要素", "element"),
            ("一覧", "list"),
            ("文字列", "string"),
            ("真偽", "is|has"),
            ("送信", "send"),
            ("画面", "screen"),
            ("記録", "record|recorder"),
            ("削除", "remove|delete"),
        ],
        Some("developer.mozilla.org") if path.contains("/Web/CSS/") => &[
            ("余白", "margin|padding"),
            ("内側", "padding"),
            ("外側", "margin"),
            ("背景", "background"),
            ("文字", "font|text"),
            ("枠", "border"),
            ("幅", "width"),
            ("高さ", "height"),
            ("方向", "direction"),
            ("行", "row|line"),
            ("列", "column|columns"),
            ("色", "color"),
            ("影", "shadow"),
            ("縦", "vertical|block"),
            ("横", "horizontal|inline"),
        ],
        Some("numpy.org") => &[
            ("配列", "array|ndarray"),
            ("乱数", "random"),
            ("分布", "distribution"),
            ("平均", "mean|average"),
            ("積", "prod|dot|product"),
            ("合計", "sum"),
            ("行列", "matrix|linalg"),
            ("逆", "inv|inverse"),
            ("並べ替", "sort|argsort"),
            ("変換", "astype|convert"),
            ("結合", "join|concatenate|stack"),
            ("分割", "split"),
            ("比較", "equal|greater|less"),
            ("次元", "ndim|shape"),
            ("型", "dtype"),
        ],
        _ => return 0.,
    };
    let leaf = path
        .trim_end_matches('/')
        .rsplit('/')
        .take(2)
        .collect::<Vec<_>>()
        .join("/");
    let mut total = 0;
    let mut found = 0;
    for &(key, aliases) in dictionary {
        if q.contains(key) {
            total += 1;
            if aliases
                .split('|')
                .any(|a| native_search::api_token(&leaf, a))
            {
                found += 1;
            }
        }
    }
    found as f64 / total.max(1) as f64
}
fn features(q: &str, url: &str, rank: usize, prior: usize) -> Features {
    let cue = cues(q, url);
    let event = url.trim_end_matches('/').ends_with("_event");
    [
        1. / (1 + rank) as f64,
        1. / (1 + prior) as f64,
        cue,
        f64::from(event && (q.contains("発生") || q.contains("イベント") || q.contains("とき"))),
        f64::from(event && (q.contains("返す") || q.contains("取得"))),
    ]
}
fn dot(w: &Features, x: &Features) -> f64 {
    w.iter().zip(x).map(|(a, b)| a * b).sum()
}
impl Model {
    pub fn load(path: PathBuf) -> Result<Self> {
        let value: Value = serde_json::from_reader(File::open(path)?)?;
        let mut groups: Groups = if value.is_array() {
            std::collections::BTreeMap::from([("global".into(), serde_json::from_value(value)?)])
        } else {
            serde_json::from_value(value)?
        };
        let w = groups.remove("global").ok_or("missing global weights")?;
        if w.iter()
            .chain(groups.values().flatten())
            .any(|v| !v.is_finite() || v.abs() > 100.)
        {
            return Err("invalid preference weights".into());
        }
        Ok(Self(w, groups))
    }
    pub fn score(&self, q: &str, url: &str, rank: usize, prior: usize) -> f64 {
        dot(
            self.1.get(family(url)).unwrap_or(&self.0),
            &features(q, url, rank, prior),
        )
    }
}
fn examples(l: &Label, r: &Trace) -> Result<Vec<(Option<&'static str>, Features)>> {
    if l.id != r.id
        || l.gold.is_empty()
        || r.urls.len() > 5
        || !r.urls.iter().all(|u| r.shortlist.contains(u))
    {
        return Err("invalid preference trace".into());
    }
    let q = positive(&l.query);
    let mut good = vec![];
    let mut bad = vec![];
    for (i, url) in r.urls.iter().enumerate() {
        let x = features(
            &q,
            url,
            i,
            r.shortlist
                .iter()
                .position(|v| v == url)
                .ok_or("missing prior")?,
        );
        if learn::accepted(&l.gold, url) {
            good.push((family(url), x))
        } else {
            bad.push((family(url), x))
        }
    }
    let mut pairs = vec![];
    for (fa, a) in good {
        for &(fb, b) in &bad {
            pairs.push((
                (fa == fb).then_some(fa),
                std::array::from_fn(|i| a[i] - b[i]),
            ));
        }
    }
    Ok(pairs)
}
pub fn train(grouped: bool, paths: Vec<PathBuf>) -> Result<()> {
    if !paths.len().is_multiple_of(2) {
        return Err("fit-top LABELS TRACE ...".into());
    }
    let mut pairs = vec![];
    let mut groups = std::collections::BTreeMap::<String, Vec<Features>>::new();
    for p in paths.chunks_exact(2) {
        let labels: Vec<Label> = serde_json::from_reader(File::open(&p[0])?)?;
        let rows: Vec<Trace> = serde_json::from_reader(File::open(&p[1])?)?;
        if labels.is_empty()
            || rows.is_empty()
            || !rows.len().is_multiple_of(labels.len())
            || rows
                .iter()
                .zip(rows.iter().skip(labels.len()))
                .any(|(a, b)| a != b)
        {
            return Err("invalid rounds".into());
        }
        for (l, r) in labels.iter().zip(rows) {
            for (key, pair) in examples(l, &r)? {
                if grouped && let Some(k) = key {
                    groups.entry(k.into()).or_default().push(pair);
                }
                pairs.push(pair);
            }
        }
    }
    if pairs.is_empty() {
        return Err("no preference pairs".into());
    }
    let global = fit(&pairs);
    if grouped {
        let mut models = Groups::from([("global".into(), global)]);
        for (k, v) in groups {
            if v.len() >= 32 {
                let local = fit(&v);
                models.insert(k, std::array::from_fn(|i| 0.5 * (local[i] + global[i])));
            }
        }
        serde_json::to_writer(std::io::stdout().lock(), &models)?;
    } else {
        serde_json::to_writer(std::io::stdout().lock(), &global)?;
    }
    Ok(())
}
fn fit(pairs: &[Features]) -> Features {
    let mut w = [0.; 5];
    for _ in 0..100 {
        let mut grad = [0.; 5];
        for x in pairs {
            let step = 1. / (1. + dot(&w, x).exp());
            for i in 0..5 {
                grad[i] += step * x[i];
            }
        }
        for i in 0..5 {
            w[i] += grad[i] / pairs.len() as f64 - 0.01 * w[i];
        }
    }
    w
}
#[test]
fn semantic_paths() {
    assert!(
        cues(
            "位置を取得",
            "https://developer.mozilla.org/ja/docs/Web/API/Geolocation/getCurrentPosition"
        ) > 0.9
    );
    assert_eq!(
        cues(
            "外側の余白",
            "https://developer.mozilla.org/ja/docs/Web/CSS/margin-left"
        ),
        1.
    );
    assert_eq!(
        cues(
            "平均",
            "https://numpy.org/reference/generated/numpy.mean.html"
        ),
        1.
    );
    assert_eq!(cues("平均", "https://example.org/mean"), 0.);
}
#[test]
fn preference_excludes_alternatives() {
    let l = Label {
        id: "x".into(),
        query: "色".into(),
        gold: vec!["a".into(), "b".into()],
    };
    let urls = vec!["a".into(), "b".into(), "c".into()];
    let mut r = Trace {
        id: "x".into(),
        urls: urls.clone(),
        shortlist: urls,
    };
    assert_eq!(examples(&l, &r).unwrap().len(), 2);
    r.shortlist.clear();
    assert!(examples(&l, &r).is_err());
}

pub fn return_hint(query: &str, url: &str, lead: &str) -> f64 {
    if !url.starts_with("https://developer.mozilla.org/") || !url.contains("/Web/API/") {
        return 0.;
    }
    let text = lead.to_ascii_lowercase();
    let Some(at) = ["を返", "が返", "を表す", "を示す", "returns "]
        .iter()
        .filter_map(|m| text.find(m))
        .min()
    else {
        return 0.;
    };
    let around = text[..at]
        .chars()
        .rev()
        .take(48)
        .collect::<Vec<_>>()
        .into_iter()
        .rev()
        .chain(text[at..].chars().take(48))
        .collect::<String>();
    let kinds = [
        ("真偽|かどうか", "boolean|論理値|真偽値"),
        ("文字列", "string|文字列"),
        ("配列|一覧", "array|配列|リスト"),
        ("非同期", "promise"),
        ("数値|整数", "number|整数|数値"),
    ];
    f64::from(kinds.iter().any(|(q, t)| {
        q.split('|').any(|x| query.contains(x)) && t.split('|').any(|x| around.contains(x))
    }))
}
#[test]
fn return_type_needs_local_evidence() {
    let url = "https://developer.mozilla.org/ja/docs/Web/API/Example";
    assert_eq!(return_hint("有効かどうか", url, "真偽値を返します"), 1.);
    assert_eq!(return_hint("有効かどうか", url, "真偽値を渡します"), 0.);
    assert_eq!(return_hint("文字列", url, "真偽値を返します"), 0.);
}

#[test]
fn route_by_page() {
    let m = Model([0.; 5], Groups::from([("numpy".into(), [1.; 5])]));
    assert!(m.score("平均", "https://numpy.org/mean", 0, 0) > 0.);
    assert_eq!(m.score("平均", "https://numpy.org.example/mean", 0, 0), 0.);
}

#[test]
fn mixed_pairs_only_train_global() {
    let urls = vec![
        "https://numpy.org/a".to_owned(),
        "https://doc.rust-lang.org/b".to_owned(),
        "https://numpy.org/c".to_owned(),
    ];
    let l = Label {
        id: "x".into(),
        query: "平均".into(),
        gold: vec![urls[0].clone()],
    };
    let r = Trace {
        id: "x".into(),
        urls: urls.clone(),
        shortlist: urls,
    };
    let p = examples(&l, &r).unwrap();
    assert_eq!(p.len(), 2);
    assert_eq!(p[0].0, None);
    assert_eq!(p[1].0, Some("numpy"));
}
