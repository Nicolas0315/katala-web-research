//! Score recorded native MCP responses independently of retrieval.
use super::*;
use serde::Deserialize;
#[derive(Deserialize)]
struct Label {
    #[serde(default)]
    topic: String,
    id: String,
    gold: Vec<String>,
}
#[derive(Deserialize)]
struct Row {
    selective_xlm: Option<bool>,
    id: String,
    ms: f64,
    urls: Vec<String>,
    candidates: Vec<String>,
    shortlist: Option<Vec<String>>,
}
pub(super) fn canonical(s: &str) -> &str {
    s.split('#').next().unwrap_or_default()
}
fn evaluate(labels: &[Label], rows: &[Row]) -> Result<Value> {
    let n = labels.len();
    if n == 0
        || rows.is_empty()
        || !rows.len().is_multiple_of(n)
        || labels.iter().map(|x| &x.id).collect::<HashSet<_>>().len() != n
    {
        return Err("invalid evaluation set".into());
    }
    let mut ms = Vec::new();
    let mut topics = std::collections::BTreeMap::<String, [usize; 5]>::new();
    let mut ranks = Vec::new();
    let mut counts = [0; 4];
    let audited = rows[0].shortlist.is_some();
    for (i, r) in rows.iter().enumerate() {
        let l = &labels[i % n];
        let first = &rows[i % n];
        let subset = |a: &[String], b: &[String]| a.iter().all(|u| b.contains(u));
        let short = r.shortlist.as_ref().unwrap_or(&r.candidates);
        if l.id != r.id
            || l.gold.is_empty()
            || r.ms < 0.
            || r.urls.len() > 5
            || r.candidates.len() > 64
            || !subset(short, &r.candidates)
            || !subset(&r.urls, short)
            || audited != r.shortlist.is_some()
            || r.urls != first.urls
            || r.candidates != first.candidates
            || r.shortlist != first.shortlist
        {
            return Err("inconsistent trace".into());
        }
        ms.push(r.ms);
        if i < n {
            let rank = |list: &[String]| {
                list.iter()
                    .position(|u| l.gold.iter().any(|g| canonical(g) == canonical(u)))
                    .map(|i| i + 1)
            };
            ranks.push(json!({"id":l.id,"candidate":rank(&r.candidates),"shortlist":r.shortlist.as_deref().and_then(rank),"final":rank(&r.urls)}));
            let topic = topics.entry(l.topic.clone()).or_default();
            topic[0] += 1;
            for (idx, (count, list)) in counts
                .iter_mut()
                .zip([
                    &r.candidates[..],
                    &short[..],
                    &r.urls[..],
                    &r.urls[..r.urls.len().min(1)],
                ])
                .enumerate()
            {
                let hit = usize::from(
                    list.iter()
                        .any(|u| l.gold.iter().any(|g| canonical(u) == canonical(g))),
                );
                *count += hit;
                topic[idx + 1] += hit;
            }
        }
    }
    let mrr = ranks
        .iter()
        .filter_map(|r| r["final"].as_u64())
        .map(|r| 1. / r as f64)
        .sum::<f64>()
        / n as f64;
    let topics=topics.into_iter().map(|(key,[n,c,s,h,f])|(key,json!({"questions":n,"candidate":c,"shortlist":audited.then_some(s),"hit5":h,"hit1":f}))).collect::<serde_json::Map<_,_>>();
    ms.sort_by(f64::total_cmp);
    let len = ms.len();
    Ok(
        json!({"mrr5":mrr,"missing":n-counts[0],"lost_before_rerank":audited.then_some(counts[0]-counts[1]),"ranks":ranks,"topics":topics,"questions":n,"calls":len,"candidate":counts[0],"shortlist":audited.then_some(counts[1]),"hit5":counts[2],"hit1":counts[3],"p50":(ms[(len-1)/2]+ms[len/2])/2.,"p95":ms[(95*len).div_ceil(100)-1]}),
    )
}
pub fn run(csv: bool, labels: &std::path::Path, trace: &std::path::Path) -> Result<()> {
    let ls: Vec<Label> = serde_json::from_reader(std::fs::File::open(labels)?)?;
    let rs: Vec<Row> = serde_json::from_reader(std::fs::File::open(trace)?)?;
    let result = evaluate(&ls, &rs)?;
    if csv {
        let mut out = std::io::stdout().lock();
        writeln!(out, "round,question,ms")?;
        for (i, row) in rs.iter().enumerate() {
            writeln!(out, "{},{},{}", i / ls.len() + 1, i % ls.len() + 1, row.ms)?;
        }
    } else {
        println!("{result}");
    }
    Ok(())
}
#[test]
fn detects_lost_candidate_and_bad_trace() {
    let ls = [Label {
        topic: "test".into(),
        id: "q".into(),
        gold: vec!["a#section".into()],
    }];
    let mut rs = [Row {
        selective_xlm: None,
        id: "q".into(),
        urls: vec![],
        ms: 3.,
        candidates: vec!["a".into()],
        shortlist: Some(vec![]),
    }];
    let v = evaluate(&ls, &rs).unwrap();
    assert_eq!(v["candidate"], 1);
    assert_eq!(v["topics"]["test"]["candidate"], 1);
    assert_eq!(v["shortlist"], 0);
    assert_eq!(v["lost_before_rerank"], 1);
    assert_eq!(v["mrr5"], 0.);
    rs[0].urls.push("b".into());
    assert!(evaluate(&ls, &rs).is_err());
}

