//! Sparse Japanese query to English path associations and pairwise corrections.
use super::*;
use serde::{Deserialize, Serialize};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::File,
    path::Path,
};
#[derive(Deserialize)]
struct Sample {
    query: String,
    url: String,
}
#[derive(Deserialize)]
struct Label {
    id: String,
    query: String,
    gold: Vec<String>,
}
#[derive(Deserialize)]
struct Prediction {
    id: String,
    urls: Vec<String>,
}
#[derive(Default, Deserialize, Serialize)]
pub struct Ranker {
    weights: BTreeMap<String, Vec<(String, f64)>>,
}
pub fn concepts(url: &str) -> BTreeSet<String> {
    static WORDS: LazyLock<Regex> = LazyLock::new(|| Regex::new("[A-Z]+[a-z]*|[a-z]+").unwrap());
    let mut terms = BTreeSet::new();
    if let Ok(u) = url::Url::parse(url) {
        for part in u.path().rsplit('/').filter(|p| !p.is_empty()).take(3) {
            for w in WORDS.find_iter(part) {
                let word = w.as_str().to_ascii_lowercase();
                if word.len() > 2
                    && !matches!(
                        word.as_str(),
                        "html"
                            | "index"
                            | "reference"
                            | "docs"
                            | "generated"
                            | "stable"
                            | "api"
                            | "web"
                    )
                {
                    terms.insert(word);
                }
            }
        }
    }
    terms
}
fn grams(q: &str) -> BTreeSet<String> {
    native_search::tokens(&positive(q))
        .into_iter()
        .filter(|k| !k.is_ascii())
        .collect()
}
#[derive(Default)]
struct Trainer {
    freq: BTreeMap<String, usize>,
    pair: BTreeMap<String, BTreeMap<String, f64>>,
}
impl Trainer {
    fn observe(&mut self, q: &str, url: &str, negative: Option<&str>) {
        let target = concepts(url);
        let other = negative.map(concepts).unwrap_or_default();
        for w in &target {
            *self.freq.entry(w.clone()).or_default() += 1;
        }
        for k in grams(q) {
            let row = self.pair.entry(k).or_default();
            for w in &target {
                *row.entry(w.clone()).or_default() += 1.;
            }
            for w in target.difference(&other) {
                if negative.is_some() {
                    *row.entry(w.clone()).or_default() += 1.;
                }
            }
            for w in other.difference(&target) {
                *row.entry(w.clone()).or_default() -= 1.;
            }
        }
    }
    fn finish(self) -> Ranker {
        let mut weights = BTreeMap::new();
        for (k, row) in self.pair {
            let n = row.values().map(|v| v.abs()).sum::<f64>();
            let mut links: Vec<_> = row
                .into_iter()
                .filter(|(_, v)| v.abs() >= 2.)
                .map(|(w, v)| {
                    let df = *self.freq.get(&w).unwrap_or(&0) as f64;
                    (w, v / ((n + 6.) * (df + 3.)).sqrt())
                })
                .collect();
            links.sort_by(|a, b| b.1.abs().total_cmp(&a.1.abs()));
            links.truncate(6);
            if !links.is_empty() {
                weights.insert(k, links);
            }
        }
        Ranker { weights }
    }
}
impl Ranker {
    pub fn apply(
        &self,
        keys: &[String],
        index: &std::collections::HashMap<String, Vec<usize>>,
        scores: &mut [f64],
    ) {
        let mut boost = vec![0.; scores.len()];
        for k in keys {
            if let Some(links) = self.weights.get(k) {
                for (w, v) in links {
                    if let Some(ids) = index.get(w) {
                        for &id in ids {
                            boost[id] += v;
                        }
                    }
                }
            }
        }
        for (s, b) in scores.iter_mut().zip(boost) {
            if *s > 0. {
                *s += 0.023 * b.tanh();
            }
        }
    }
}
fn read<T: serde::de::DeserializeOwned>(p: &Path) -> Result<T> {
    Ok(serde_json::from_reader(File::open(p)?)?)
}
pub fn fit(paths: Vec<std::path::PathBuf>) -> Result<()> {
    if paths.is_empty() || paths.len().is_multiple_of(2) {
        return Err("fit-ranker TRAIN [LABELS TRACE]...".into());
    }
    let mut t = Trainer::default();
    for x in read::<Vec<Sample>>(&paths[0])? {
        t.observe(&x.query, &x.url, None);
    }
    for pair in paths[1..].chunks_exact(2) {
        let labels: Vec<Label> = read(&pair[0])?;
        let trace: Vec<Prediction> = read(&pair[1])?;
        if labels.is_empty() || !trace.len().is_multiple_of(labels.len()) || trace.is_empty() {
            return Err("invalid trace size".into());
        }
        for (l, r) in labels.iter().zip(trace) {
            if l.id != r.id {
                return Err("misaligned training records".into());
            }
            let gold = l.gold.first().ok_or("empty gold")?;
            let negative = r.urls.first().filter(|u| !accepted(&l.gold, u));
            t.observe(&l.query, gold, negative.map(String::as_str));
        }
    }
    serde_json::to_writer(std::io::stdout().lock(), &t.finish())?;
    Ok(())
}
#[test]
fn distinguish_confusable_paths() {
    let mut t = Trainer::default();
    t.observe(
        "接続を閉じる",
        "https://example.org/connection/close",
        Some("https://example.org/connection/open"),
    );
    let model = t.finish();
    let mut s = [0.5, 0.5];
    model.apply(
        &native_search::tokens("閉じる"),
        &[("close".into(), vec![0]), ("open".into(), vec![1])].into(),
        &mut s,
    );
    assert!(s[0] > s[1]);
}

