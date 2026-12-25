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

const OPERATORS: &[(&str, &str)] = &[
    ("左シフト|左にずら|左に移動", "lshift|shl"),
    ("右シフト|右にずら|右に移動", "rshift|shr"),
    ("排他的論理和|排他論理和", "xor|bitxor"),
    ("絶対値", "abs|absolute"),
    ("複素数", "complex"),
    ("剰余|余り", "mod|rem"),
    ("掛け算|乗算|掛け合わせ", "mul|multiply|fmul"),
    ("減算|引き算|差し引", "sub|subtract|fsub"),
    ("加算|足し算", "add|fadd"),
    ("除算|割り算", "div|divide|fdiv"),
    ("累乗|べき乗", "power|pow"),
    ("反転", "invert|not"),
    ("桁あふれ|オーバーフロー", "overflow|overflowing"),
    ("スレッド", "thread|pthread"),
    ("ソケット", "socket"),
    ("時刻", "time"),
    ("バイト列", "tobytes|bytes"),
    ("バイト数|バイト長", "itemsize|size"),
    ("文字列表現", "repr|str"),
    ("乱数", "random"),
    ("指数分布", "exponential"),
    ("マスク付|マスクされ", "ma|maskedarray"),
    ("多項式", "polynomial"),
    ("スカラー", "generic|scalar"),
    ("多次元配列", "ndarray"),
    ("配列コンテナ", "container"),
    ("最大次数", "maxpower"),
    ("変数名|変数の表記", "symbol"),
    ("逆順", "reverse|flip"),
];
fn numbers(q: &str) -> String {
    let mut out = String::new();
    let mut units_sum = 0;
    let mut digit = 0;
    for c in q.chars().chain([' ']) {
        if let Some(d) = "零一二三四五六七八九".chars().position(|x| x == c) {
            digit = d;
            continue;
        }
        if matches!(c, '百' | '十') {
            units_sum += (if c == '百' { 100 } else { 10 }) * digit.max(1);
            digit = 0;
            continue;
        }
        if units_sum + digit > 0 {
            out.push_str(&(units_sum + digit).to_string());
            units_sum = 0;
            digit = 0;
        }
        out.push(c);
    }
    out
}
fn detail(q: &str, url: &str) -> f64 {
    let rust = url.starts_with("https://doc.rust-lang.org/");
    if !rust && !url.starts_with("https://numpy.org/") {
        return 0.;
    }
    let path = url
        .rsplit('/')
        .next()
        .unwrap_or("")
        .trim_end_matches(".html")
        .to_ascii_lowercase();
    let mut score = 0.;
    for (jp, en) in OPERATORS {
        if !jp.split('|').any(|k| q.contains(k)) {
            continue;
        }
        if path.split(['.', '_']).any(|s| {
            en.split('|').any(|token| {
                s == token || (s.strip_prefix('r') == Some(token) && q.contains("右辺"))
            })
        }) {
            score += 0.035;
        }
    }
    if rust {
        for word in path.split(['.', '_']) {
            let Some(kind) = word.chars().next().filter(|c| matches!(c, 'i' | 'u' | 'f')) else {
                continue;
            };
            let (width, lanes) = word[1..].split_once('x').unwrap_or((&word[1..], ""));
            if !matches!(width, "8" | "16" | "32" | "64" | "128") {
                continue;
            }
            if let Some(w) = q
                .split_once("ビット")
                .and_then(|(s, _)| s.rsplit(|c: char| !c.is_ascii_digit()).next())
                .filter(|w| !w.is_empty())
            {
                score += if w == width { 0.05 } else { -0.06 };
            }
            if !lanes.is_empty()
                && ["個", "要素", "レーン", "本"].iter().any(|unit| {
                    q.split_once(unit).is_some_and(|(s, _)| {
                        s.rsplit(|c: char| !c.is_ascii_digit()).next() == Some(lanes)
                    })
                })
            {
                score += 0.05
            }
            for (k, t) in [('i', "符号付き"), ('u', "符号なし"), ('f', "浮動小数")] {
                if q.contains(t) {
                    score += if k == kind { 0.03 } else { -0.05 }
                }
            }
        }
    }
    score
}
pub fn refine(q: &str, docs: &[(String, String, String)], hits: &mut [(usize, f64)], weight: f64) {
    let q = numbers(q);
    for (i, s) in hits {
        *s += weight * detail(&q, &docs[*i].0).clamp(-0.12, 0.14);
    }
}
#[test]
fn hundred_width_is_not_truncated() {
    let q = numbers("百二十八ビットの符号なし整数型");
    assert_eq!(q.trim(), "128ビットの符号なし整数型");
    assert_eq!(numbers("二百十六").trim(), "216");
    let score = |ty: &str| {
        detail(
            &q,
            &format!("https://doc.rust-lang.org/std/primitive.{ty}.html"),
        )
    };
    assert!(score("u128") > score("usize"));
    assert!(score("u128") > score("u64"));
}

#[test]
fn widths_and_operators() {
    let q = numbers("符号付き十六ビット整数を八個");
    assert!(
        detail(&q, "https://doc.rust-lang.org/type.i16x8.html")
            > detail(&q, "https://doc.rust-lang.org/type.u8x16.html")
    );
    assert!(detail("絶対値", "https://numpy.org/numpy.ma.__abs__.html") > 0.);
    assert_eq!(detail("絶対値", "https://example.org/abs"), 0.);
}