#[test]
fn first_matching_rank_handles_multiple_answers() {
    let l = Label {
        id: "one".into(),
        topic: "test".into(),
        gold: vec!["a".into(), "b#part".into()],
    };
    let r = Row {
        selective_xlm: None,
        id: "one".into(),
        ms: 1.,
        urls: vec!["b".into()],
        candidates: vec!["c".into(), "b".into()],
        shortlist: None,
    };
    let v = evaluate(&[l], &[r]).unwrap();
    assert_eq!(
        v["ranks"][0],
        json!({"id":"one","candidate":2,"shortlist":null,"final":1})
    );
}

pub fn compare(paths: Vec<std::path::PathBuf>) -> Result<()> {
    if paths.len() < 3 || paths.len().is_multiple_of(2) {
        return Err("compare-traces LABELS TRACE PROFILE ...".into());
    }
    let labels: Vec<Label> = serde_json::from_reader(std::fs::File::open(&paths[0])?)?;
    let mut reports = Vec::new();
    for pair in paths[1..].chunks_exact(2) {
        let rows: Vec<Row> = serde_json::from_reader(std::fs::File::open(&pair[0])?)?;
        let profile: Value = serde_json::from_reader(std::fs::File::open(&pair[1])?)?;
        if profile["calls"] != rows.len() || profile["sampled_peak_kib"].as_u64().is_none() {
            return Err("profile mismatch".into());
        }
        let mut report = evaluate(&labels, &rows)?;
        if let (Some(short), Some(hit)) = (report["shortlist"].as_u64(), report["hit5"].as_u64()) {
            report["lost_after_rerank"] =
                json!(short.checked_sub(hit).ok_or("inconsistent shortlist")?);
        }
        report["rss_mib"] =
            json!(profile["sampled_peak_kib"].as_u64().ok_or("missing peak")? as f64 / 1024.);
        report["profile"] = profile;
        reports.push(report);
    }
    serde_json::to_writer(std::io::stdout().lock(), &reports)?;
    Ok(())
}

pub fn rank_csv(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [labels, trace] = paths.as_slice() else {
        return Err("rank-csv LABELS TRACE".into());
    };
    let labels: Vec<Label> = serde_json::from_reader(std::fs::File::open(labels)?)?;
    let rows: Vec<Row> = serde_json::from_reader(std::fs::File::open(trace)?)?;
    let report = evaluate(&labels, &rows)?;
    let ranks = report["ranks"].as_array().ok_or("missing ranks")?;
    let mut out = std::io::stdout().lock();
    writeln!(out, "question,candidate,shortlist,final")?;
    for (i, item) in ranks.iter().enumerate() {
        let col = |key: &str| {
            item[key]
                .as_u64()
                .map(|n| n.to_string())
                .unwrap_or_default()
        };
        writeln!(
            out,
            "{},{},{},{}",
            i + 1,
            col("candidate"),
            col("shortlist"),
            col("final")
        )?;
    }
    Ok(())
}

