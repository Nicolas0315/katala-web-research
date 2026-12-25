//! Precomputed domain-specific operation and type features.
const RUST: &[(&str, &str)] = &[
    ("符号なし|非負整数", "unsigned|u8|u16|u32|u64|u128|usize"),
    ("符号付き", "signed|i8|i16|i32|i64|i128|isize"),
    ("浮動小数", "f32|f64|float"),
    ("二重精度", "f64"),
    ("単精度", "f32"),
    ("並列演算|ベクトル|一括演算", "simd"),
    ("マスク", "mask"),
    ("借用", "borrow|borrowed"),
    ("所有権", "owned|ownership"),
    ("排他", "mutex|exclusive"),
    ("読み書き", "rwlock"),
    ("ポインタ", "ptr|pointer"),
    ("反復|順に取り出", "iter|iterator"),
    ("文字列", "str|string"),
    ("スライス", "slice"),
    ("待機", "wait|park"),
    ("確保", "alloc|allocate"),
    ("剰余|余り", "rem|remainder"),
    ("切り詰め", "truncate|trunc"),
    ("飽和", "saturating"),
    ("丸め", "round"),
    ("変換", "into|convert|from"),
    ("比較", "cmp|compare|eq"),
];
const NUMPY: &[(&str, &str)] = &[
    ("乱数|無作為", "random|generator"),
    ("正規分布", "normal"),
    ("一様分布", "uniform"),
    ("行列", "matrix|linalg"),
    ("固有値", "eig|eigvals|eigh"),
    ("逆行列", "inv|pinv"),
    ("転置", "transpose"),
    ("軸", "axis|axes"),
    ("次元", "ndim|dimensions"),
    ("形状", "shape|reshape"),
    ("連結|結合", "concatenate|stack|join"),
    ("分割", "split"),
    ("複素", "complex"),
    ("標準偏差", "std|nanstd"),
    ("平均", "mean|average|nanmean"),
    ("中央値", "median|nanmedian"),
    ("分散", "var|nanvar"),
    ("欠損|非数", "nan|isnan"),
    ("総和|合計", "sum|nansum"),
    ("最大", "max|amax|argmax"),
    ("最小", "min|amin|argmin"),
    ("添字|位置", "index|indices|argmin|argmax"),
    ("多項式", "polynomial|poly"),
    ("並べ替", "sort|argsort"),
    ("保存", "save|savez"),
    ("読み込", "load|loadtxt"),
];
#[derive(Default)]
pub struct Tags {
    rows: Vec<(bool, u64)>,
}
fn query_bits(q: &str, dict: &[(&str, &str)]) -> u64 {
    dict.iter()
        .enumerate()
        .filter(|(_, p)| p.0.split('|').any(|t| q.contains(t)))
        .fold(0, |m, (i, _)| m | (1 << i))
}
fn page_bits(text: &str, dict: &[(&str, &str)]) -> u64 {
    let mut bits = 0;
    for word in text.split(|c: char| !c.is_ascii_alphanumeric()) {
        if word.is_empty() {
            continue;
        }
        for (i, (_, words)) in dict.iter().enumerate() {
            if words.split('|').any(|t| {
                word.eq_ignore_ascii_case(t)
                    || word.strip_prefix(t).is_some_and(|suffix| {
                        suffix.starts_with('x')
                            && suffix.len() > 1
                            && suffix[1..].bytes().all(|c| c.is_ascii_digit())
                    })
            }) {
                bits |= 1 << i;
            }
        }
    }
    bits
}
impl Tags {
    pub fn new(docs: &[(String, String, String)]) -> Self {
        Self {
            rows: docs
                .iter()
                .map(|(url, title, _)| {
                    let rust = url.starts_with("https://doc.rust-lang.org/");
                    if !rust && !url.starts_with("https://numpy.org/") {
                        return (false, 0);
                    }
                    let path = url.rsplit('/').take(2).collect::<Vec<_>>().join("/");
                    (
                        rust,
                        page_bits(&format!("{path} {title}"), if rust { RUST } else { NUMPY }),
                    )
                })
                .collect(),
        }
    }
    pub fn apply(&self, q: &str, hits: &mut [(usize, f64)]) {
        if self.rows.is_empty() {
            return;
        }
        let r = query_bits(q, RUST);
        let n = query_bits(q, NUMPY);
        for (i, s) in hits {
            let (rust, mask) = self.rows[*i];
            let matched = (mask & if rust { r } else { n }).count_ones();
            *s += if rust { 0.015 } else { 0.019 } * matched.min(3) as f64;
        }
    }
}
#[test]
fn signedness_and_domain() {
    let docs = [
        "https://doc.rust-lang.org/type.u32x4.html",
        "https://doc.rust-lang.org/type.i32x4.html",
        "https://numpy.org/numpy.nanmean.html",
    ]
    .map(|s| (s.to_owned(), String::new(), String::new()));
    let mut hits = [(0, 0.), (1, 0.), (2, 0.)];
    Tags::new(&docs).apply("符号なし整数", &mut hits);
    assert!(hits[0].1 > hits[1].1);
    assert_eq!(hits[2].1, 0.);
    Tags::new(&docs).apply("平均", &mut hits);
    assert!(hits[2].1 > 0.);
}
