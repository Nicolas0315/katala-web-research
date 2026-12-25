//! Offline retrieval over local Katala records and RustCrawl output.
use super::*;
use std::{collections::HashMap, fs::File, io::Read, path::Path};

#[derive(Default)]
pub struct Index {
    independent: Option<parallel_search::Channel>,
    evidence: evidence::Evidence,
    specialist: technical::Specialist,
    tech: technical::Tags,
    web: python_pages::Pages,
    recall: bool,
    python: python_pages::Pages,
    contracts: contracts::Sparse,
    top: Option<pairwise::Model>,
    context: Option<context::Context>,
    rescue: bool,
    calibrated: bool,
    sections: sections::Sections,
    retention: bool,
    operations: bool,
    sqlite_terms: bool,
    domains: HashMap<String, body::Model>,
    first: Option<body::Model>,
    domain_recovery: bool,
    passage_rescue: bool,
    body: Option<(body::Model, Vec<body::Passage>)>,
    intent: Option<intent::Model>,
    ranker: Option<learn::Ranker>,
    paths: HashMap<String, Vec<usize>>,
    goals: Vec<intent::Goal>,
    hosts: Vec<String>,
    pub(super) views: Vec<String>,
    #[cfg(feature = "neural")]
    models: Option<neural::Models>,
    pub(super) docs: Vec<(String, String, String)>,
    guide: Option<guide::Guide>,
    postings: HashMap<String, Vec<(usize, f64)>>,
    seen: HashSet<String>,
}
pub fn tokens(s: &str) -> Vec<String> {
    static TOKEN: LazyLock<Regex> =
        LazyLock::new(|| Regex::new("[a-z0-9_]+|[一-龥々ァ-ヶーぁ-ん]+").unwrap());
    let mut out = Vec::new();
    for word in TOKEN.find_iter(&s.to_lowercase()) {
        let w = word.as_str();
        if w.is_ascii() {
            out.push(w.to_owned());
            continue;
        }
        let c: Vec<_> = w.chars().collect();
        for n in 2..=3 {
            for piece in c.windows(n) {
                out.push(piece.iter().collect())
            }
        }
    }
    out
}
pub fn snapshot_doc(row: &Value) -> Option<&Value> {
    if matches!(
        row["outcome"].as_str(),
        Some("error" | "duplicate" | "summary")
    ) || row["ok"] == false
    {
        return None;
    }
    let d = row.get("doc").unwrap_or(row);
    let meta = &d["meta"];
    if meta["noindex"] == true
        || meta["status"]
            .as_u64()
            .is_some_and(|n| !(200..300).contains(&n))
    {
        return None;
    }
    Some(d)
}