/// Attach independently generated Japanese descriptions to enumerated JSONL input.
pub fn annotate(paths: Vec<std::path::PathBuf>) -> Result<()> {
    if paths.len() < 2 {
        return Err("annotate SNAPSHOT TSV...".into());
    }
    let mut hints = BTreeMap::new();
    for path in &paths[1..] {
        for line in BufReader::new(File::open(path)?).lines() {
            let l = line?;
            let (key, text) = l
                .split_once('\t')
                .ok_or("expected zero-based row and text")?;
            if text.trim().is_empty()
                || hints
                    .insert(key.parse::<usize>()?, text.to_owned())
                    .is_some()
            {
                return Err("invalid or duplicate hint".into());
            }
        }
    }
    let mut rows = Vec::new();
    for (i, line) in BufReader::new(File::open(&paths[0])?).lines().enumerate() {
        let mut row: Value = serde_json::from_str(&line?)?;
        let hint = hints.remove(&i).ok_or("missing translation")?;
        attach(&mut row, &hint)?;
        rows.push(row);
    }
    if !hints.is_empty() {
        return Err("unused hints".into());
    }
    let mut out = std::io::stdout().lock();
    for row in rows {
        writeln!(out, "{row}")?;
    }
    Ok(())
}

/// Check query and URL isolation before scoring. Version/path aliases must be
/// handled by the corpus curator before this exact-identity check.
pub fn check_split(paths: Vec<std::path::PathBuf>) -> Result<()> {
    if paths.len() < 3 {
        return Err("check-split EVAL TRAIN DEV [PREVIOUS...]".into());
    }
    let mut queries = BTreeSet::new();
    let mut urls = BTreeSet::new();
    for x in read::<Vec<Sample>>(&paths[1])? {
        queries.insert(x.query.trim().to_owned());
        urls.insert(identity(&x.url)?);
    }
    for p in &paths[2..] {
        for x in read::<Vec<Label>>(p)? {
            queries.insert(x.query.trim().to_owned());
            for u in x.gold {
                urls.insert(identity(&u)?);
            }
        }
    }
    let labels: Vec<Label> = read(&paths[0])?;
    let mut ids = BTreeSet::new();
    if labels.is_empty() {
        return Err("no evaluation questions".into());
    }
    for x in &labels {
        if x.gold.is_empty()
            || x.query.trim().is_empty()
            || !ids.insert(&x.id)
            || !queries.insert(x.query.trim().to_owned())
        {
            return Err("duplicate or empty evaluation entry".into());
        }
        reserve_pages(&mut urls, &x.gold)?;
    }
    println!("{}", json!({"isolated":labels.len()}));
    Ok(())
}
fn identity(u: &str) -> Result<String> {
    let mut url = url::Url::parse(u)?;
    url.set_fragment(None);
    Ok(url.to_string())
}
#[test]
fn fragments_are_not_new_pages() {
    assert_eq!(
        identity("https://example.org/a#b").unwrap(),
        identity("https://example.org/a").unwrap()
    );
    assert_ne!(
        identity("https://example.org/a/").unwrap(),
        identity("https://example.org/a").unwrap()
    );
}

