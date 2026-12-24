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
    use std::{
        io::Read,
        time::{Duration, Instant},
    };
    const LIMIT: u64 = 64 * 1024 * 1024;
    let mut child = Command::new(bin)
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .env_clear()
        .spawn()?;
    let pipe = child.stdout.take().ok_or("missing pipe")?;
    let reader = std::thread::spawn(move || {
        let mut bytes = Vec::new();
        pipe.take(LIMIT + 1).read_to_end(&mut bytes)?;
        std::io::Result::Ok(bytes)
    });
    let start = Instant::now();
    loop {
        if start.elapsed() > Duration::from_secs(120) {
            let _ = child.kill();
            let _ = child.wait();
            return Err("RustCrawl timeout".into());
        }
        match child.try_wait() {
            Ok(Some(status)) if !status.success() => return Err("RustCrawl command failed".into()),
            Ok(Some(_)) if reader.is_finished() => break,
            Err(e) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(e.into());
            }
            _ => std::thread::sleep(Duration::from_millis(10)),
        }
    }
    let bytes = reader.join().map_err(|_| "RustCrawl reader failed")??;
    if bytes.len() as u64 > LIMIT {
        return Err("RustCrawl output too large".into());
    }
    Ok(bytes)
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

/// Append new documents from trusted, already filtered crawl-sync snapshots.
/// Preserve the original bytes and order so embedding cache groups stay valid.
pub fn expand(paths: Vec<std::path::PathBuf>) -> Result<()> {
    use std::io::Read;
    if paths.len() < 3 {
        return Err("expand NEW BASE SNAPSHOT...".into());
    }
    let dest = &paths[0];
    let mut tmp = tempfile::NamedTempFile::new_in(dest.parent().unwrap_or(Path::new(".")))?;
    let mut seen = HashSet::new();
    for (n, path) in paths[1..].iter().enumerate() {
        let mut input = BufReader::new(fs::File::open(path)?);
        loop {
            let mut line = String::new();
            let size = input.by_ref().take(8_388_609).read_line(&mut line)?;
            if size == 0 {
                break;
            }
            if size > 8_388_608 {
                return Err("oversized record".into());
            }
            let v: Value = serde_json::from_str(&line)?;
            let url = v["url"].as_str().ok_or("missing URL")?;
            let u = Url::parse(url)?;
            if u.scheme() != "https"
                || !allowed(&u, url)
                || v["meta"]["noindex"] == true
                || v["meta"]["status"]
                    .as_u64()
                    .is_some_and(|n| !(200..300).contains(&n))
            {
                return Err("expected filtered HTTPS snapshot".into());
            }
            if n > 0 && v["content"].as_str().is_none_or(|s| s.trim().is_empty()) {
                continue;
            }
            let mut key = u;
            key.set_fragment(None);
            let fresh = seen.insert(key);
            if n == 0 || fresh {
                writeln!(tmp, "{}", line.trim_end_matches('\n'))?;
            }
        }
    }
    tmp.persist_noclobber(dest)?;
    Ok(())
}
#[test]
fn expand_once_per_url() -> Result<()> {
    let d = tempfile::tempdir()?;
    let output = d.path().join("out");
    let input = d.path().join("in");
    fs::write(&input, r#"{"url":"https://example.org/","content":"one"}"#)?;
    let paths = vec![output.clone(), input.clone(), input.clone()];
    expand(paths.clone())?;
    assert_eq!(fs::read_to_string(&output)?.lines().count(), 1);
    assert!(expand(paths).is_err());
    Ok(())
}
#[test]
fn keep_path_and_query_slashes() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let input = dir.path().join("base");
    let extra = dir.path().join("extra");
    let out = dir.path().join("out");
    fs::write(&input, "")?;
    let mut rows = String::new();
    for suffix in ["p", "p/", "p/#a", "p?prefix=", "p?prefix=/"] {
        rows.push_str(&format!(
            "{}\n",
            json!({"url":format!("https://example.org/{suffix}"),"content":"test"})
        ));
    }
    fs::write(&extra, rows)?;
    expand(vec![out.clone(), input, extra])?;
    assert_eq!(fs::read_to_string(out)?.lines().count(), 4);
    Ok(())
}