#[test]
fn snapshot_formats() {
    let d = json!({"url":"https://example.org","intents":["指定して保存する"]});
    assert_eq!(snapshot_doc(&d), Some(&d));
    assert_eq!(snapshot_doc(&json!({"outcome":"ok","doc":d})), Some(&d));
    assert!(snapshot_doc(&json!({"outcome":"error","doc":d})).is_none());
    assert!(snapshot_doc(&json!({"doc":{"meta":{"noindex":true}}})).is_none());
}
impl Index {
    fn add(&mut self, row: Value) -> Result<()> {
        let Some(d) = snapshot_doc(&row) else {
            return Ok(());
        };
        let url = d["url"].as_str().ok_or("missing URL")?;
        let parsed = url::Url::parse(url)?;
        if !matches!(parsed.scheme(), "http" | "https")
            || !parsed.username().is_empty()
            || parsed.password().is_some()
        {
            return Err("expected public-format HTTP(S) URL".into());
        }
        let title = d["title"]
            .as_str()
            .or_else(|| d["meta"]["title"].as_str())
            .unwrap_or(url);
        let body = d["content"]
            .as_str()
            .or_else(|| d["summary"].as_str())
            .ok_or("missing content")?;
        if !self.seen.insert(url.to_owned()) {
            return Ok(());
        }
        if let Some(c) = &mut self.context {
            c.add(d, title, body);
        }
        self.hosts
            .push(parsed.host_str().unwrap_or_default().into());
        let id = self.docs.len();
        if let Some(channel) = &mut self.independent {
            channel.add(url, title, body);
        }
        let mut weights: HashMap<String, f64> = HashMap::new();
        let mut field = |s: &str, weight: f64| {
            let words = tokens(s);
            let mut counts = HashMap::new();
            for word in &words {
                *counts.entry(word).or_insert(0.) += 1.;
            }
            for (word, n) in counts {
                *weights.entry(word.clone()).or_default() +=
                    weight * 2.2 * n / (n + 0.5 + 0.7 * words.len() as f64 / 160.);
            }
        };
        field(title, 2.);
        field(parsed.path(), 0.5);
        field(body, 1.);
        if self.sqlite_terms && matches!(parsed.host_str(), Some("sqlite.org" | "www.sqlite.org")) {
            field(&title.replace('_', " "), 2.0);
            field(
                &body.chars().take(650).collect::<String>().replace('_', " "),
                1.4,
            );
        }
        let host = parsed.host_str().unwrap_or_default();
        let recover = self.domain_recovery
            && matches!(host, "docs.python.org" | "ja.react.dev" | "numpy.org");
        if recover {
            let intro = clean_intro(body);
            field(&intro, 2.2);
            let words = parsed
                .path()
                .split(['/', '.', '_', '-'])
                .filter(|s| s.len() > 2)
                .collect::<Vec<_>>()
                .join(" ");
            field(&words, 1.6);
        }
        if matches!(parsed.host_str(), Some("www.postgresql.jp" | "numpy.org")) {
            let terms = parsed
                .path()
                .split(['/', '.', '-', '_'])
                .filter(|s| s.len() > 2)
                .collect::<Vec<_>>()
                .join(" ");
            field(&terms, 1.8);
            field(
                &body
                    .lines()
                    .filter(|l| {
                        l.contains("Parameters")
                            || l.contains("Returns")
                            || l.contains("構文")
                            || l.contains("概要")
                    })
                    .take(6)
                    .map(|l| l.chars().take(160).collect::<String>())
                    .collect::<Vec<_>>()
                    .join(" "),
                1.4,
            );
        }
        if matches!(
            parsed.host_str(),
            Some("numpy.org" | "doc.rust-lang.org" | "docs.rs")
        ) {
            let contract = signature(body);
            if !contract.is_empty() {
                field(&contract, 1.5);
            }
        }
        if let Some(goals) = d["intents"].as_array() {
            field(
                &goals
                    .iter()
                    .filter_map(Value::as_str)
                    .collect::<Vec<_>>()
                    .join(" "),
                3.,
            );
        }
        for (k, v) in weights {
            self.postings.entry(k).or_default().push((id, v));
        }
        let goals = d["intents"]
            .as_array()
            .into_iter()
            .flatten()
            .filter_map(Value::as_str)
            .take(3)
            .collect::<Vec<_>>()
            .join(" ");
        let intro = if recover {
            clean_intro(body)
        } else {
            body.chars().take(150).collect()
        };
        self.views.push(format!(
            "検索文書: {goals} {title} {}",
            intro.chars().take(220).collect::<String>()
        ));
        if std::env::var("KWR_RANK28").as_deref() == Ok("1") {
            self.evidence.add(title, body);
        }
        self.goals.push(intent::Goal::parse(&self.views[id]));
        self.docs
            .push((url.into(), title.into(), body.chars().take(360).collect()));
        Ok(())
    }
    pub fn load(path: &Path) -> Result<Self> {
        let mut idx = Self {
            independent: (std::env::var("KWR_RANK30").as_deref() == Ok("1"))
                .then(parallel_search::Channel::default),
            guide: std::env::var_os("KWR_GUIDE")
                .map(|p| guide::Guide::load(p.into()))
                .transpose()?,
            top: std::env::var_os("KWR_TOP")
                .map(|p| pairwise::Model::load(p.into()))
                .transpose()?,
            context: std::env::var_os("KWR_CONTEXT")
                .map(|p| context::Context::load(p.into()))
                .transpose()?,
            rescue: std::env::var("KWR_RESCUE").as_deref() == Ok("1"),
            calibrated: std::env::var("KWR_CALIBRATE").as_deref() == Ok("1"),
            retention: std::env::var("KWR_RETENTION").as_deref() == Ok("1"),
            operations: std::env::var("KWR_OPERATIONS").as_deref() == Ok("1"),
            sqlite_terms: std::env::var("KWR_SQLITE_TERMS").as_deref() == Ok("1"),
            domain_recovery: std::env::var("KWR_DOMAIN_RECOVERY").as_deref() == Ok("1"),
            ..Self::default()
        };
        if path.extension().is_some_and(|v| v == "db" || v == "sqlite") {
            let db = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
            let mut stmt = db.prepare("SELECT url,title,content FROM pages ORDER BY rowid")?;
            let mut rows = stmt.query([])?;
            while let Some(row) = rows.next()? {
                idx.add(json!({"url":row.get::<_,String>(0)?,"title":row.get::<_,String>(1)?,"content":row.get::<_,String>(2)?}))?;
            }
        } else {
            let mut file = BufReader::new(File::open(path)?);
            loop {
                let mut line = String::new();
                let n = file.by_ref().take(8_388_609).read_line(&mut line)?;
                if n == 0 {
                    break;
                }
                if n > 8_388_608 {
                    return Err("record exceeds 8 MiB".into());
                }
                if !line.trim().is_empty() {
                    idx.add(serde_json::from_str(&line)?)?;
                }
            }
        }
        if idx.docs.is_empty() {
            return Err("empty document index".into());
        }
        if let Some(path) = std::env::var_os("KWR_INTENT_MODEL") {
            idx.intent = Some(serde_json::from_reader(File::open(path)?)?);
        }
        if let Some(path) = std::env::var_os("KWR_RANKER") {
            idx.ranker = Some(serde_json::from_reader(File::open(path)?)?);
        }
        if idx.operations || idx.ranker.is_some() {
            for (i, (url, _, _)) in idx.docs.iter().enumerate() {
                for w in learn::concepts(url) {
                    idx.paths.entry(w).or_default().push(i);
                }
            }
        }
        if let Some(path) = std::env::var_os("KWR_BODY_MODEL") {
            let model = serde_json::from_reader(File::open(path)?)?;
            let passages = idx
                .docs
                .iter()
                .map(|(_, t, b)| body::Passage::new(t, b))
                .collect();
            idx.passage_rescue = std::env::var("KWR_PASSAGE_RESCUE").as_deref() == Ok("1");
            idx.body = Some((model, passages));
        }
        if let Some(p) = std::env::var_os("KWR_DOMAINS") {
            idx.domains = serde_json::from_reader(File::open(p)?)?;
        }
        if let Some(path) = std::env::var_os("KWR_FIRST") {
            idx.first = Some(serde_json::from_reader(File::open(path)?)?);
        }
        idx.recall = std::env::var("KWR_RANK29").as_deref() == Ok("1");
        if let Some(p) = std::env::var_os("KWR_SECTIONS") {
            if idx.recall {
                idx.web = python_pages::Pages::load_web(p.clone().into(), &idx.docs)?;
            }
            idx.sections = sections::Sections::load(p.into(), &idx.docs)?;
        }
        if let Some(path) = std::env::var_os("KWR_CONTRACTS") {
            idx.contracts = contracts::load(path.into(), &idx.docs)?;
        }
        if let Some(path) = std::env::var_os("KWR_PYTHON_PAGES") {
            idx.python = python_pages::Pages::load(path.into(), &idx.docs)?;
        }
        if let Some(path) = std::env::var_os("KWR_RANK25") {
            idx.specialist = technical::Specialist::load(path.into(), &idx.docs)?;
        }
        if std::env::var("KWR_TECH").as_deref() == Ok("1") {
            idx.tech = technical::Tags::new(&idx.docs);
        }
        if let Some(channel) = &mut idx.independent
            && let Some(p) = std::env::var_os("KWR_ERRORS")
        {
            channel.train(serde_json::from_reader(File::open(p)?)?);
        }
        Ok(idx)
    }
    #[cfg(feature = "neural")]
    pub fn neural(mut self, dir: &Path, cache: &Path) -> Result<Self> {
        let mut m = neural::Models::load(dir, cache, &self.views)?;
        if let Some(p) = std::env::var_os("KWR_CONTRAST") {
            m.adapt(&self.docs, Path::new(&p))?;
        }
        self.models = Some(m);
        Ok(self)
    }
    pub fn search(&self, q: &Value) -> Result<Value> {
        let raw = q.as_str().unwrap_or_default().trim();
        if raw.is_empty() || raw.chars().count() > 500 {
            return Ok(Value::Null);
        }
        if positive(raw).trim().is_empty() {
            return Ok(
                json!({"queries":[raw],"results":[],"external_attempted":false,"warnings":[],"candidates":[],"shortlist":[],"evidence":"missing","evidence_policy":{"allow_claim":false,"next":"abstain"}}),
            );
        }
        let mut score = vec![0.; self.docs.len()];
        let goal = positive(raw);
        let fusion = std::env::var("KWR_FUSION").as_deref() == Ok("1");
        let mut keys = tokens(&goal);
        keys.sort();
        keys.dedup();
        let mut lexical_keys = keys.clone();
        lexical_keys.extend(expand_terms(&goal));
        if self.sqlite_terms {
            lexical_keys.extend(sqlite_expansions(&goal));
        }
        let vote = self.intent.as_ref().and_then(|m| m.predict(&keys));
        let groups = if self.operations
            && (!self.retention || math_route(&goal, vote))
            && [
                "配列",
                "行列",
                "多項式",
                "複素数",
                "次元",
                "乱数",
                "ベクトル",
                "標準偏差",
                "中央値",
            ]
            .iter()
            .any(|w| goal.contains(w))
        {
            operation_groups(&goal)
        } else {
            Vec::new()
        };
        let mut matched = HashMap::<usize, f64>::new();
        for words in &groups {
            let mut ids = HashSet::new();
            for w in words.split_whitespace() {
                lexical_keys.push(w.to_owned());
                if let Some(list) = self.paths.get(w) {
                    ids.extend(
                        list.iter()
                            .copied()
                            .filter(|&i| self.hosts[i] == "numpy.org"),
                    );
                }
            }
            for id in ids {
                *matched.entry(id).or_default() += 1. / groups.len() as f64;
            }
        }
        lexical_keys.sort();
        lexical_keys.dedup();
        for key in &lexical_keys {
            if let Some(list) = self.postings.get(key) {
                let idf = ((self.docs.len() as f64 + 1.) / (list.len() as f64 + 0.5)).ln();
                for &(i, w) in list {
                    score[i] += w * idf;
                }
            }
        }
        #[cfg(feature = "neural")]
        let signals = if let Some(model) = &self.models {
            let lexical = score.clone();
            let dense = model.score(
                &goal,
                &mut score,
                std::env::var("KWR_E5_GLOSS").as_deref() == Ok("1"),
            )?;
            Some((lexical, dense, score.clone()))
        } else {
            None
        };
        if let Some((domain, margin)) = vote {
            for (s, h) in score.iter_mut().zip(&self.hosts) {
                if *s > 0. && h.trim_start_matches("www.") == domain.trim_start_matches("www.") {
                    *s += 0.04 * margin
                }
            }
        }
        if self.domain_recovery
            && let Some(domain) = target_domain(&goal)
        {
            for (s, h) in score.iter_mut().zip(&self.hosts) {
                if *s > 0. && h.trim_start_matches("www.") == domain.trim_start_matches("www.") {
                    *s += 0.045;
                }
            }
        }
        for (&id, &coverage) in &matched {
            if score[id] > 0. {
                score[id] += 0.14 * coverage;
            }
        }
        let expanded = self.guide.as_ref().map(|g| g.expand(&goal));
        let sections = self.sections.matches(expanded.as_deref().unwrap_or(&goal));
        for (&i, (value, _)) in &sections {
            if score[i] > 0. {
                score[i] += 0.0015 * value.min(45.);
            }
        }
        let api = if self.rescue { api_cues(&goal) } else { vec![] };
        let affinity = |id: usize| -> f64 {
            let url = &self.docs[id].0;
            if api.is_empty()
                || !(url.starts_with("https://doc.rust-lang.org/")
                    || url.starts_with("https://developer.mozilla.org/")
                        && url.contains("/Web/API/"))
            {
                return 0.;
            }
            let path = url
                .trim_end_matches('/')
                .rsplit('/')
                .take(2)
                .collect::<Vec<_>>()
                .join("/");
            api.iter()
                .filter(|group| group.split('|').any(|word| api_token(&path, word)))
                .count() as f64
                / api.len() as f64
        };
        let evidence = self.context.as_ref().map(|c| c.scores(&goal));
        if let Some(v) = &evidence {
            for (i, (s, x)) in score.iter_mut().zip(v).enumerate() {
                if *s > 0. {
                    *s += 0.012 * x * context_weight(self.calibrated, &self.hosts[i]);
                }
            }
        }
        if !self.contracts.is_empty() {
            let q = contracts::query(&goal);
            if q != 0 {
                for (id, m) in &self.contracts {
                    let s = &mut score[*id];
                    if *s > 0. {
                        *s += 0.016 * contracts::similarity(q, *m);
                    }
                }
            }
        }
        if self.top.is_some() {
            let mut ids: Vec<_> = score
                .iter()
                .enumerate()
                .filter(|(_, v)| **v > 0.)
                .map(|(i, _)| i)
                .collect();
            if ids.len() > 128 {
                ids.select_nth_unstable_by(128, |a, b| {
                    score[*b].total_cmp(&score[*a]).then(a.cmp(b))
                });
                ids.truncate(128);
            }
            for i in ids {
                score[i] += 0.006 * pairwise::cues(&goal, &self.docs[i].0);
            }
        }
        let intent = intent::Goal::parse(&goal);
        for (s, doc) in score.iter_mut().zip(&self.goals) {
            if *s > 0. {
                *s += intent.affinity(*doc);
            }
        }
        if let Some(r) = &self.ranker {
            r.apply(&keys, &self.paths, &mut score);
        }
        #[cfg(feature = "neural")]
        let used_e5 = signals
            .as_ref()
            .is_some_and(|(_, (_, aux), _)| !aux.is_empty());
        #[cfg(feature = "neural")]
        let intent_channel = signals.as_ref().map(|(_, _, base)| {
            score
                .iter()
                .zip(base)
                .map(|(s, b)| s - b)
                .collect::<Vec<f64>>()
        });
        let mut hits: Vec<_> = score
            .iter()
            .copied()
            .enumerate()
            .filter(|(_, s)| *s > 0.)
            .collect();
        let order = |a: &(usize, f64), b: &(usize, f64)| b.1.total_cmp(&a.1).then(a.0.cmp(&b.0));
        if hits.len() > 64 {
            hits.select_nth_unstable_by(64, order);
            hits.truncate(64)
        }
        hits.sort_by(order);
        #[cfg(feature = "neural")]
        let mut anchors = Vec::new();
        #[cfg(feature = "neural")]
        let hybrid = std::env::var("KWR_RANK27").as_deref() == Ok("1");
        #[cfg(feature = "neural")]
        if let Some(((lexical, (dense, aux), _), bias)) = signals.zip(intent_channel) {
            let intent_scores: Vec<f64> = bias
                .iter()
                .zip(&lexical)
                .map(|(b, l)| if *b > 0. { b + 0.0001 * l } else { 0. })
                .collect();
            if self.retention {
                for ch in [&dense, &lexical] {
                    if let Some(i) = (0..score.len())
                        .filter(|&i| score[i] > 0. && ch[i] > 0.)
                        .max_by(|&a, &b| ch[a].total_cmp(&ch[b]).then(b.cmp(&a)))
                    {
                        anchors.push(i);
                    }
                }
            }
            if hybrid {
                let mut channels: Vec<&[f64]> = vec![&dense, &lexical, &intent_scores];
                if !aux.is_empty() {
                    channels.push(&aux);
                }
                let agreement = consensus(&score, &channels);
                for &(i, v) in agreement.iter().take(24) {
                    score[i] += 0.14 * v;
                    if let Some(h) = hits.iter_mut().find(|h| h.0 == i) {
                        h.1 = score[i]
                    } else {
                        hits.push((i, score[i]))
                    }
                }
                hits.sort_by(order);
                if self.retention {
                    for &(i, _) in agreement.iter().take(2) {
                        if !anchors.contains(&i) {
                            anchors.push(i)
                        }
                    }
                }
            }
            hits = if aux.is_empty() {
                fuse(&hits, &score, [&dense, &lexical, &intent_scores])
            } else {
                fuse(&hits, &score, [&aux, &dense, &lexical, &intent_scores])
            };
        }
        #[cfg(feature = "neural")]
        if self.retention {
            let mut preferred = anchors.clone();
            if let Some((host, margin)) = vote
                && margin >= 0.18
            {
                let mut pool = score
                    .iter()
                    .copied()
                    .enumerate()
                    .filter(|(i, s)| {
                        *s > 0.
                            && self.hosts[*i].trim_start_matches("www.")
                                == host.trim_start_matches("www.")
                    })
                    .collect::<Vec<_>>();
                if pool.len() > 6 {
                    pool.select_nth_unstable_by(6, order);
                    pool.truncate(6);
                }
                pool.sort_by(order);
                preferred.extend(pool.into_iter().map(|x| x.0));
            }
            for &i in &preferred {
                if !hits.iter().any(|x| x.0 == i) {
                    hits.push((i, score[i]));
                }
            }
            retain_evidence(&mut hits, 64, &preferred);
            hits.sort_by(order);
        }
        // Let learned passage evidence rescue a few pages just outside the cutoff.
        if let Some((model, docs)) = &self.body
            && self.passage_rescue
            && hits.len() == 64
        {
            let selected = hits.iter().map(|h| h.0).collect::<HashSet<_>>();
            let mut pool = score
                .iter()
                .copied()
                .enumerate()
                .filter(|(id, s)| *s > 0. && !selected.contains(id))
                .collect::<Vec<_>>();
            if pool.len() > 24 {
                pool.select_nth_unstable_by(24, order);
                pool.truncate(24);
            }
            let merit =
                |(id, s): &(usize, f64)| *s + 0.065 * model.predict(&docs[*id], &keys, intent);
            let mut tail = hits.split_off(60);
            tail.extend(pool);
            let mut ranked = tail.into_iter().map(|h| (merit(&h), h)).collect::<Vec<_>>();
            ranked.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.0.cmp(&b.1.0)));
            hits.extend(ranked.into_iter().take(4).map(|x| x.1));
        }
        let python = self.python.search(&keys);
        if !python.is_empty() {
            let mut preferred = vec![];
            for &(id, evidence, _) in &python {
                let boost = 0.00055 * evidence.min(80.);
                if let Some(item) = hits.iter_mut().find(|x| x.0 == id) {
                    item.1 += boost;
                } else if preferred.len() < 2 {
                    hits.push((id, score[id] + boost));
                }
                if preferred.len() < 2 {
                    preferred.push(id);
                }
            }
            hits.sort_by(order);
            retain_evidence(&mut hits, 64, &preferred);
        }
        let web = self.web.web_matches(&goal);
        if !web.is_empty() {
            let mut keep = Vec::new();
            for &(id, value, _) in web.iter().take(6) {
                let boost = 0.001 * value.min(75.);
                if let Some(h) = hits.iter_mut().find(|h| h.0 == id) {
                    h.1 += boost
                } else {
                    hits.push((id, score[id] + boost));
                }
                keep.push(id);
            }
            hits.sort_by(order);
            retain_evidence(&mut hits, 64, &keep);
        }
        if let Some(channel) = &self.independent {
            let standalone = channel.retrieve(&goal);
            let mut preferred = Vec::new();
            for (r, (i, _)) in standalone.into_iter().take(6).enumerate() {
                let bump = 0.16 / (5 + r) as f64;
                if let Some(h) = hits.iter_mut().find(|h| h.0 == i) {
                    h.1 += bump;
                } else {
                    hits.push((i, score[i] + bump));
                }
                preferred.push(i);
            }
            hits.sort_by(order);
            retain_evidence(&mut hits, 64, &preferred);
        }
        self.evidence.apply(&goal, &mut hits);
        self.tech.apply(&goal, &mut hits);
        let enhanced = std::env::var("KWR_RANK26").as_deref() == Ok("1");
        let bonuses = self.specialist.bonuses(enhanced, &goal, &hits);
        let adjust = |hits: &mut [(usize, f64)], scale: f64| {
            if !bonuses.is_empty() {
                for (id, s) in hits {
                    if let Some((_, b)) = bonuses.iter().find(|(i, _)| i == id) {
                        *s += scale * b;
                    }
                }
            }
        };
        adjust(&mut hits, 0.7);
        let precise = std::env::var("KWR_RANK24").as_deref() == Ok("1");
        if precise {
            technical::refine(&goal, &self.docs, &mut hits, 0.7);
        }
        hits.sort_by(order);
        let candidates: Vec<_> = hits.iter().map(|(i, _)| &self.docs[*i].0).collect();
        if let Some((model, docs)) = &self.body {
            for (id, s) in &mut hits {
                let global = model.predict(&docs[*id], &keys, intent);
                let local = self
                    .domains
                    .get(self.hosts[*id].trim_start_matches("www."))
                    .map_or(global, |m| m.predict(&docs[*id], &keys, intent));
                let fraction = if self.calibrated {
                    match self.hosts[*id].as_str() {
                        "developer.mozilla.org" => 0.1,
                        "numpy.org" => 0.4,
                        _ => 0.25,
                    }
                } else {
                    0.25
                };
                *s += 0.065 * ((1. - fraction) * global + fraction * local);
            }
            hits.sort_by(order);
        }
        #[cfg(feature = "neural")]
        if self.models.is_some() {
            // Let strong multi-term matches compete before the expensive rerank.
            let mut support = vec![0.; self.docs.len()];
            for k in &keys {
                if let Some(list) = self
                    .postings
                    .get(k)
                    .filter(|l| l.len() < self.docs.len() / 20)
                {
                    let weight = ((self.docs.len() + 1) as f64 / (list.len() + 1) as f64).ln();
                    for &(id, _) in list {
                        support[id] += weight;
                    }
                }
            }
            for (id, s) in &mut hits {
                *s += 0.0003 * support[*id].min(90.);
            }
            hits.sort_by(order);
            if self.rescue {
                for (id, s) in &mut hits {
                    *s += 0.008 * affinity(*id);
                }
                hits.sort_by(order);
                if let Some(v) = &evidence
                    && let Some((id, _)) = hits
                        .iter()
                        .take(32)
                        .rev()
                        .filter(|x| v[x.0].is_finite())
                        .max_by(|a, b| v[a.0].total_cmp(&v[b.0]))
                    && v[*id] > 0.5
                    && !anchors.contains(id)
                {
                    anchors.push(*id);
                }
            }
            if enhanced {
                let mut strong: Vec<_> = bonuses.iter().filter(|(_, b)| *b >= 0.065).collect();
                strong.sort_by(|a, b| b.1.total_cmp(&a.1));
                for &(id, _) in strong.into_iter().take(2) {
                    if !anchors.contains(&id) {
                        anchors.push(id);
                    }
                }
            }
            if hybrid {
                anchors.sort_unstable();
                anchors.dedup();
                anchors.retain(|i| hits.iter().any(|h| h.0 == *i));
                anchors.sort_by_key(|i| hits.iter().position(|h| h.0 == *i));
                anchors.truncate(5);
            }
            if self.recall {
                let infra = |i: usize| {
                    matches!(
                        self.hosts[i].as_str(),
                        "docs.docker.com" | "developers.cloudflare.com"
                    )
                };
                if hits.iter().take(8).any(|h| infra(h.0))
                    || ["コンテナ", "イメージ", "エッジ", "配信網", "ビルド"]
                        .iter()
                        .any(|x| goal.contains(x))
                {
                    for (id, _) in hits.iter().filter(|h| infra(h.0)).take(4) {
                        if !anchors.contains(id) {
                            anchors.push(*id)
                        }
                    }
                }
                if let Some(&(id, v, _)) = web.first()
                    && v >= 38.
                    && !anchors.contains(&id)
                {
                    anchors.push(id)
                }
            }
            let compact = std::env::var("KWR_COMPACT").as_deref() == Ok("1")
                && !hits
                    .iter()
                    .take(5)
                    .any(|(i, _)| self.hosts[*i] == "doc.rust-lang.org");
            let budget = rerank_budget(
                &hits,
                std::env::var("KWR_WIDE_RERANK").as_deref() == Ok("1"),
            );
            if self.retention {
                retain_evidence(
                    &mut hits,
                    if self.context.is_some() {
                        if self.rescue {
                            if fusion {
                                if compact {
                                    budget.clamp(
                                        if hybrid { 12 } else { 10 },
                                        if enhanced { 12 } else { 14 },
                                    )
                                } else {
                                    if enhanced {
                                        budget.clamp(if hybrid { 16 } else { 14 }, 16)
                                    } else {
                                        budget.clamp(16, 18)
                                    }
                                }
                            } else {
                                budget.clamp(12, 16)
                            }
                        } else {
                            budget.clamp(9, 13)
                        }
                    } else {
                        budget.max(11)
                    },
                    &anchors,
                );
            } else {
                hits.truncate(budget);
            }
        }
        let protected = if self.calibrated {
            hits.iter()
                .take(5)
                .filter(|(id, _)| {
                    self.docs[*id]
                        .0
                        .starts_with("https://developer.mozilla.org/")
                        && self.docs[*id].0.contains("/Web/API/")
                })
                .map(|x| x.0)
                .collect::<Vec<_>>()
        } else {
            Vec::new()
        };
        let prior: Vec<_> = hits
            .iter()
            .take(if fusion { 8 } else { 0 })
            .map(|x| x.0)
            .collect();
        let shortlist: Vec<_> = hits.iter().map(|(i, _)| &self.docs[*i].0).collect();
        #[cfg(feature = "neural")]
        if let Some(model) = &self.models {
            model.refine(
                &goal,
                &self.views,
                &self.docs,
                &mut hits,
                self.guide.as_ref(),
            )?;
            hits.sort_by(order);
        }
        if let Some(model) = &self.first {
            let count = hits.len().min(5);
            for (id, s) in &mut hits[..count] {
                let (_, title, text) = &self.docs[*id];
                let temp;
                let passage = if let Some((_, docs)) = &self.body {
                    &docs[*id]
                } else {
                    temp = body::Passage::new(title, text);
                    &temp
                };
                *s += 0.045 * model.predict(passage, &keys, intent);
            }
            hits[..count].sort_by(order);
        }
        if !matched.is_empty() {
            for (id, s) in &mut hits {
                if let Some(c) = matched.get(id) {
                    *s += 0.18 * c;
                }
            }
            hits.sort_by(order);
        }
        if let Some(v) = &evidence {
            let mut counts = HashMap::new();
            for (id, _) in &hits {
                *counts.entry(&self.hosts[*id]).or_insert(0usize) += 1;
            }
            for (id, s) in &mut hits {
                if counts[&self.hosts[*id]] > 1 {
                    *s += 0.013 * v[*id] * context_weight(self.calibrated, &self.hosts[*id]);
                }
            }
            hits.sort_by(order);
        }
        if self.rescue {
            for (id, s) in &mut hits {
                *s += 0.004 * affinity(*id);
            }
            hits.sort_by(order);
        }
        if fusion {
            for (id, score) in &mut hits {
                if let Some(rank) = prior.iter().position(|i| i == id) {
                    *score += 0.024 / (2 + rank) as f64;
                }
                *score += action_delta(&goal, &self.docs[*id].0);
            }
            hits.sort_by(order);
        }
        if let Some(top) = &self.top {
            for (i, (id, s)) in hits.iter_mut().enumerate() {
                let url = &self.docs[*id].0;
                let pre = shortlist
                    .iter()
                    .position(|x| *x == url)
                    .unwrap_or(shortlist.len());
                *s += 0.006 * pairwise::cues(&goal, url);
                *s += 0.012 * pairwise::return_hint(&goal, url, &self.docs[*id].2);
                if i < 5 {
                    *s += 0.004 * top.score(&goal, url, i, pre);
                }
            }
            hits.sort_by(order);
        }
        if precise {
            technical::refine(&goal, &self.docs, &mut hits, 1.0);
            hits.sort_by(order);
        }
        if !bonuses.is_empty() {
            adjust(&mut hits, 1.);
            hits.sort_by(order);
        }
        if self.recall {
            technical::rust_contrast(&goal, &self.docs, &mut hits);
            hits.sort_by(order);
        }
        if let Some(channel) = &self.independent {
            channel.rank(&goal, &mut hits);
            hits.sort_by(order);
        }
        if protected.len() >= 3 {
            retain_evidence(&mut hits, 5, &protected);
        }
        hits.truncate(5);
        #[cfg(feature = "neural")]
        let used_xlm = if let Some(model) = &self.models {
            let related = hits.len() >= 2
                && !self.evidence.views.is_empty()
                && self.hosts[hits[0].0] == self.hosts[hits[1].0];
            model.resolve_tie(
                &goal,
                if related {
                    &self.evidence.views
                } else {
                    &self.views
                },
                &mut hits,
                related,
            )?
        } else {
            false
        };
        let results:Vec<_>=hits.iter().enumerate().map(|(rank,&(id,s))|{
 use sha2::{Sha256,Digest};
 let (url,title,lead)=&self.docs[id];
 let snippet=web.iter().chain(python.iter()).find(|x|x.0==id).map(|x|x.2).unwrap_or_else(||sections.get(&id).map_or(lead.as_str(),|(_,s)|*s));
 let digest=format!("{:x}",Sha256::digest(snippet.as_bytes()));
 json!({"url":url,"title":title,"snippet":snippet,"rank":rank+1,"score":s,"source":"native-local","metadata":{"snippet_sha256":digest,"verified":false}})
 }).collect();
        let mut response =
            json!({"queries":[raw],"results":results,"external_attempted":false,"warnings":[]});
        response["evidence"] = json!(if hits.is_empty() {
            "missing"
        } else {
            "candidates_only"
        });
        let supported = hits.first().is_some_and(|&(i, _)| {
            let excerpt = tokens(&self.docs[i].2);
            keys.iter().filter(|k| excerpt.contains(k)).take(2).count() >= 2
        });
        response["evidence_policy"] = json!({"allow_claim":false,"next":if hits.is_empty(){"abstain"}else if supported{"verify_source"}else{"seek_more_evidence"}});
        if std::env::var_os("KWR_AUDIT").is_some() {
            response["shortlist"] = json!(shortlist);
            #[cfg(feature = "neural")]
            {
                response["secondary_e5"] = json!(used_e5);
                response["selective_xlm"] = json!(used_xlm);
            }
            response["candidates"] = json!(candidates);
        }
        Ok(response)
    }
}
#[test]
fn crawl_records() {
    let mut index = Index::default();
    for line in [
        r#"{"outcome":"summary"}"#,
        r#"{"outcome":"duplicate"}"#,
        r#"{"outcome":"error"}"#,
        r#"{"doc":{"meta":{"noindex":true}}}"#,
        r#"{"doc":{"meta":{"status":404}}}"#,
    ] {
        index.add(serde_json::from_str(line).unwrap()).unwrap();
    }
    let d = json!({"outcome":"ok","doc":{"url":"https://example.org/a","content":"所有権を移動","meta":{"status":200,"title":"例"}}});
    index.add(d.clone()).unwrap();
    index.add(d).unwrap();
    assert_eq!(index.docs.len(), 1);
    assert_eq!(
        index.search(&json!("所有権")).unwrap()["results"][0]["title"],
        "例"
    );
    assert!(index.search(&json!(" ")).unwrap().is_null());
}