pub(super) fn accepted(gold: &[String], url: &str) -> bool {
    gold.iter()
        .any(|u| metrics::canonical(u) == metrics::canonical(url))
}
fn attach(row: &mut Value, hint: &str) -> Result<()> {
    let doc = if row.get("doc").is_some() {
        &mut row["doc"]
    } else {
        row
    };
    doc.as_object_mut()
        .ok_or("invalid record")?
        .entry("intents")
        .or_insert_with(|| json!([]))
        .as_array_mut()
        .ok_or("expected intent array")?
        .push(json!(hint));
    Ok(())
}
#[test]
fn wrapped_annotations_are_searchable() {
    let mut record = json!({"outcome":"ok","doc":{"url":"https://example.org","content":"text","intents":["existing"]}});
    attach(&mut record, "接続終了").unwrap();
    assert_eq!(record["doc"]["intents"], json!(["existing", "接続終了"]));
    assert!(record.get("intents").is_none());
}
#[test]
fn accepted_fragment_is_not_a_negative() {
    let gold = vec!["/open".into(), "/close#usage".into()];
    assert!(accepted(&gold, "/close"));
    assert!(accepted(&gold, "/close#other"));
    assert!(!accepted(&gold, "/close/"));
}

fn reserve_pages(seen: &mut BTreeSet<String>, gold: &[String]) -> Result<()> {
    let pages = gold
        .iter()
        .map(|u| identity(u))
        .collect::<Result<BTreeSet<_>>>()?;
    if !seen.is_disjoint(&pages) {
        return Err("overlapping evaluation URL".into());
    }
    seen.extend(pages);
    Ok(())
}
#[test]
fn same_page_allowed_within_one_label_only() {
    let mut seen = BTreeSet::new();
    let urls = [
        "https://example.org/a#first".into(),
        "https://example.org/a#second".into(),
    ];
    reserve_pages(&mut seen, &urls).unwrap();
    assert_eq!(seen.len(), 1);
    assert!(reserve_pages(&mut seen, &urls).is_err());
}

pub fn contrasts(paths: Vec<std::path::PathBuf>) -> Result<()> {
    if paths.is_empty() || !paths.len().is_multiple_of(2) {
        return Err("contrast-pairs LABELS TRACE ...".into());
    }
    let mut out = Vec::new();
    for pair in paths.chunks_exact(2) {
        let labels: Vec<Label> = read(&pair[0])?;
        let rows: Vec<Prediction> = read(&pair[1])?;
        if labels.is_empty() || rows.is_empty() || !rows.len().is_multiple_of(labels.len()) {
            return Err("invalid rounds".into());
        }
        validate_repeats(&rows, labels.len())?;
        for (l, r) in labels.iter().zip(rows) {
            if l.id != r.id {
                return Err("misaligned labels".into());
            }
            let pos = l.gold.first().ok_or("empty gold")?;
            if let Some(neg) = r.urls.iter().find(|u| !accepted(&l.gold, u)) {
                out.push([l.query.clone(), pos.clone(), neg.clone()]);
            }
        }
    }
    if out.is_empty() {
        return Err("no contrasts".into());
    }
    serde_json::to_writer(std::io::stdout().lock(), &out)?;
    Ok(())
}

