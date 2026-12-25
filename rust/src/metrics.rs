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
    let mut rows: Vec<Row> = serde_json::from_reader(std::fs::File::open(first)?)?;
    let more: Vec<Row> = serde_json::from_reader(std::fs::File::open(second)?)?;
    if labels.is_empty() || rows.len() != more.len() || !rows.len().is_multiple_of(labels.len()) {
        return Err("unbalanced timing runs".into());
    }
    rows.extend(more);
    serde_json::to_writer(std::io::stdout().lock(), &evaluate(&labels, &rows)?)?;
    Ok(())
}