#[test]
fn evidence_is_not_automatic_verification() -> Result<()> {
    let mut idx = Index::default();
    idx.add(json!({"url":"https://example.org","title":"圧縮","content":"画像を保存"}))?;
    for (query, next) in [
        ("画像を保存", "verify_source"),
        ("圧縮", "seek_more_evidence"),
        ("削除しない", "abstain"),
        ("無関係", "abstain"),
    ] {
        let res = idx.search(&json!(query))?;
        assert_eq!(res["evidence_policy"]["next"], next);
        assert_eq!(res["evidence_policy"]["allow_claim"], false);
    }
    Ok(())
}

#[cfg(any(test, feature = "neural"))]
fn fuse<const N: usize>(
    base: &[(usize, f64)],
    scores: &[f64],
    channels: [&[f64]; N],
) -> Vec<(usize, f64)> {
    let mut out: Vec<_> = base.iter().take(64 - 4 * N).copied().collect();
    let mut seen: HashSet<_> = out.iter().map(|p| p.0).collect();
    for channel in channels {
        let mut ids: Vec<_> = (0..channel.len())
            .filter(|i| channel[*i] > 0. && scores[*i] > 0.)
            .collect();
        let cmp = |i: &usize, j: &usize| {
            channel[*j]
                .total_cmp(&channel[*i])
                .then_with(|| scores[*j].total_cmp(&scores[*i]))
                .then(i.cmp(j))
        };
        if ids.len() > 16 {
            ids.select_nth_unstable_by(16, cmp);
            ids.truncate(16);
        }
        ids.sort_by(cmp);
        for i in ids.into_iter().filter(|i| seen.insert(*i)).take(4) {
            out.push((i, scores[i]));
        }
    }
    for &(i, s) in base {
        if out.len() == 64 {
            break;
        }
        if seen.insert(i) {
            out.push((i, s));
        }
    }
    out.sort_by(|a, b| b.1.total_cmp(&a.1).then(a.0.cmp(&b.0)));
    out
}
#[test]
fn independent_channels_rescue_candidates() {
    let scores: Vec<f64> = (1..=80).rev().map(f64::from).collect();
    let base: Vec<_> = scores.iter().copied().enumerate().take(64).collect();
    let mut a = [0.; 80];
    let mut b = a;
    let mut c = a;
    a[70] = 1.;
    b[71] = 1.;
    c[72] = 1.;
    let result = fuse(&base, &scores, [&a, &b, &c]);
    assert_eq!(result.len(), 64);
    for id in [0, 41, 70, 71, 72] {
        assert!(result.iter().any(|p| p.0 == id));
    }
}

