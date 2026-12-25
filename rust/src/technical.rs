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

const EXTRAS: &[(&str, &str)] = &[
    ("定数|最小値|最大値|上限値|下限値", "constant"),
    ("最小値|下限値", "min"),
    ("最大値|上限値", "max"),
    ("関数|呼び出", "fn"),
    ("型|別名", "type"),
    ("マスク", "mask"),
    ("並列|ベクトル|レーン", "simd"),
    ("構造体", "struct"),
    ("列挙", "enum"),
    ("右辺|右側のオペランド", "reverse"),
    ("左辺", "forward"),
    ("欠損|マスク", "maskedarray|ma"),
    ("配列", "ndarray"),
    ("行列", "matrix"),
    ("スカラー", "generic"),
    ("乱数", "random"),
    ("型変換|変換したい", "astype|from|into"),
    ("ビット単位", "bitwise"),
    ("複製|コピー", "copy|clone"),
    ("等しい|一致", "eq|equal"),
    ("切り捨て", "floor|trunc"),
    ("商", "div|floordiv|divide"),
];
#[derive(Default, Clone, Copy)]
struct Signature {
    arith: u64,
    mode: u8,
    types: u64,
    domain: u8,
    ops: u64,
    tags: u64,
    width: u16,
    lanes: u16,
    kind: u8,
}
fn before(s: &str, suffix: &str) -> u16 {
    s.split_once(suffix)
        .and_then(|(a, _)| a.rsplit(|c: char| !c.is_ascii_digit()).next()?.parse().ok())
        .unwrap_or_default()
}
fn query(s: &str) -> Signature {
    let n = numbers(s);
    Signature {
        domain: 0,
        types: query_bits(s, TYPES),
        arith: arithmetic_bits(s),
        mode: if [
            "上書き",
            "破壊的",
            "その場で",
            "代入",
            "自体を更新",
            "直接更新",
        ]
        .iter()
        .any(|x| s.contains(x))
        {
            3
        } else if s.contains("右辺") || s.contains("右側のオペランド") {
            2
        } else {
            1
        },
        ops: query_bits(s, OPERATORS),
        tags: query_bits(s, EXTRAS),
        width: before(&n, "ビット"),
        lanes: ["個", "要素", "レーン", "本", "つ"]
            .iter()
            .map(|x| before(&n, x))
            .find(|&i| i > 0)
            .unwrap_or_default(),
        kind: if s.contains("符号なし") {
            b'u'
        } else if s.contains("符号付き") {
            b'i'
        } else if s.contains("浮動小数") {
            b'f'
        } else {
            0
        },
    }
}
fn page(url: &str) -> Signature {
    let rust = url.starts_with("https://doc.rust-lang.org/");
    if !rust && !url.starts_with("https://numpy.org/") {
        return Signature::default();
    }
    let mut path = url
        .rsplit('/')
        .take(2)
        .collect::<Vec<_>>()
        .join(".")
        .to_ascii_lowercase();
    let mut p = Signature {
        domain: if rust { 1 } else { 2 },
        ..Signature::default()
    };
    if rust {
        for word in path.split(['.', '_']) {
            let raw = if let Some(rest) = word.strip_prefix("mask") {
                rest
            } else if word.starts_with(['i', 'u', 'f']) {
                &word[1..]
            } else {
                continue;
            };
            let (w, l) = raw.split_once('x').unwrap_or((raw, ""));
            if matches!(w, "8" | "16" | "32" | "64" | "128") {
                p.width = w.parse().unwrap_or_default();
                p.lanes = l.parse().unwrap_or_default();
                p.kind = word.as_bytes()[0];
                break;
            }
        }
        if p.kind == b'm' {
            path.push_str(".mask")
        }
    } else if let Some(op) = path.split("__").nth(1).map(str::to_owned) {
        if let Some(base) = op.strip_prefix('r').filter(|x| {
            matches!(
                *x,
                "add"
                    | "sub"
                    | "mul"
                    | "truediv"
                    | "floordiv"
                    | "mod"
                    | "pow"
                    | "xor"
                    | "lshift"
                    | "rshift"
                    | "and"
                    | "or"
            )
        }) {
            path.push_str(&format!(".reverse.{base}"));
        } else {
            path.push_str(".forward")
        }
    }
    if rust {
        p.types = page_bits(&path, TYPES);
        if p.kind == b'u' {
            p.types |= 1 << 11
        }
        if p.kind == b'i' {
            p.types |= 1 << 12
        }
    } else if let Some(op) = url.rsplit('/').next().and_then(|x| x.split("__").nth(1)) {
        (p.arith, p.mode) = arithmetic(op);
    }
    p.ops = page_bits(&path, OPERATORS);
    p.tags = page_bits(&path, EXTRAS);
    p
}
type Weights = [f64; 8];
fn features(q: Signature, p: Signature) -> Weights {
    let eq = |a: u16, b: u16| {
        if a == 0 || b == 0 {
            0.
        } else if a == b {
            1.
        } else {
            -1.
        }
    };
    let matches = q.tags & p.tags;
    [
        f64::from((q.ops & p.ops).count_ones().min(3)),
        f64::from((matches & 31).count_ones()),
        f64::from((matches & 32) != 0),
        f64::from((matches >> 6).count_ones()),
        eq(q.width, p.width),
        eq(q.lanes, p.lanes),
        eq(q.kind.into(), p.kind.into()),
        if p.lanes > 0 && q.lanes == 0 && q.tags & 65 == 1 {
            -1.
        } else {
            0.
        },
    ]
}
fn dot(a: Weights, b: Weights) -> f64 {
    a.iter().zip(b).map(|(x, y)| x * y).sum()
}
#[derive(Default)]
pub struct Specialist {
    pages: Vec<Signature>,
    weights: [Weights; 2],
}
impl Specialist {
    pub fn load(
        path: std::path::PathBuf,
        docs: &[(String, String, String)],
    ) -> super::Result<Self> {
        let weights: [Weights; 2] = serde_json::from_reader(std::fs::File::open(path)?)?;
        if weights
            .iter()
            .flatten()
            .any(|w| !w.is_finite() || w.abs() > 1.)
        {
            return Err("invalid specialist weights".into());
        }
        Ok(Self {
            pages: docs.iter().map(|d| page(&d.0)).collect(),
            weights,
        })
    }
    pub fn bonuses(&self, enhanced: bool, s: &str, hits: &[(usize, f64)]) -> Vec<(usize, f64)> {
        if self.pages.is_empty() {
            return vec![];
        }
        let q = query(s);
        hits.iter()
            .filter_map(|&(i, _)| {
                let p = self.pages[i];
                if p.domain == 0 {
                    return None;
                }
                let score = dot(features(q, p), self.weights[usize::from(p.domain - 1)])
                    + if enhanced { extra(q, p) } else { 0. };
                Some((i, score.clamp(-0.12, 0.14)))
            })
            .collect()
    }
}
pub fn train(hard: bool, scale: f64, paths: Vec<std::path::PathBuf>) -> super::Result<()> {
    use serde_json::Value;
    if paths.is_empty() || !paths.len().is_multiple_of(2) {
        return Err("expected LABELS TRACE pairs".into());
    }
    let mut weights = [[0.035, 0.045, 0.09, 0.035, 0.05, 0.055, 0.04, 0.06]; 2];
    let read = |file: &std::path::Path| -> super::Result<Vec<Value>> {
        Ok(serde_json::from_reader(std::fs::File::open(file)?)?)
    };
    let mut counts = [0; 2];
    let mut eligible = [0usize; 2];
    for pair in paths.chunks_exact(2) {
        let trace = read(&pair[1])?;
        let mut seen = std::collections::HashSet::new();
        for item in read(&pair[0])? {
            let id = item["id"].as_str().ok_or("missing id")?;
            if !seen.insert(id.to_owned()) {
                return Err("duplicate id".into());
            }
            let row = trace
                .iter()
                .find(|r| r["id"] == id)
                .ok_or("missing trace")?;
            let gold: Vec<String> = serde_json::from_value(item["gold"].clone())?;
            let url = gold.first().ok_or("missing gold")?;
            let target = page(url);
            if target.domain == 0 {
                continue;
            }
            let q = training_query(item["query"].as_str().ok_or("missing query")?);
            let good = features(q, target);
            let k = usize::from(target.domain - 1);
            let mut used = std::collections::HashSet::new();
            for (rank, alt) in row["urls"]
                .as_array()
                .ok_or("missing urls")?
                .iter()
                .enumerate()
            {
                let u = alt.as_str().ok_or("invalid url")?;
                let p = page(u);
                if !negative(&gold, u, target, p)
                    || (hard && !used.insert(super::metrics::canonical(u)))
                {
                    continue;
                }
                eligible[k] += 1;
                let bad = features(q, p);
                let delta: Weights = std::array::from_fn(|i| good[i] - bad[i]);
                let similar = hard
                    && (target.ops & p.ops != 0
                        || target.tags & p.tags != 0
                        || (target.width > 0 && target.width == p.width));
                let step = if similar && rank < 3 { 0.004 } else { 0.002 };
                if dot(delta, weights[k]) < if similar { 0.08 } else { 0.06 } {
                    for (w, x) in weights[k].iter_mut().zip(delta) {
                        *w = (*w + step * x).clamp(0., 0.12)
                    }
                    counts[k] += 1;
                }
            }
        }
    }
    if eligible.contains(&0) {
        return Err("missing domain pairs".into());
    }
    eprintln!("eligible {eligible:?}; pair updates {counts:?}");
    for w in weights.iter_mut().flatten() {
        *w *= scale;
    }
    println!("{}", serde_json::to_string(&weights)?);
    Ok(())
}