// Pool timing observations only after checking that every round has identical rankings.
pub fn pooled(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [labels, first, second] = paths.as_slice() else {
        return Err("pool-traces LABELS FIRST SECOND".into());
    };
    let labels: Vec<Label> = serde_json::from_reader(std::fs::File::open(labels)?)?;
    serde_json::to_writer(
        std::io::stdout().lock(),
        &pool_report(&labels, first, second)?,
    )?;
    Ok(())
}
fn pool_report(
    labels: &[Label],
    first: &std::path::Path,
    second: &std::path::Path,
) -> Result<Value> {
    let mut rows: Vec<Row> = serde_json::from_reader(std::fs::File::open(first)?)?;
    let more: Vec<Row> = serde_json::from_reader(std::fs::File::open(second)?)?;
    if labels.is_empty() || rows.len() != more.len() || !rows.len().is_multiple_of(labels.len()) {
        return Err("unbalanced timing runs".into());
    }
    rows.extend(more);
    let mut result = evaluate(labels, &rows)?;
    let calls: Option<usize> = rows.iter().map(|r| r.selective_xlm.map(usize::from)).sum();
    result["selective_xlm_calls"] = json!(calls);
    Ok(result)
}

// Materialize only query identifiers and text for a separate trace runner.
pub fn blind(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [input] = paths.as_slice() else {
        return Err("blind-queries LABELS".into());
    };
    let rows: Vec<Value> = serde_json::from_reader(std::fs::File::open(input)?)?;
    let out = blind_rows(&rows)?;
    serde_json::to_writer(std::io::stdout().lock(), &out)?;
    Ok(())
}
fn blind_rows(rows: &[Value]) -> Result<Vec<Value>> {
    let mut ids = HashSet::new();
    let mut queries = HashSet::new();
    let mut topics = std::collections::BTreeMap::new();
    let mut out = Vec::new();
    for r in rows {
        let id = r["id"].as_str().ok_or("missing id")?;
        let q = r["query"].as_str().ok_or("missing query")?.trim();
        let topic = r["topic"].as_str().ok_or("missing topic")?.trim();
        if id.trim().is_empty()
            || topic.is_empty()
            || q.is_empty()
            || !ids.insert(id)
            || !queries.insert(q)
        {
            return Err("duplicate or empty prompt".into());
        }
        *topics.entry(topic).or_insert(0) += 1;
        out.push(json!({"id":id,"query":q}));
    }
    if !matches!(topics.len(), 5 | 10) || topics.values().any(|&n| n * topics.len() != 100) {
        return Err("unbalanced evaluation set".into());
    }
    Ok(out)
}
#[test]
fn blind_omits_gold_and_topic() {
    let mut rows=(0..100).map(|i|json!({"id":i.to_string(),"query":format!("操作{i}"),"topic":(i/20).to_string(),"gold":["url"]})).collect::<Vec<_>>();
    let out = blind_rows(&rows).unwrap();
    assert_eq!(out[0], json!({"id":"0","query":"操作0"}));
    for (i, r) in rows.iter_mut().enumerate() {
        r["topic"] = json!((i / 10).to_string());
    }
    assert!(blind_rows(&rows).is_ok());
    rows[0]["topic"] = json!("1");
    assert!(blind_rows(&rows).is_err());
    rows.pop();
    assert!(blind_rows(&rows).is_err());
}