#[cfg(any(test, feature = "neural"))]
fn rerank_budget(hits: &[(usize, f64)], wide: bool) -> usize {
    // Preserve the fifth-place tie group even when the winner is clear.
    if hits.len() <= 5 {
        return hits.len();
    }
    let lead = hits[0].1 - hits[1].1;
    let boundary = hits[4].1;
    let close = hits
        .iter()
        .skip(5)
        .take(if wide { 11 } else { 9 })
        .take_while(|x| boundary - x.1 <= if wide { 0.024 } else { 0.017 })
        .count();
    let floor = if lead > 0.08 {
        5
    } else if lead < 0.015 {
        8
    } else {
        6
    };
    (5 + close)
        .max(if wide { floor + 2 } else { floor })
        .min(hits.len())
}
#[test]
fn bounded_fifth_place_ties() {
    let mut h = vec![(0, 0.4); 64];
    h[0].1 = 1.;
    assert_eq!(rerank_budget(&h, false), 14);
    assert_eq!(rerank_budget(&h, true), 16);
    h[5..].fill((0, 0.1));
    assert_eq!(rerank_budget(&h, false), 5);
    assert_eq!(rerank_budget(&h, true), 7);
    assert_eq!(rerank_budget(&[], true), 0);
}

fn signature(body: &str) -> String {
    let lower = body
        .chars()
        .take(5000)
        .collect::<String>()
        .to_ascii_lowercase();
    ["parameters", "returns", "pub fn ", "->", "引数", "戻り値"]
        .iter()
        .filter_map(|k| {
            lower
                .split_once(k)
                .map(|(_, tail)| tail.chars().take(140).collect::<String>())
        })
        .collect::<Vec<_>>()
        .join(" ")
}
#[test]
fn contract_sections() {
    let s = signature("intro Parameters axis Returns bool");
    assert!(s.contains("axis") && s.contains("bool") && !s.contains("intro"));
    assert!(signature("plain").is_empty());
}

