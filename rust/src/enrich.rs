//! Merge sparse Japanese search hints without replacing existing source fields.
use super::*;
use std::{collections::BTreeMap, fs::File, path::PathBuf};
pub fn run(paths: Vec<PathBuf>) -> Result<()> {
    if paths.len() < 3 {
        return Err("enrich NEW INPUT HINTS...".into());
    }
    let mut hints = BTreeMap::new();
    for file in &paths[2..] {
        for line in BufReader::new(File::open(file)?).lines() {
            let line = line?;
            let mut fields = line.split('\t');
            let i = fields.next().ok_or("missing index")?.parse::<usize>()?;
            let terms = fields.map(str::trim).map(str::to_owned).collect::<Vec<_>>();
            if terms.len() < 2
                || terms.iter().any(String::is_empty)
                || hints.insert(i, terms).is_some()
            {
                return Err("missing or duplicate hint".into());
            }
        }
    }
    let dest = &paths[0];
    let mut temp = tempfile::NamedTempFile::new_in(dest.parent().ok_or("bad destination")?)?;
    for (i, line) in BufReader::new(File::open(&paths[1])?).lines().enumerate() {
        let mut row: Value = serde_json::from_str(&line?)?;
        if let Some(terms) = hints.remove(&i) {
            let doc = if row.get("doc").is_some() {
                &mut row["doc"]
            } else {
                &mut row
            };
            let values = doc
                .as_object_mut()
                .ok_or("invalid doc")?
                .entry("intents")
                .or_insert_with(|| json!([]))
                .as_array_mut()
                .ok_or("invalid intents")?;
            values.extend(terms.into_iter().map(Value::String));
        }
        writeln!(temp, "{row}")?;
    }
    if !hints.is_empty() {
        return Err("unused hint".into());
    }
    temp.persist_noclobber(dest)?;
    Ok(())
}
#[test]
fn sparse_hints_preserve_existing_terms() -> Result<()> {
    let d = tempfile::tempdir()?;
    let p: Vec<_> = ["out", "in", "tsv"].map(|s| d.path().join(s)).into();
    std::fs::write(
        &p[1],
        "{\"url\":\"x\"}\n{\"doc\":{\"intents\":[\"old\"]}}\n",
    )?;
    std::fs::write(&p[2], "1\t見出し\t操作目的\n")?;
    run(p.clone())?;
    let rows = std::fs::read_to_string(&p[0])?;
    let last: Value = serde_json::from_str(rows.lines().last().unwrap())?;
    assert_eq!(last["doc"]["intents"], json!(["old", "見出し", "操作目的"]));
    assert!(run(p).is_err());
    Ok(())
}