fn training_query(raw: &str) -> Signature {
    query(&super::positive(raw))
}
fn negative(gold: &[String], url: &str, target: Signature, candidate: Signature) -> bool {
    candidate.domain == target.domain && !super::learn::accepted(gold, url)
}
#[test]
fn training_ignores_alternate_answers_and_exclusions() {
    let q = training_query("符号なしではなく符号付き十六ビット整数");
    assert_eq!(q.kind, b'i');
    let gold = vec![
        "https://doc.rust-lang.org/primitive.i16.html".to_owned(),
        "https://doc.rust-lang.org/primitive.i32.html".to_owned(),
    ];
    let correct = page(&gold[0]);
    let alt = format!("{}#usage", gold[1]);
    assert!(!negative(&gold, &alt, correct, page(&alt)));
    let wrong = "https://doc.rust-lang.org/primitive.u32.html";
    assert!(negative(&gold, wrong, correct, page(wrong)));
}
#[test]
fn distinguishes_masks_constants_and_reverse_ops() {
    let q = query("六十四ビット幅の八要素マスク");
    let p = page("https://doc.rust-lang.org/simd/type.mask64x8.html");
    assert_eq!(features(q, p)[2], 1.);
    assert_eq!(p.lanes, 8);
    let c = page("https://doc.rust-lang.org/u32/constant.MIN.html");
    assert_eq!(c.width, 32);
    let q = query("右辺で引き算");
    let a = page("https://numpy.org/numpy.ndarray.__rsub__.html");
    let b = page("https://numpy.org/numpy.ndarray.__sub__.html");
    assert!(features(q, a)[3] > features(q, b)[3]);
}