fn sqlite_expansions(q: &str) -> Vec<String> {
    let mut out = Vec::new();
    for (jp, en) in [
        ("書き込み先行", "wal journal"),
        ("準備済み", "prepared statement"),
        ("列の値", "column value"),
        ("結合する値", "bind parameter"),
        ("照合順序", "collation"),
        ("問い合わせ", "query statement"),
        ("データベース", "database"),
        ("巻き戻", "rollback"),
        ("読み取り専用", "readonly"),
        ("排他", "lock"),
    ] {
        if q.contains(jp) {
            out.extend(tokens(en));
        }
    }
    out
}
fn expand_terms(q: &str) -> Vec<String> {
    let mut out = Vec::new();
    for (jp, en) in [
        ("配列", "array"),
        ("次元", "dimension shape"),
        ("軸", "axis"),
        ("乱数", "random"),
        ("分布", "distribution"),
        ("整数", "integer"),
        ("浮動小数", "float"),
        ("欠損", "nan"),
        ("並べ替", "sort"),
        ("行列", "matrix"),
        ("条件", "where"),
        ("結合", "join"),
        ("集計", "aggregate"),
        ("索引", "index"),
        ("権限", "grant privilege"),
        ("複製", "replication"),
        ("復元", "restore"),
        ("接続", "connection"),
        ("統計", "statistics"),
        ("制約", "constraint"),
        ("文字列", "string"),
        ("非同期", "async"),
        ("描画", "render"),
        ("通知", "event"),
        ("割り込み", "interrupt"),
        ("メモリ", "memory"),
    ] {
        if q.contains(jp) {
            out.extend(tokens(en));
        }
    }
    out
}
#[test]
fn bilingual_terms() {
    assert!(expand_terms("問い合わせ").is_empty());
    assert!(sqlite_expansions("問い合わせ").contains(&"query".to_string()));
    assert!(expand_terms("配列の軸").contains(&"axis".to_string()));
    assert!(expand_terms("ほか").is_empty());
}
pub fn audit(path: &Path) -> Result<()> {
    let idx = Index::load(path)?;
    let mut counts = std::collections::BTreeMap::new();
    for (host, (_, _, body)) in idx.hosts.iter().zip(&idx.docs) {
        let n = counts.entry(host).or_insert([0usize; 2]);
        n[0] += 1;
        n[1] += usize::from(body.chars().count() < 140);
    }
    println!(
        "{}",
        json!({"columns":["pages","short_under_140"],"hosts":counts})
    );
    Ok(())
}