// Compare paired trials only after verifying repeated predictions for both versions.
pub fn paired(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [labels, a, b, c, d] = paths.as_slice() else {
        return Err("paired-traces LABELS BASE1 BASE2 TEST1 TEST2".into());
    };
    let labels: Vec<Label> = serde_json::from_reader(std::fs::File::open(labels)?)?;
    let mut old = pool_report(&labels, a, b)?;
    let mut new = pool_report(&labels, c, d)?;
    if old["calls"] != new["calls"] {
        return Err("trial counts differ".into());
    }
    let mut delta = serde_json::Map::new();
    for (key, field, limit) in [
        ("candidate", "candidate", 64),
        ("hit5", "final", 5),
        ("hit1", "final", 1),
    ] {
        let mut gained = Vec::new();
        let mut lost = Vec::new();
        for (i, l) in labels.iter().enumerate() {
            let hit = |r: &Value| r["ranks"][i][field].as_u64().is_some_and(|v| v <= limit);
            match (hit(&old), hit(&new)) {
                (true, false) => lost.push(&l.id),
                (false, true) => gained.push(&l.id),
                _ => {}
            }
        }
        delta.insert(key.into(), json!({"gained":gained,"lost":lost}));
    }
    for report in [&mut old, &mut new] {
        report
            .as_object_mut()
            .ok_or("missing report")?
            .remove("ranks");
    }
    serde_json::to_writer_pretty(
        std::io::stdout().lock(),
        &json!({"baseline":old,"trial":new,"changes":delta}),
    )?;
    Ok(())
}

// Discard URL-derived keys and interleaved topic ordering before the blind run.
pub fn seal(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [input] = paths.as_slice() else {
        return Err("seal-labels LABELS".into());
    };
    let mut rows: Vec<Value> = serde_json::from_reader(std::fs::File::open(input)?)?;
    seal_rows(&mut rows)?;
    serde_json::to_writer(std::io::stdout().lock(), &rows)?;
    Ok(())
}
fn seal_rows(rows: &mut [Value]) -> Result<()> {
    blind_rows(rows)?;
    use sha2::{Digest, Sha256};
    rows.sort_by_cached_key(|r| Sha256::digest(r["query"].as_str().unwrap_or_default().as_bytes()));
    for (i, row) in rows.iter_mut().enumerate() {
        if !row["gold"].as_array().is_some_and(|a| {
            !a.is_empty() && a.iter().all(|v| v.as_str().is_some_and(|u| !u.is_empty()))
        }) {
            return Err("missing answer key".into());
        }
        row["id"] = json!(format!("q{:03}", i + 1));
    }
    Ok(())
}
#[test]
fn sealed_ids_are_stable() {
    let mut rows:Vec<_>=(0..100).map(|i|json!({"id":format!("url{i}"),"query":format!("query{i}"),"topic":format!("{}",i/20),"gold":["url"]})).collect();
    let mut other = rows.clone();
    other.reverse();
    seal_rows(&mut rows).unwrap();
    seal_rows(&mut other).unwrap();
    assert_eq!(rows, other);
    assert_eq!(rows[0]["id"], "q001");
    rows[1]["gold"] = json!([]);
    assert!(seal_rows(&mut rows).is_err());
}
pub fn summary(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [labels, first, second] = paths.as_slice() else {
        return Err("summary-md LABELS FIRST SECOND".into());
    };
    let labels: Vec<Label> = serde_json::from_reader(std::fs::File::open(labels)?)?;
    let r = pool_report(&labels, first, second)?;
    let short = r["shortlist"].as_u64().ok_or("missing shortlist")?;
    println!(
        "|質問|候補|再評価対象|上位5|首位|中央値 ms|p95 ms|\n|---:|---:|---:|---:|---:|---:|---:|"
    );
    println!(
        "|{}|{}|{}|{}|{}|{:.2}|{:.2}|",
        labels.len(),
        r["candidate"],
        short,
        r["hit5"],
        r["hit1"],
        r["p50"].as_f64().ok_or("p50")?,
        r["p95"].as_f64().ok_or("p95")?
    );
    Ok(())
}