// Repeated timing runs must agree; train once per question.
fn validate_repeats(rows: &[Prediction], n: usize) -> Result<()> {
    for (a, b) in rows.iter().zip(rows.iter().skip(n)) {
        if a.id != b.id || a.urls != b.urls {
            return Err("inconsistent repeated trace".into());
        }
    }
    Ok(())
}
#[test]
fn timing_repeats_must_agree() {
    let p = |id: &str, url: &str| Prediction {
        id: id.into(),
        urls: vec![url.into()],
    };
    assert!(validate_repeats(&[p("a", "x"), p("a", "x")], 1).is_ok());
    assert!(validate_repeats(&[p("a", "x"), p("b", "x")], 1).is_err());
    assert!(validate_repeats(&[p("a", "x"), p("a", "y")], 1).is_err());
}

// Build a balanced evaluation set from pre-screened, ordered operation prompts.
pub fn labels(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [input, corpus, previous @ ..] = paths.as_slice() else {
        return Err("make-labels CANDIDATES CORPUS [PRIOR_LABELS...]".into());
    };
    let mut excluded = BTreeSet::new();
    let mut pages = BTreeSet::new();
    for path in previous {
        for label in read::<Vec<Label>>(path)? {
            excluded.insert(label.query.trim().to_owned());
            for u in label.gold {
                pages.insert(identity(&u)?);
            }
        }
    }
    let rows: Vec<Value> = read(input)?;
    let group_count = rows
        .iter()
        .filter_map(|r| r["topic"].as_str())
        .collect::<BTreeSet<_>>()
        .len();
    let quota = if group_count == 10 { 10 } else { 20 };
    let mut urls = BTreeSet::new();
    for line in BufReader::new(File::open(corpus)?).lines() {
        let doc: Value = serde_json::from_str(&line?)?;
        let Some(doc) = native_search::snapshot_doc(&doc) else {
            continue;
        };
        if !previous.is_empty()
            && let Some(hints) = doc["intents"].as_array()
        {
            excluded.extend(
                hints
                    .iter()
                    .filter_map(Value::as_str)
                    .map(|x| x.trim().to_owned()),
            );
        }
        if let Some(u) = doc["url"].as_str() {
            urls.insert(u.to_owned());
        }
    }
    let mut seen = BTreeSet::new();
    let mut questions = BTreeSet::new();
    let mut ids = BTreeSet::new();
    let mut groups = BTreeMap::new();
    let mut out = Vec::new();
    for row in rows {
        let s = |k: &str| {
            row[k]
                .as_str()
                .filter(|x| !x.trim().is_empty())
                .ok_or("missing field")
        };
        let topic = s("topic")?.to_owned();
        let n = groups.entry(topic.clone()).or_insert(0usize);
        if *n >= quota {
            continue;
        }
        let id = s("id")?;
        let q = s("query")?.trim();
        let u = s("url")?;
        if !previous.is_empty()
            && (!operation_prompt(q)
                || !q.contains("たい")
                || excluded.contains(q)
                || pages.contains(&identity(u)?))
        {
            continue;
        }
        if !urls.contains(u)
            || !ids.insert(id.to_owned())
            || !questions.insert(q.to_owned())
            || !seen.insert(identity(u)?)
            || q.chars().any(|c| c.is_ascii_alphanumeric())
        {
            return Err("invalid or duplicate operation".into());
        }
        out.push(json!({"id":id,"topic":topic,"query":q,"kind":"intent","gold":[u]}));
        *n += 1;
    }
    if groups.len() * quota != 100 || out.len() != 100 {
        return Err("expected 5x20 or 10x10 questions".into());
    }
    serde_json::to_writer(std::io::stdout().lock(), &out)?;
    Ok(())
}