const ARITH: &[(&str, &str)] = &[
    ("加算|足し|足す|和を", "add"),
    ("減算|引き算|差し引|引く|引いて", "sub"),
    ("乗算|掛け|かけ算", "mul"),
    ("割り算|除算|割って|割る", "truediv"),
    ("切り捨て除算|整数除算|商", "floordiv"),
    ("余り|剰余", "mod"),
    ("累乗|べき乗", "pow"),
    ("左シフト|左にずら", "lshift"),
    ("右シフト|右にずら", "rshift"),
    ("排他的論理和|排他論理和", "xor"),
    ("論理積", "and"),
    ("論理和", "or"),
    ("行列積", "matmul"),
];

fn arithmetic_bits(s: &str) -> u64 {
    // Consume the longer operation first, leaving separate occurrences intact.
    let mut rest = s.to_owned();
    let mut bits = 0;
    for (phrase, op) in [
        ("切り捨て除算", "floordiv"),
        ("整数除算", "floordiv"),
        ("排他的論理和", "xor"),
        ("排他論理和", "xor"),
        ("論理和", "or"),
    ] {
        if rest.contains(phrase) {
            bits |= arithmetic(op).0;
            rest = rest.replace(phrase, " ");
        }
    }
    bits | query_bits(&rest, ARITH)
}
#[test]
fn ambiguous_operations() {
    let bit = |op| arithmetic(op).0;
    assert_eq!(query("整数除算して上書き").arith, bit("floordiv"));
    assert_eq!(query("排他的論理和を求める").arith, bit("xor"));
    assert_eq!(
        query("論理和を取った後に加算").arith,
        bit("or") | bit("add")
    );
    assert_eq!(
        query("整数除算と通常の除算").arith,
        bit("floordiv") | bit("truediv")
    );
}
const TYPES: &[(&str, &str)] = &[
    ("定数|最大値|最小値", "constant"),
    ("最大値|上限値", "max"),
    ("最小値|下限値", "min"),
    ("トレイト|共通の振る舞い", "trait"),
    ("構造体", "struct"),
    ("列挙型", "enum"),
    ("型別名|別名", "type"),
    ("マスク", "mask"),
    ("ベクトル|レーン|並列演算", "simd"),
    ("単精度", "f32"),
    ("倍精度", "f64"),
    ("符号なし", "unsigned"),
    ("符号付き", "signed"),
];
fn arithmetic(name: &str) -> (u64, u8) {
    for (i, (_, op)) in ARITH.iter().enumerate() {
        if let Some(prefix) = name.strip_suffix(op) {
            let mode = match prefix {
                "" => 1,
                "r" => 2,
                "i" => 3,
                _ => continue,
            };
            return (1 << i, mode);
        }
    }
    (0, 0)
}
fn extra(q: Signature, p: Signature) -> f64 {
    if p.domain == 2 && p.arith != 0 && q.arith != 0 {
        if q.arith & p.arith == 0 {
            return -0.025;
        }
        return if q.mode == p.mode {
            0.082
        } else if q.mode == 1 {
            0.008
        } else {
            -0.035
        };
    }
    if p.domain != 1 {
        return 0.;
    }
    let mut d = 0.035 * f64::from((q.types & p.types).count_ones().min(3));
    if q.types & 1 != 0 && p.types & 1 == 0 && p.lanes > 0 {
        d -= 0.045
    }
    if q.width > 0 && p.width > 0 {
        d += if q.width == p.width { 0.028 } else { -0.055 };
        if q.kind != 0 && p.kind != b'm' && p.kind != q.kind {
            d -= 0.045
        }
    }
    if q.lanes > 0 && p.lanes > 0 {
        d += if q.lanes == p.lanes { 0.04 } else { -0.045 }
    }
    d
}
#[test]
fn separate_operator_directions() {
    for (s, op) in [
        ("配列に加算", "add"),
        ("右辺として加算", "radd"),
        ("加算して上書き", "iadd"),
    ] {
        let q = query(s);
        for name in ["add", "radd", "iadd"] {
            let p = page(&format!("https://numpy.org/numpy.ndarray.__{name}__.html"));
            assert_eq!(extra(q, p) > 0.05, op == name);
        }
    }
    assert_eq!(arithmetic("rshift").1, 1);
    assert_eq!(arithmetic("rrshift").1, 2);
    let q = query("符号なし八ビット整数の最大値を定数で取得");
    assert!(
        extra(
            q,
            page("https://doc.rust-lang.org/std/u8/constant.MAX.html")
        ) > extra(
            q,
            page("https://doc.rust-lang.org/std/i8/constant.MIN.html")
        )
    );
}

