//! Merge local snapshots by exact official URL, retaining the original on skips.
use super::*;
use std::{fs::File, path::PathBuf};

fn article(html: &str) -> Option<String> {
    static TAG: LazyLock<Regex> = LazyLock::new(|| Regex::new("<[^>]+>").unwrap());
    let (_, part) = html.split_once("<article")?;
    let (_, part) = part.split_once('>')?;
    let (body, _) = part.split_once("</article>")?;
    let plain = TAG.replace_all(body, " ");
    let text = html_escape::decode_html_entities(&plain)
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ");
    (!text.contains("document has been moved")).then_some(text)
}
pub fn run(paths: Vec<PathBuf>) -> Result<()> {
    let [input, folder, output] = paths.as_slice() else {
        return Err("refresh-numpy INPUT SNAPSHOTS NEW".into());
    };
    let mut tmp = tempfile::NamedTempFile::new_in(output.parent().ok_or("output path")?)?;
    let mut changed = 0;
    for line in BufReader::new(File::open(input)?).lines() {
        let mut row: Value = serde_json::from_str(&line?)?;
        let url = row["url"].as_str().ok_or("URL")?;
        let old = row["content"]
            .as_str()
            .or_else(|| row["summary"].as_str())
            .unwrap_or("")
            .chars()
            .count();
        if url.starts_with("https://numpy.org/doc/") && old < 140 {
            use sha2::{Digest, Sha256};
            let path = folder.join(format!("{:x}.html", Sha256::digest(url.as_bytes())));
            if path.try_exists()?
                && let Some(text) = article(&std::fs::read_to_string(path)?)
                && text.chars().count() > old
            {
                row["content"] = json!(text);
                changed += 1;
            }
        }
        writeln!(tmp, "{row}")?;
    }
    tmp.persist_noclobber(output)?;
    eprintln!("updated {changed}");
    Ok(())
}
#[test]
fn extracts_only_article() {
    assert_eq!(
        article("nav<article class='x'>a &amp; <b>b</b></article>foot").as_deref(),
        Some("a & b")
    );
    assert!(article("<article>document has been moved</article>").is_none());
    assert!(article("<article>partial").is_none());
}

fn official(s: &str) -> bool {
    static ALLOWED: LazyLock<Regex> =
        LazyLock::new(|| Regex::new(r"^https://numpy\.org/doc/[a-zA-Z0-9_./-]+\.html$").unwrap());
    ALLOWED.is_match(s) && !s.contains("/../") && !s.contains("/./")
}
pub fn fetch(paths: Vec<PathBuf>) -> Result<()> {
    use sha2::{Digest, Sha256};
    use std::io::Read;
    let [input, folder] = paths.as_slice() else {
        return Err("fetch-numpy INPUT SNAPSHOTS".into());
    };
    let client = reqwest::blocking::Client::builder()
        .redirect(reqwest::redirect::Policy::none())
        .timeout(std::time::Duration::from_secs(20))
        .build()?;
    std::fs::create_dir_all(folder)?;
    let mut saved = 0;
    for line in BufReader::new(File::open(input)?).lines() {
        let row: Value = serde_json::from_str(&line?)?;
        let Some(u) = row["url"].as_str().filter(|s| official(s)) else {
            continue;
        };
        if row["content"]
            .as_str()
            .or_else(|| row["summary"].as_str())
            .unwrap_or("")
            .chars()
            .count()
            >= 140
        {
            continue;
        }
        let dest = folder.join(format!("{:x}.html", Sha256::digest(u.as_bytes())));
        if dest.try_exists()? {
            continue;
        }
        let response = client.get(u).send()?;
        if response.status() != reqwest::StatusCode::OK {
            return Err(format!("unexpected HTTP status {}", response.status()).into());
        }
        let mut source = String::new();
        response.take(3000001).read_to_string(&mut source)?;
        if source.len() > 3000000 || !source.contains("</article>") {
            return Err("invalid snapshot".into());
        }
        let mut file = tempfile::NamedTempFile::new_in(folder)?;
        file.write_all(source.as_bytes())?;
        file.persist_noclobber(dest)?;
        saved += 1;
        std::thread::sleep(std::time::Duration::from_millis(250));
    }
    println!("{}", json!({"saved":saved}));
    Ok(())
}
#[test]
fn restrict_snapshot_source() {
    assert!(official(
        "https://numpy.org/doc/stable/reference/index.html"
    ));
    assert!(!official("https://numpy.org/doc/../test.html"));
    assert!(!official("https://example.org/doc/index.html"));
}

/// Only accept command names. The two upstream origins and paths are fixed.
pub fn command_docs(path: PathBuf) -> Result<()> {
    use std::io::Read;
    let client = reqwest::blocking::Client::builder()
        .timeout(std::time::Duration::from_secs(18))
        .redirect(reqwest::redirect::Policy::none())
        .build()?;
    let mut seen = std::collections::BTreeSet::new();
    for line in BufReader::new(File::open(path)?).lines().take(200) {
        let line = line?;
        let (kind, name) = line.split_once(' ').ok_or("expected family and command")?;
        if name.is_empty()
            || name.len() > 64
            || !name
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b == b'-' || b.is_ascii_digit())
        {
            return Err("invalid command".into());
        }
        let (url, key) = match kind {
            "redis" => (
                format!(
                    "https://raw.githubusercontent.com/redis/docs/main/content/commands/{name}.md"
                ),
                "summary: ",
            ),
            "npm" => (
                format!(
                    "https://raw.githubusercontent.com/npm/cli/latest/docs/lib/content/commands/npm-{name}.md"
                ),
                "description: ",
            ),
            _ => return Err("unknown family".into()),
        };
        if !seen.insert(url.clone()) {
            continue;
        }
        let response = client.get(&url).send()?.error_for_status()?;
        if response.status() != reqwest::StatusCode::OK {
            return Err("unexpected status".into());
        }
        let mut raw = String::new();
        response.take(1000001).read_to_string(&mut raw)?;
        if raw.len() > 1000000 {
            return Err("oversize command page".into());
        }
        let (header, body) = raw.split_once("\n---\n").ok_or("missing front matter")?;
        let summary = header
            .lines()
            .find_map(|l| l.strip_prefix(key))
            .unwrap_or("");
        let content = format!("{} {}", summary, body.trim());
        println!(
            "{}",
            json!({"url":url,"title":format!("{kind} {name}"),"content":content})
        );
        std::thread::sleep(std::time::Duration::from_millis(180));
    }
    Ok(())
}