#[test]
fn passage_rescue_requires_opt_in() -> Result<()> {
    let mut index = Index::default();
    for id in 0..80 {
        let (title, content) = if id < 64 {
            ("alpha", "other")
        } else {
            ("other", "alpha")
        };
        index.add(
            json!({"url":format!("https://example.org/{id}"),"title":title,"content":content}),
        )?;
    }
    let model = serde_json::from_value(json!({"weights":[0,0,100,0,0]}))?;
    let passages = index
        .docs
        .iter()
        .map(|(_, t, b)| body::Passage::new(t, b))
        .collect();
    index.body = Some((model, passages));
    let query = json!("alpha");
    assert_eq!(index.search(&query)?["results"][0]["title"], "alpha");
    index.passage_rescue = true;
    assert_eq!(index.search(&query)?["results"][0]["title"], "other");
    Ok(())
}
fn clean_intro(body: &str) -> String {
    let text = body
        .chars()
        .take(1200)
        .collect::<String>()
        .replace("Copy page Copy", "")
        .replace("API Reference", "")
        .replace("このページのソースコード", "")
        .replace("¶", " ");
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}
fn target_domain(q: &str) -> Option<&'static str> {
    let groups = [
        (
            "numpy.org",
            &[
                "配列",
                "行列",
                "次元",
                "軸",
                "乱数",
                "分布",
                "要素ごと",
                "標準偏差",
                "数値計算",
            ][..],
        ),
        (
            "ja.react.dev",
            &[
                "コンポーネント",
                "画面部品",
                "再描画",
                "フック",
                "親から子",
                "状態管理",
                "レンダー",
            ][..],
        ),
        (
            "docs.python.org",
            &[
                "モジュール",
                "インタプリタ",
                "標準ライブラリ",
                "辞書型",
                "タプル",
                "組み込み関数",
                "仮想環境",
                "例外処理",
            ][..],
        ),
    ];
    let mut matches = groups
        .into_iter()
        .filter(|(_, words)| words.iter().any(|w| q.contains(w)));
    let (host, _) = matches.next()?;
    matches.next().is_none().then_some(host)
}
#[test]
fn ambiguous_domains_abstain() {
    assert_eq!(target_domain("配列の軸"), Some("numpy.org"));
    assert_eq!(target_domain("モジュールで配列を扱う"), None);
    assert_eq!(target_domain("書き出し"), None);
}