// Join answers by a digest of the source URL, never by model output position.
pub fn join_operations(paths: Vec<std::path::PathBuf>) -> Result<()> {
    use sha2::{Digest, Sha256};
    let [items, answers @ .., statuses] = paths.as_slice() else {
        return Err("join-operations ITEMS ANSWERS HTTP_STATUS".into());
    };
    let source: Vec<Value> = read(items)?;
    if answers.is_empty() {
        return Err("missing answers".into());
    }
    let mut responses = BTreeMap::new();
    for file in answers {
        for line in BufReader::new(File::open(file)?).lines() {
            let line = line?;
            let Some((key, q)) = line.trim().split_once(char::is_whitespace) else {
                continue;
            };
            if key.len() == 10
                && key.bytes().all(|c| c.is_ascii_hexdigit())
                && responses
                    .insert(key.to_owned(), q.trim().to_owned())
                    .is_some()
            {
                return Err("duplicate response key".into());
            }
        }
    }
    let mut ok = BTreeSet::new();
    for line in BufReader::new(File::open(statuses)?).lines() {
        let line = line?;
        if let [a, "200", b] = line.split_whitespace().collect::<Vec<_>>().as_slice()
            && a == b
        {
            ok.insert(a.to_string());
        }
    }
    let mut keys = BTreeSet::new();
    let mut out = Vec::new();
    for row in source {
        let u = row["url"].as_str().ok_or("missing URL")?;
        let key = format!("{:x}", Sha256::digest(u.as_bytes()))[..10].to_owned();
        if !keys.insert(key.clone()) {
            return Err("ambiguous source key".into());
        }
        let Some(q) = responses.get(&key) else {
            continue;
        };
        if ok.contains(u) && operation_prompt(q) {
            out.push(json!({"id":key,"topic":row["product"],"query":q,"url":u}));
        }
    }
    serde_json::to_writer(std::io::stdout().lock(), &out)?;
    Ok(())
}
pub(super) fn operation_prompt(q: &str) -> bool {
    static INVALID: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new("[a-zA-Zａ-ｚＡ-Ｚ0-9０-９/_]|読む|確認|調べ|参照|知る|使い方|仕様|説明|見る|探す|学ぶ|把握|知りたい|理解|学び|仕組み|確認したい|ナムパイ|ナンパイ|パイソン|ラスト言語|リナックス|ジャバスクリプト|モジラ|エムディーエヌ").unwrap()
    });
    (12..=75).contains(&q.chars().count())
        && q.chars().any(|c| ('ぁ'..='ん').contains(&c))
        && !INVALID.is_match(q)
}
#[test]
fn filter_prompts() {
    assert!(operation_prompt("配列の全要素を逆順に並べ替えたい"));
    assert!(!operation_prompt("配列の並べ替えの仕組みを知りたい"));
    assert!(!operation_prompt("配列をNumPyで逆順に並べたい"));
}

/// Prepare keyed, bounded excerpts locally. Never invoke a provider here.
pub fn operation_batches(paths: Vec<std::path::PathBuf>) -> Result<()> {
    use sha2::{Digest, Sha256};
    let [items] = paths.as_slice() else {
        return Err("operation-batches ITEMS".into());
    };
    let source: Vec<Value> = read(items)?;
    let mut keys = BTreeSet::new();
    let mut rows = Vec::new();
    for item in source {
        let url = item["url"].as_str().ok_or("missing URL")?;
        let desc = item["desc"].as_str().ok_or("missing excerpt")?;
        let key = format!("{:x}", Sha256::digest(url.as_bytes()))[..10].to_owned();
        if !keys.insert(key.clone()) {
            return Err("ambiguous source key".into());
        }
        let excerpt = desc
            .chars()
            .take(510)
            .collect::<String>()
            .replace(['\r', '\n'], " ");
        rows.push(json!({"key":key,"url":url,"excerpt":excerpt}));
    }
    for batch in rows.chunks(10) {
        println!("{}", serde_json::to_string(batch)?);
    }
    Ok(())
}

