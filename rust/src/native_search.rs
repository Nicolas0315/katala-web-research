//! Offline retrieval over local Katala records and RustCrawl output.
use super::*;
use std::{collections::HashMap, fs::File, io::Read, path::Path};

#[derive(Default)]
pub struct Index {
    views: Vec<String>,
    #[cfg(feature = "neural")]
    models: Option<neural::Models>,
    docs: Vec<(String, String, String)>,
    postings: HashMap<String, Vec<(usize, f64)>>,
    seen: HashSet<String>,
}
fn tokens(s: &str) -> Vec<String> {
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
impl Index {
    fn add(&mut self, row: Value) -> Result<()> {
        if matches!(
            row["outcome"].as_str(),
            Some("error" | "duplicate" | "summary")
        ) || row["ok"] == false
        {
            return Ok(());
        }
        let d = row.get("doc").unwrap_or(&row);
        let meta = &d["meta"];
        if meta["noindex"] == true
            || meta["status"]
                .as_u64()
                .is_some_and(|n| !(200..300).contains(&n))
        {
            return Ok(());
        }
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
            .or_else(|| meta["title"].as_str())
            .unwrap_or(url);
        let body = d["content"]
            .as_str()
            .or_else(|| d["summary"].as_str())
            .ok_or("missing content")?;
        if !self.seen.insert(url.to_owned()) {
            return Ok(());
        }
        let id = self.docs.len();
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
        self.views.push(format!(
            "検索文書: {goals} {title} {}",
            body.chars().take(150).collect::<String>()
        ));
        self.docs
            .push((url.into(), title.into(), body.chars().take(360).collect()));
        Ok(())
    }
    pub fn load(path: &Path) -> Result<Self> {
        let mut idx = Self::default();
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
        Ok(idx)
    }
    #[cfg(feature = "neural")]
    pub fn neural(mut self, dir: &Path, cache: &Path) -> Result<Self> {
        self.models = Some(neural::Models::load(dir, cache, &self.views)?);
        Ok(self)
    }
    pub fn search(&self, q: &Value) -> Result<Value> {
        let raw = q.as_str().unwrap_or_default().trim();
        if raw.is_empty() || raw.chars().count() > 500 {
            return Ok(Value::Null);
        }
        if positive(raw).trim().is_empty() {
            return Ok(
                json!({"queries":[raw],"results":[],"external_attempted":false,"warnings":[],"candidates":[],"evidence":"missing"}),
            );
        }
        let mut score = vec![0.; self.docs.len()];
        let mut keys = tokens(&positive(raw));
        keys.sort();
        keys.dedup();
        for key in keys {
            if let Some(list) = self.postings.get(&key) {
                let idf = ((self.docs.len() as f64 + 1.) / (list.len() as f64 + 0.5)).ln();
                for &(i, w) in list {
                    score[i] += w * idf;
                }
            }
        }
        #[cfg(feature = "neural")]
        if let Some(model) = &self.models {
            model.score(raw, &mut score)?;
        }
        let mut hits: Vec<_> = score
            .into_iter()
            .enumerate()
            .filter(|(_, s)| *s > 0.)
            .collect();
        let order = |a: &(usize, f64), b: &(usize, f64)| b.1.total_cmp(&a.1).then(a.0.cmp(&b.0));
        if hits.len() > 64 {
            hits.select_nth_unstable_by(64, order);
            hits.truncate(64)
        }
        hits.sort_by(order);
        let candidates: Vec<_> = hits.iter().map(|(i, _)| &self.docs[*i].0).collect();
        #[cfg(feature = "neural")]
        if let Some(model) = &self.models {
            hits.truncate(6);
            model.refine(raw, &self.views, &mut hits)?;
            hits.sort_by(order);
        }
        hits.truncate(5);
        let results:Vec<_>=hits.iter().enumerate().map(|(rank,&(id,s))|{
 use sha2::{Sha256,Digest};
 let (url,title,snippet)=&self.docs[id];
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
        if std::env::var_os("KWR_AUDIT").is_some() {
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
