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