/// Materialize a previously selected list from local JSONL, preserving order.
pub fn extract_operations(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [index, manifest] = paths.as_slice() else {
        return Err("extract-operations INDEX MANIFEST".into());
    };
    let mut rows: Vec<Value> = read(manifest)?;
    let mut ids = BTreeMap::new();
    for (i, r) in rows.iter().enumerate() {
        let url = r["url"].as_str().ok_or("missing URL")?;
        if ids.insert(url.to_owned(), i).is_some() {
            return Err("duplicate URL".into());
        }
    }
    for line in BufReader::new(File::open(index)?).lines() {
        let doc: Value = serde_json::from_str(&line?)?;
        let Some(&i) = doc["url"].as_str().and_then(|u| ids.get(u)) else {
            continue;
        };
        let text = doc["content"]
            .as_str()
            .filter(|v| !v.is_empty())
            .or_else(|| doc["summary"].as_str())
            .ok_or("missing excerpt")?;
        let excerpt = text
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .chars()
            .take(750)
            .collect::<String>();
        rows[i]["desc"] = json!(format!(
            "{} {excerpt}",
            doc["title"].as_str().unwrap_or_default()
        ));
        ids.remove(doc["url"].as_str().unwrap());
    }
    if !ids.is_empty() {
        return Err("manifest URL absent from index".into());
    }
    serde_json::to_writer(std::io::stdout().lock(), &rows)?;
    Ok(())
}

/// Select reproducible source pools. Rules are [topic, URL prefix, pool size].
pub fn select_sources(paths: Vec<std::path::PathBuf>) -> Result<()> {
    use sha2::{Digest, Sha256};
    let [index, config, excluded] = paths.as_slice() else {
        return Err("select-sources INDEX RULES EXCLUDED_URLS".into());
    };
    let rules: Vec<(String, String, usize)> = read(config)?;
    let mut seen = BTreeSet::new();
    for url in read::<Vec<String>>(excluded)? {
        seen.insert(identity(&url)?);
    }
    let mut pools = vec![Vec::new(); rules.len()];
    for line in BufReader::new(File::open(index)?).lines() {
        let row: Value = serde_json::from_str(&line?)?;
        let Some(u) = row["url"].as_str() else {
            continue;
        };
        let Some(i) = rules
            .iter()
            .position(|(_, prefix, _)| u.starts_with(prefix))
        else {
            continue;
        };
        let text = row["content"]
            .as_str()
            .filter(|s| !s.is_empty())
            .or_else(|| row["summary"].as_str())
            .unwrap_or("");
        if text.chars().count() < 55 || !seen.insert(identity(u)?) {
            continue;
        }
        pools[i].push((Sha256::digest(u.as_bytes()), u.to_owned()));
    }
    let mut out = Vec::new();
    for ((topic, _, n), mut pool) in rules.into_iter().zip(pools) {
        pool.sort_unstable();
        eprintln!("{topic} available {}", pool.len());
        for (_, url) in pool.into_iter().take(n) {
            out.push(json!({"url":url,"product":topic}));
        }
    }
    serde_json::to_writer(std::io::stdout().lock(), &out)?;
    Ok(())
}

/// Combine the frozen legacy exclusion set with subsequent training and test pages.
pub fn exclude_sources(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [legacy, prior @ ..] = paths.as_slice() else {
        return Err("exclude-sources LEGACY [LABELS...]".into());
    };
    let mut urls = BTreeSet::new();
    for u in read::<Vec<String>>(legacy)? {
        urls.insert(identity(&u)?);
    }
    for path in prior {
        for row in read::<Vec<Value>>(path)? {
            if let Some(gold) = row["gold"].as_array().filter(|x| !x.is_empty()) {
                for u in gold {
                    urls.insert(identity(u.as_str().ok_or("invalid gold URL")?)?);
                }
            } else {
                urls.insert(identity(row["url"].as_str().ok_or("missing URL")?)?);
            }
        }
    }
    serde_json::to_writer(std::io::stdout().lock(), &urls)?;
    Ok(())
}

pub fn filter_operations(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [input] = paths.as_slice() else {
        return Err("filter-operations INPUT".into());
    };
    let mut rows: Vec<Value> = read(input)?;
    rows.retain(|r| {
        r["query"].as_str().is_some_and(|q| {
            operation_prompt(q)
                && ![
                    "講演",
                    "視聴",
                    "交流会",
                    "協力者の名前",
                    "研究開発の試行",
                    "書籍を",
                    "書籍の",
                ]
                .iter()
                .any(|x| q.contains(x))
        })
    });
    serde_json::to_writer(std::io::stdout().lock(), &rows)?;
    Ok(())
}