pub fn domains(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [labels, a, b, c, d] = paths.as_slice() else {
        return Err("domains-md LABELS BASE1 BASE2 TEST1 TEST2".into());
    };
    let labels: Vec<Label> = serde_json::from_reader(std::fs::File::open(labels)?)?;
    let base = pool_report(&labels, a, b)?;
    let trial = pool_report(&labels, c, d)?;
    if base["calls"] != trial["calls"] {
        return Err("unequal trial counts".into());
    }
    println!(
        "|分野|問数|候補|再評価|上位5|首位|上位5の増減|首位の増減|\n|---|---:|---:|---:|---:|---:|---:|---:|"
    );
    for (topic, t) in trial["topics"].as_object().ok_or("topics")? {
        let delta = |key: &str| {
            t[key].as_i64().unwrap_or_default()
                - base["topics"][topic][key].as_i64().unwrap_or_default()
        };
        println!(
            "|{}|{}|{}|{}|{}|{}|{:+}|{:+}|",
            topic.replace(['|', '\n', '\r'], " "),
            t["questions"],
            t["candidate"],
            t["shortlist"],
            t["hit5"],
            t["hit1"],
            delta("hit5"),
            delta("hit1")
        );
    }
    Ok(())
}

pub fn audit_blind(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [labels, prompts] = paths.as_slice() else {
        return Err("audit-blind LABELS PROMPTS".into());
    };
    println!("{}", validate_input(labels, prompts)?);
    Ok(())
}
fn validate_input(labels: &std::path::Path, prompts: &std::path::Path) -> Result<Value> {
    let rows: Vec<Value> = serde_json::from_reader(std::fs::File::open(labels)?)?;
    let input: Vec<Value> = serde_json::from_reader(std::fs::File::open(prompts)?)?;
    let expected = blind_rows(&rows)?;
    if expected != input {
        return Err("changed or unblinded prompts".into());
    }
    let mut seen = HashSet::new();
    for r in &rows {
        let q = r["query"].as_str().ok_or("query")?;
        let g = r["gold"].as_array().ok_or("gold")?;
        let url = g.first().and_then(Value::as_str).ok_or("missing URL")?;
        if !learn::operation_prompt(q)
            || !q.contains("たい")
            || g.len() != 1
            || !url.starts_with("https://")
            || !seen.insert(canonical(url))
        {
            return Err("invalid operation or repeated page".into());
        }
    }
    Ok(json!({"operations":input.len(),"pages":seen.len(),"blind":true}))
}

fn goals(r: &Value) -> Result<Value> {
    let n = r["questions"].as_u64().ok_or("questions")?;
    if n != 100 {
        return Err("expected 100 distinct questions".into());
    }
    let mut checks = json!({});
    for (k, min) in [("candidate", 95), ("hit5", 85), ("hit1", 70)] {
        checks[k] = json!(r[k].as_u64().ok_or("missing accuracy")? >= min);
    }
    checks["latency"] = json!(r["p50"].as_f64().ok_or("missing latency")? <= 50.);
    Ok(checks)
}
pub fn evaluate_pair(paths: Vec<std::path::PathBuf>) -> Result<()> {
    let [labels, blind, a, b, c, d] = paths.as_slice() else {
        return Err("evaluate-pair LABELS BLIND BASE1 BASE2 TEST1 TEST2".into());
    };
    validate_input(labels, blind)?;
    let labels: Vec<Label> = serde_json::from_reader(std::fs::File::open(labels)?)?;
    let base = pool_report(&labels, a, b)?;
    let trial = pool_report(&labels, c, d)?;
    if base["calls"] != trial["calls"] {
        return Err("unequal runs".into());
    }
    let checks = goals(&trial)?;
    serde_json::to_writer(
        std::io::stdout().lock(),
        &json!({"baseline":base,"trial":trial,"goals":checks}),
    )?;
    Ok(())
}
#[test]
fn exact_target_boundaries() {
    let mut v = json!({"questions":100,"candidate":95,"hit5":85,"hit1":70,"p50":50.});
    assert_eq!(goals(&v).unwrap()["latency"], true);
    v["p50"] = json!(50.001);
    v["candidate"] = json!(94);
    let x = goals(&v).unwrap();
    assert_eq!(x["latency"], false);
    assert_eq!(x["candidate"], false);
}
