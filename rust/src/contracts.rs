//! Compact, offline API contracts from the official page archive.
use super::*;
use serde::{Deserialize, Serialize};
use std::{collections::HashMap, fs::File, path::PathBuf};
#[derive(Default, Serialize, Deserialize)]
pub struct Contract {
    kind: String,
    args: String,
    returns: String,
}
fn parse(text: &str, rust: bool) -> Contract {
    let mut c = Contract::default();
    if rust {
        let header = text.split("Expand description").next().unwrap_or_default();
        if let Some(at) = header.find("pub ") {
            let line = header[at..]
                .split(['🔬', '§', '{'])
                .next()
                .unwrap_or_default()
                .split("where ")
                .next()
                .unwrap_or_default()
                .trim();
            let (decl, ret) = line.split_once("->").unwrap_or((line, ""));
            c.kind = decl.split(['(', '{', '=']).next().unwrap_or("").to_owned();
            c.args = decl
                .split_once('(')
                .map_or("", |p| p.1)
                .trim_end_matches(')')
                .to_owned();
            c.returns = ret.trim().to_owned();
        }
    } else {
        if let Some((_, tail)) = text.split_once('(')
            && let Some((args, _)) = tail.split_once(')')
        {
            c.args = args.to_owned();
        }
        c.kind = text
            .split_once("Parameters:")
            .map_or("", |p| p.1)
            .split("Returns:")
            .next()
            .unwrap_or("")
            .chars()
            .take(320)
            .collect();
        c.returns = text
            .split_once("Returns:")
            .map_or("", |p| p.1)
            .chars()
            .take(100)
            .collect();
    }
    c
}
pub fn extract(path: PathBuf) -> Result<()> {
    let db = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
    let mut stmt=db.prepare("SELECT url,substr(content,1,4096) FROM pages WHERE (url LIKE 'https://doc.rust-lang.org/std/%' OR url LIKE 'https://numpy.org/%') AND content IS NOT NULL ORDER BY url")?;
    let mut rows = stmt.query([])?;
    let mut out = std::collections::BTreeMap::new();
    while let Some(row) = rows.next()? {
        let url: String = row.get(0)?;
        let c = parse(
            &row.get::<_, String>(1)?,
            url.starts_with("https://doc.rust-lang.org/"),
        );
        if !(c.kind.is_empty() && c.args.is_empty() && c.returns.is_empty()) {
            out.insert(url, c);
        }
    }
    serde_json::to_writer(std::io::stdout().lock(), &out)?;
    Ok(())
}
// One bit per shared Japanese/English concept.
const TERMS: &[(&str, &str)] = &[
    ("配列", "array|ndarray"),
    ("軸", "axis"),
    ("形状", "shape"),
    ("型", "dtype|type"),
    ("平均", "mean|average"),
    ("整数", "integer|int|usize"),
    ("文字列", "string|str"),
    ("真偽", "bool"),
    ("ベクトル", "vector|simd|vec"),
    ("ポインタ", "ptr|pointer|mut"),
    ("スライス", "slice"),
    ("反復", "iterator|iter"),
    ("浮動小数", "float|f32|f64"),
    ("乱数", "random"),
    ("行列", "matrix"),
    ("マスク", "mask"),
    ("次元", "dimension|ndim"),
    ("符号なし", "unsigned"),
    ("比較", "compare|equal"),
    ("並べ替", "sort"),
    ("結合", "join|concatenate"),
    ("要素", "element"),
    ("範囲", "range"),
    ("分割", "split"),
];
fn mask(text: &str, ja: bool) -> u64 {
    let mut bits = 0;
    for (n, (j, en)) in TERMS.iter().enumerate() {
        if if ja {
            text.contains(j)
        } else {
            en.split('|').any(|e| {
                text.split(|c: char| !c.is_ascii_alphanumeric())
                    .any(|t| t.eq_ignore_ascii_case(e))
            })
        } {
            bits |= 1 << n;
        }
    }
    bits
}
pub fn query(text: &str) -> u64 {
    mask(text, true)
}
pub type Sparse = Vec<(usize, [u64; 3])>;
pub fn load(path: PathBuf, docs: &[(String, String, String)]) -> Result<Sparse> {
    let data: HashMap<String, Contract> = serde_json::from_reader(File::open(path)?)?;
    Ok(docs
        .iter()
        .enumerate()
        .filter_map(|(id, (url, title, _))| {
            let mut m = [mask(title, false), 0, 0];
            if let Some(c) = data.get(url) {
                m[0] |= mask(&c.kind, false);
                m[1] = mask(&c.args, false);
                m[2] = mask(&c.returns, false);
            }
            (m != [0; 3]).then_some((id, m))
        })
        .collect())
}
pub fn similarity(q: u64, m: [u64; 3]) -> f64 {
    let union = m[0] | m[1] | m[2];
    if q & union == 0 {
        return 0.;
    }
    ((q & union).count_ones() as f64 + 0.25 * (q & m[2]).count_ones() as f64)
        / ((q.count_ones() * union.count_ones()) as f64).sqrt()
}
#[test]
fn contract_fields() {
    let c = parse("pub fn read(x: &str) -> bool", true);
    assert_eq!(c.returns, "bool");
    assert!(c.args.contains("&str"));
    let c = parse(
        "mean(a, axis=None) Parameters: a ndarray Returns: float",
        false,
    );
    assert!(c.args.contains("axis"));
    assert!(similarity(query("浮動小数"), [0, 0, mask(&c.returns, false)]) > 0.);
    assert_eq!(mask("struct", false) & query("文字列"), 0);
}

// Only multilingual E5 receives glosses. Ruri keeps the original Japanese.
#[cfg(any(feature = "neural", test))]
pub fn bilingual(query: &str) -> String {
    let mut text = query.to_owned();
    for (ja, en) in TERMS {
        if query.contains(ja) {
            text.push(' ');
            text.push_str(en.split('|').next().unwrap_or_default());
        }
    }
    text
}
#[test]
fn gloss_preserves_japanese() {
    assert_eq!(bilingual("軸で平均"), "軸で平均 axis mean");
    assert_eq!(bilingual("画面"), "画面");
}

#[test]
fn flattened_rust_header() {
    let c = parse(
        "Source #[repr(transparent)]pub struct ByteStr(pub [u8]);🔬Nightly",
        true,
    );
    assert_eq!(c.kind, "pub struct ByteStr");
    let f = parse(
        "Sourcepub fn run(x: i32) -> boolExpand descriptionmore text",
        true,
    );
    assert_eq!(f.returns, "bool");
    assert_eq!(
        parse("Expand description example pub fn foo()", true).kind,
        ""
    );
}
