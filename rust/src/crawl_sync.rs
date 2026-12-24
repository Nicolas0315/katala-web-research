//! Explicit, bounded RustCrawl import. A failed crawl never replaces the previous snapshot.
use super::*;
use std::{collections::BTreeMap, fs, path::Path};
use url::Url;
fn allowed(seed: &Url, url: &str) -> bool {
    Url::parse(url).is_ok_and(|u| {
        u.origin() == seed.origin() && u.username().is_empty() && u.password().is_none()
    })
}
fn run(bin: &Path, args: &[&str]) -> Result<Vec<u8>> {
    let out = Command::new(bin)
        .args(args)
        .stdin(Stdio::null())
        .env_clear()
        .output()?;
    if !out.status.success() {
        return Err("RustCrawl command failed".into());
    }
    Ok(out.stdout)
}
fn apply(rows: &mut BTreeMap<String, Value>, seed: &Url, line: &Value) -> Result<bool> {
    match line["outcome"].as_str() {
        Some("duplicate" | "summary") => return Ok(false),
        Some("ok") => (),
        _ => return Err("incomplete RustCrawl result".into()),
    }
    let d = &line["doc"];
    let url = d["url"].as_str().ok_or("missing URL")?;
    if !allowed(seed, url) {
        return Err("unexpected document origin".into());
    }
    if d["meta"]["noindex"] == true {
        return Ok(rows.remove(url).is_some());
    }
    let content = d["content"].as_str().ok_or("missing text")?;
    if d["meta"]["status"]
        .as_u64()
        .is_some_and(|n| !(200..300).contains(&n))
    {
        return Err("HTTP error".into());
    }
    let row = json!({"url":url,"title":d["meta"]["title"],"content":content});
    if rows.get(url) == Some(&row) {
        return Ok(false);
    }
    rows.insert(url.to_string(), row);
    Ok(true)
}
pub fn sync(bin: &Path, seed: &str, path: &Path, limit: usize) -> Result<()> {
    let origin = Url::parse(seed)?;
    if !bin.is_absolute()
        || origin.scheme() != "https"
        || !allowed(&origin, seed)
        || !(1..=32).contains(&limit)
        || path.extension().is_none_or(|x| x != "jsonl")
    {
        return Err("expected absolute RustCrawl path, HTTPS seed, .jsonl and limit 1..32".into());
    }
    let mut rows = BTreeMap::new();
    let mut dirty = false;
    let mut tmp = tempfile::NamedTempFile::new_in(path.parent().unwrap_or(Path::new(".")))?;
    let lock = fs::OpenOptions::new()
        .create(true)
        .truncate(false)
        .write(true)
        .open(path.with_extension("jsonl.lock"))?;
    lock.try_lock()?;
    if path.try_exists()? {
        for line in BufReader::new(fs::File::open(path)?).lines() {
            let r: Value = serde_json::from_str(&line?)?;
            let u = r["url"].as_str().ok_or("not a snapshot")?;
            if !allowed(&origin, u)
                || !r["content"].is_string()
                || r.as_object()
                    .is_none_or(|m| m.len() != 3 || !m.contains_key("title"))
            {
                return Err("not a matching snapshot".into());
            }
            rows.insert(u.to_owned(), r);
        }
    }
    let n = limit.to_string();
    let report: Value = serde_json::from_slice(&run(bin, &["discover", seed, "--limit", &n])?)?;
    let mut seeds = vec![seed];
    for item in report["urls"]
        .as_array()
        .ok_or("unknown discovery response")?
    {
        if let Some(u) = item["url"]
            .as_str()
            .filter(|u| allowed(&origin, u) && !seeds.contains(u))
        {
            seeds.push(u)
        }
    }
    let mut seen = HashSet::new();
    for u in seeds {
        if seen.len() >= limit {
            break;
        }
        if seen.contains(u) {
            continue;
        }
        let cap = (limit - seen.len()).to_string();
        let data = run(
            bin,
            &[
                "crawl",
                u,
                "--depth",
                "1",
                "--pages",
                &cap,
                "--concurrency",
                "2",
            ],
        )?;
        for line in std::str::from_utf8(&data)?.lines() {
            let mut v: Value = serde_json::from_str(line)?;
            // A navigation-only extraction should not replace a usable page.
            if v["outcome"] == "ok"
                && v["doc"]["meta"]["noindex"] != true
                && v["doc"]["content"]
                    .as_str()
                    .is_some_and(|t| t.trim().chars().count() < 48)
                && let Some(link) = v["doc"]["url"].as_str().filter(|u| allowed(&origin, u))
            {
                let full: Value = serde_json::from_slice(&run(
                    bin,
                    &["fetch", link, "--full-page", "--mode", "markdown"],
                )?)?;
                if full["url"] != link {
                    return Err("fallback target changed".into());
                }
                v["doc"] = full;
            }
            dirty |= apply(&mut rows, &origin, &v)?;
            if let Some(url) = v["doc"]["url"].as_str() {
                seen.insert(url.to_owned());
            }
        }
    }
    if seen.is_empty() {
        return Err("no pages fetched".into());
    }
    if dirty {
        for row in rows.values() {
            serde_json::to_writer(&mut tmp, row)?;
            writeln!(tmp)?;
        }
        tmp.as_file().sync_all()?;
        tmp.persist(path)?;
    }
    println!(
        "{}",
        json!({"fetched":seen.len(),"stored":rows.len(),"changed":dirty,"sitemap":report["used_sitemap"]})
    );
    Ok(())
}
#[test]
fn change_and_exclusion() {
    let mut rows = BTreeMap::new();
    let u = Url::parse("https://example.org/").unwrap();
    let mut v = json!({"outcome":"ok","doc":{"url":u.as_str(),"content":"a"}});
    assert!(apply(&mut rows, &u, &v).unwrap());
    assert!(!apply(&mut rows, &u, &v).unwrap());
    v["doc"]["content"] = json!("b");
    assert!(apply(&mut rows, &u, &v).unwrap());
    v["doc"]["meta"] = json!({"noindex":true});
    assert!(apply(&mut rows, &u, &v).unwrap());
    assert!(rows.is_empty());
    assert!(!allowed(&u, "https://other.example/"));
}