#[test]
fn domain_recovery_is_opt_in() -> Result<()> {
    for host in ["numpy.org", "docs.python.org", "ja.react.dev"] {
        let doc = json!({"url":format!("https://{host}/alpha.html"),"title":"Title","content":"API Reference alpha"});
        let mut baseline = Index::default();
        baseline.add(doc.clone())?;
        let mut experiment = Index {
            domain_recovery: true,
            ..Index::default()
        };
        experiment.add(doc)?;
        assert!(baseline.views[0].ends_with("API Reference alpha"));
        assert!(experiment.views[0].ends_with("Title alpha"));
        assert!(experiment.postings["alpha"][0].1 > baseline.postings["alpha"][0].1);
    }
    Ok(())
}

// Group synonyms so repeating the same operation does not multiply its score.
fn operation_groups(q: &str) -> Vec<&'static str> {
    [
        ("軸を移|軸の位置|軸の順", "moveaxis swapaxes transpose"),
        ("転置|行と列を入れ替", "transpose"),
        ("平坦|一次元に|一次元化", "flatten ravel"),
        ("形状を変|形を変|次元を変", "reshape"),
        ("分割|等分", "split hsplit vsplit"),
        ("連結|結合|積み重", "concatenate stack hstack vstack"),
        ("累積和|累積合計", "cumsum accumulate"),
        ("平均", "mean average"),
        ("標準偏差", "std"),
        ("中央値", "median"),
        ("最大値", "max amax argmax"),
        ("最小値", "min amin argmin"),
        ("重複を除|重複しない", "unique dedup"),
        ("並べ替|ソート", "sort argsort"),
        ("逆行列", "inv"),
        ("固有値", "eig eigvals eigh"),
        ("乱数", "random rng"),
        ("乱択|無作為", "choice sample"),
        ("行列積|行列として掛|行列の積", "matmul"),
        ("要素ごとの積|要素同士を掛", "mul multiply"),
        ("移動バイト|ストライド", "strides"),
        ("要素数", "size"),
        ("次元数", "ndim"),
        ("レコード配列", "record recarray"),
        ("マスク配列", "masked mask"),
        ("虚数部", "imag"),
        ("実数部", "real"),
        ("共役", "conj conjugate"),
        ("余り|剰余", "mod imod remainder"),
        ("切り捨て除算", "floordiv ifloordiv"),
        ("左にビット|左シフト", "lshift"),
        ("右にビット|右シフト", "rshift"),
        ("汎用関数", "ufunc"),
        ("エルミート", "hermite"),
        ("多項式", "polynomial"),
    ]
    .into_iter()
    .filter_map(|(patterns, words)| patterns.split('|').any(|p| q.contains(p)).then_some(words))
    .collect()
}

#[test]
fn operation_aliases_are_grouped() {
    assert_eq!(
        operation_groups("配列を分割して等分する"),
        ["split hsplit vsplit"]
    );
    assert!(operation_groups("指定された軸").is_empty());
    assert_eq!(operation_groups("標準偏差を求める"), ["std"]);
}

fn math_route(q: &str, vote: Option<(&str, f64)>) -> bool {
    if let Some((host, margin)) = vote
        && margin >= 0.18
    {
        return host.trim_start_matches("www.") == "numpy.org";
    }
    [
        "数値配列",
        "行列",
        "多項式",
        "複素数",
        "標準偏差",
        "中央値",
        "マスク配列",
        "乱数",
    ]
    .iter()
    .any(|w| q.contains(w))
}