pub fn rust_contrast(goal: &str, docs: &[(String, String, String)], hits: &mut [(usize, f64)]) {
    let q = query(goal);
    for (i, s) in hits {
        let Some(path) = docs[*i].0.strip_prefix("https://doc.rust-lang.org/std/") else {
            continue;
        };
        let sig = page(&docs[*i].0);
        let name = path.rsplit('/').next().unwrap_or("");
        let mut delta: f64 = 0.;
        for (terms, head) in [
            ("定数|最大値|最小値", "constant."),
            ("トレイト", "trait."),
            ("列挙型", "enum."),
            ("構造体", "struct."),
            ("型別名|別名", "type."),
            ("関数", "fn."),
        ] {
            if terms.split('|').any(|x| goal.contains(x)) && name.starts_with(head) {
                delta += 0.03
            }
        }
        if q.width > 0 && sig.width > 0 {
            delta += if q.width == sig.width { 0.03 } else { -0.045 };
            if q.kind != 0 && sig.kind != b'm' {
                delta += if q.kind == sig.kind { 0.02 } else { -0.03 }
            }
        }
        if q.lanes != 0 && sig.lanes != 0 {
            delta += if q.lanes == sig.lanes { 0.05 } else { -0.05 }
        }
        if goal.contains("マスク") && sig.kind == b'm' {
            delta += 0.04
        }
        let terms = path.split(['.', '/', '_']).collect::<Vec<_>>();
        for (cue, key) in [
            ("ポインタ幅", "usize"),
            ("先頭", "leading"),
            ("末尾", "trailing"),
            ("零以外", "nonzero"),
            ("連結", "join"),
            ("環境変数", "env"),
            ("変換", "from"),
            ("切り捨て", "trunc"),
            ("反復", "iter"),
            ("桁あふれ", "overflowing"),
        ] {
            if goal.contains(cue) && terms.contains(&key) && !(key == "usize" && q.kind == b'i') {
                delta += 0.025;
            }
        }
        if q.width != 0
            && q.kind != 0
            && terms.contains(&format!("{}{}", q.kind as char, q.width).as_str())
            && q.lanes == 0
        {
            delta += 0.038
        }
        *s += delta.clamp(-0.08, 0.09);
    }
}
#[test]
fn contrast_keeps_matching_simd_shape() {
    let docs = ["u32x8", "u32x4", "i32x8"].map(|n| {
        (
            format!("https://doc.rust-lang.org/std/simd/type.{n}.html"),
            String::new(),
            String::new(),
        )
    });
    let mut h = [(0, 0.), (1, 0.), (2, 0.)];
    rust_contrast("符号なし三十二ビット整数八個", &docs, &mut h);
    assert!(h[0].1 > h[1].1 && h[0].1 > h[2].1);
}