// Keep leading consensus results and reserve a bounded tail for independent evidence.
fn retain_evidence(hits: &mut Vec<(usize, f64)>, limit: usize, preferred: &[usize]) {
    if hits.len() <= limit {
        return;
    }
    let floor = limit.saturating_sub(preferred.len());
    let mut kept = hits[..floor].to_vec();
    for &id in preferred {
        if kept.len() == limit {
            break;
        }
        if let Some(&x) = hits[floor..].iter().find(|x| x.0 == id)
            && !kept.iter().any(|y| y.0 == id)
        {
            kept.push(x);
        }
    }
    for &x in &hits[floor..] {
        if kept.len() == limit {
            break;
        }
        if !kept.iter().any(|y| y.0 == x.0) {
            kept.push(x);
        }
    }
    kept.sort_by(|a, b| b.1.total_cmp(&a.1).then(a.0.cmp(&b.0)));
    *hits = kept;
}
#[test]
fn ambiguous_math_and_bounded_rescue() {
    assert!(!math_route("ベクトルを並べ替える", None));
    assert!(!math_route("行列の積", Some(("doc.rust-lang.org", 0.4))));
    assert!(math_route("複素数の積", None));
    let mut h = vec![(1, 1.), (2, 0.9), (3, 0.8), (4, 0.7)];
    retain_evidence(&mut h, 3, &[1, 4]);
    assert_eq!(h, [(1, 1.), (2, 0.9), (4, 0.7)]);
}

fn context_weight(enabled: bool, host: &str) -> f64 {
    if !enabled {
        return 1.;
    }
    match host {
        "developer.mozilla.org" => 0.,
        "numpy.org" => 1.,
        _ => 0.5,
    }
}
#[test]
fn web_api_protection_preserves_non_web_slots() {
    let mut hits = vec![
        (1, 7.),
        (2, 6.),
        (3, 5.),
        (4, 4.),
        (5, 3.),
        (6, 2.),
        (7, 1.),
    ];
    retain_evidence(&mut hits, 5, &[3, 6, 7]);
    assert_eq!(
        hits.iter().map(|h| h.0).collect::<Vec<_>>(),
        [1, 2, 3, 6, 7]
    );
    assert_eq!(context_weight(false, "developer.mozilla.org"), 1.);
}

fn api_cues(q: &str) -> Vec<&'static str> {
    [
        ("イベント|発火", "event|onmessage"),
        ("許可|権限", "permission"),
        ("音声|音響", "audio|speech"),
        ("再生", "play"),
        ("動画", "video"),
        ("画像", "image|bitmap"),
        ("選択", "select|selection"),
        ("座標", "point|position"),
        ("通知", "notification|push"),
        ("監視", "observer"),
        ("要素", "element"),
        ("属性", "attribute"),
        ("保存", "storage|store"),
        ("要求", "request"),
        ("応答", "response"),
        ("送信", "send|submit"),
        ("エラー|例外", "error|exception"),
        ("反復|繰り返", "iter"),
        ("借用", "borrow|ref"),
        ("所有権", "owned|into"),
        ("ポインタ", "ptr|pointer"),
        ("文字列", "str|string"),
        ("符号なし", "unsigned|u32|u64"),
        ("ベクトル", "simd|vec"),
        ("非同期", "async|future"),
        ("変換", "convert|from|into"),
        ("比較", "cmp|eq"),
        ("読み込", "read"),
        ("書き込", "write"),
        ("範囲", "range"),
        ("分割", "split"),
        ("並べ替", "sort"),
        ("結合", "join|concat"),
    ]
    .into_iter()
    .filter_map(|(jp, en)| jp.split('|').any(|p| q.contains(p)).then_some(en))
    .collect()
}
#[test]
fn api_alias_group_counts_once() {
    assert_eq!(api_cues("音声の音響"), ["audio|speech"]);
    assert!(api_cues("色を変える").is_empty());
}

pub(super) fn api_token(path: &str, word: &str) -> bool {
    path.split(|c: char| !c.is_ascii_alphanumeric())
        .any(|token| {
            let bytes = token.as_bytes();
            let mut start = 0;
            for i in 1..bytes.len() {
                if bytes[i].is_ascii_uppercase()
                    && (bytes[i - 1].is_ascii_lowercase()
                        || bytes.get(i + 1).is_some_and(u8::is_ascii_lowercase))
                {
                    if token[start..i].eq_ignore_ascii_case(word) {
                        return true;
                    }
                    start = i;
                }
            }
            token[start..].eq_ignore_ascii_case(word)
        })
}
#[test]
fn api_tokens_ignore_struct_prefix() {
    assert!(!api_token("struct.vec.html", "str"));
    assert!(api_token("primitive.str.html", "str"));
    assert!(!api_token("request", "eq"));
    assert!(api_token("HTMLAudioElement", "audio"));
    assert!(api_token("getUserMedia", "media"));
}
fn action_delta(query: &str, url: &str) -> f64 {
    let page = url
        .rsplit('/')
        .next()
        .unwrap_or_default()
        .to_ascii_lowercase();
    let pairs = [
        ("追加", "add", "remove"),
        ("削除", "remove", "add"),
        ("開始", "start", "stop"),
        ("停止", "stop", "start"),
        ("最大", "max", "min"),
        ("最小", "min", "max"),
        ("左", "left", "right"),
        ("右", "right", "left"),
        ("開く", "open", "close"),
        ("閉じ", "close", "open"),
        ("書き込", "write", "read"),
        ("読み込", "read", "write"),
        ("有効", "enable", "disable"),
        ("無効", "disable", "enable"),
    ];
    let mut delta: i32 = 0;
    for (cue, yes, no) in pairs {
        if query.contains(cue) {
            let matches = |s: &str| {
                page.split(|c: char| !c.is_ascii_alphanumeric())
                    .any(|t| t == s)
            };
            delta += i32::from(matches(yes)) - i32::from(matches(no));
        }
    }
    f64::from(delta.clamp(-1, 1)) * 0.018
}
#[test]
fn opposing_actions_cancel() {
    assert!(action_delta("最大値", "/a/max.html") > 0.);
    assert!(action_delta("最小値", "/a/max.html") < 0.);
    assert_eq!(action_delta("最大と最小", "/a/max.html"), 0.);
    assert_eq!(action_delta("右", "/right/copyright.html"), 0.);
}

#[cfg(any(test, feature = "neural"))]
fn consensus(scores: &[f64], channels: &[&[f64]]) -> Vec<(usize, f64)> {
    let mut votes = std::collections::BTreeMap::new();
    for ch in channels {
        let mut ids: Vec<_> = ch
            .iter()
            .enumerate()
            .filter(|(i, v)| **v > 0. && scores[*i] > 0.)
            .map(|(i, _)| i)
            .collect();
        let cmp = |a: &usize, b: &usize| ch[*b].total_cmp(&ch[*a]).then(a.cmp(b));
        if ids.len() > 48 {
            ids.select_nth_unstable_by(48, cmp);
            ids.truncate(48)
        }
        ids.sort_by(cmp);
        for (rank, i) in ids.into_iter().enumerate() {
            let v = votes.entry(i).or_insert((0, 0f64));
            v.0 += 1;
            v.1 += 1. / (12 + rank) as f64;
        }
    }
    let mut out: Vec<_> = votes
        .into_iter()
        .filter(|(_, v)| v.0 >= 2)
        .map(|(i, v)| (i, v.1))
        .collect();
    out.sort_by(|a, b| b.1.total_cmp(&a.1).then(a.0.cmp(&b.0)));
    out
}
#[test]
fn consensus_needs_two_channels() {
    assert_eq!(
        consensus(&[1., 1., 0.], &[&[2., 1., 3.], &[0., 1., 3.]]),
        vec![(1, 1. / 13. + 1. / 12.)]
    );
}
