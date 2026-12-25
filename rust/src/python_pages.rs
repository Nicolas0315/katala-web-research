//! Read-only Python reference retrieval. Keep only postings and bounded snippets.
use super::*;
use std::{collections::HashMap, path::PathBuf};
#[derive(Default)]
pub struct Pages {
    entries: Vec<(usize, String)>,
    postings: HashMap<String, Vec<(usize, bool)>>,
}
impl Pages {
    pub fn load(path: PathBuf, docs: &[(String, String, String)]) -> Result<Self> {
        let ids = docs
            .iter()
            .enumerate()
            .map(|(i, d)| (d.0.as_str(), i))
            .collect::<HashMap<_, _>>();
        let db = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let mut stmt=db.prepare("SELECT url,content FROM pages WHERE (url LIKE 'https://docs.python.org/%' OR (?1 AND url LIKE 'https://docs.djangoproject.com/%')) AND content IS NOT NULL ORDER BY url")?;
        let mut rows = stmt.query([std::env::var("KWR_DJANGO").as_deref() == Ok("1")])?;
        let mut pages = Self::default();
        while let Some(r) = rows.next()? {
            if let Some(&id) = ids.get(r.get::<_, String>(0)?.as_str()) {
                pages.add(id, &r.get::<_, String>(1)?);
            }
        }
        Ok(pages)
    }
    fn add(&mut self, id: usize, text: &str) {
        let mut heading = "";
        let mut body = String::new();
        for line in text.lines().chain(["¶"]) {
            let next = line.trim().strip_suffix('¶');
            if next.is_some() || body.len() > 4096 {
                if !heading.is_empty() || !body.trim().is_empty() {
                    let slot = self.entries.len();
                    self.entries.push((
                        id,
                        format!("{} {}", heading, body.trim())
                            .chars()
                            .take(360)
                            .collect(),
                    ));
                    let mut words = HashMap::new();
                    for (s, title) in [(body.as_str(), false), (heading, true)] {
                        for w in native_search::tokens(s) {
                            if !w.is_ascii() || w.len() >= 3 {
                                words.insert(w, title);
                            }
                        }
                    }
                    for (w, title) in words {
                        self.postings.entry(w).or_default().push((slot, title));
                    }
                }
                body.clear();
            }
            if let Some(h) = next {
                heading = h.trim();
            } else {
                body.push_str(line);
                body.push(' ');
            }
        }
    }
    pub fn search(&self, keys: &[String]) -> Vec<(usize, f64, &str)> {
        let mut scores = HashMap::<usize, (f64, usize)>::new();
        for k in keys {
            let Some(list) = self.postings.get(k) else {
                continue;
            };
            let idf = ((self.entries.len() + 1) as f64 / list.len() as f64).ln();
            if idf < 2.0 {
                continue;
            }
            for &(slot, title) in list {
                let v = scores.entry(slot).or_default();
                v.0 += idf * if title { 1.75 } else { 1. };
                v.1 += 1;
            }
        }
        let mut best = HashMap::<usize, (f64, usize)>::new();
        for (slot, (score, n)) in scores {
            if n < 3 || score < 15. {
                continue;
            }
            let v = best.entry(self.entries[slot].0).or_insert((score, slot));
            if score > v.0 || (score == v.0 && slot < v.1) {
                *v = (score, slot);
            }
        }
        let mut out = best
            .into_iter()
            .map(|(id, (s, i))| (id, s, self.entries[i].1.as_str()))
            .collect::<Vec<_>>();
        out.sort_by(|a, b| b.1.total_cmp(&a.1).then(a.0.cmp(&b.0)));
        out.truncate(4);
        out
    }
}
#[test]
fn function_body_and_tail_are_indexed() {
    let mut p = Pages::default();
    for i in 0..40 {
        p.add(i, "例 ¶\n一般的な説明");
    }
    p.add(
        41,
        &format!(
            "os.getenv (key) ¶\n{}\n環境変数の取得\nos.write () ¶\n書き込み",
            "a ".repeat(2500)
        ),
    );
    let mut k = native_search::tokens("環境変数の取得");
    k.sort();
    k.dedup();
    let rows = p.search(&k);
    assert_eq!(rows.len(), 1);
    assert!(rows[0].2.starts_with("os.getenv"));
    assert!(p.search(&[]).is_empty());
}

impl Pages {
    pub fn load_web(path: PathBuf, docs: &[(String, String, String)]) -> Result<Self> {
        let ids = docs
            .iter()
            .enumerate()
            .map(|(i, d)| (d.0.as_str(), i))
            .collect::<HashMap<_, _>>();
        let db = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let mut stmt=db.prepare("SELECT url,content FROM pages WHERE (url LIKE 'https://ja.react.dev/%' OR url LIKE 'https://www.typescriptlang.org/%') AND content IS NOT NULL ORDER BY url")?;
        let mut rows = stmt.query([])?;
        let mut pages = Self::default();
        while let Some(row) = rows.next()? {
            let url: String = row.get(0)?;
            if let Some(&id) = ids.get(url.as_str()) {
                let text: String = row.get(1)?;
                let mut chars = text.chars().peekable();
                while chars.peek().is_some() {
                    let part: String = chars.by_ref().take(720).collect();
                    pages.add(id, &format!("{}¶\n{}", docs[id].1, part));
                }
            }
        }
        Ok(pages)
    }
    pub fn web_matches(&self, q: &str) -> Vec<(usize, f64, &str)> {
        if self.entries.is_empty() {
            return Vec::new();
        }
        let mut keys = super::native_search::tokens(q);
        for (jp, en) in [
            ("型", "type types"),
            ("型検査", "checker checking check"),
            ("タグ構文", "jsx tsx elements"),
            ("保護", "protected private access"),
            ("制限", "access protected private"),
            ("派生", "derived extends protected"),
            ("オーバーロード", "overloads signatures"),
            ("タプル", "tuple tuples variadic"),
            ("型宣言", "declaration files structure"),
            ("型注釈", "annotations annotation"),
            ("共用体", "union unions"),
            ("型変換", "assertions casting"),
            ("資源", "disposal disposable resources"),
            ("解放", "dispose disposal using"),
            ("型引数", "generic parameter arguments"),
            ("型推論", "inference inferred"),
            ("型ガード", "guard narrowing"),
            ("列挙", "enum"),
            ("設定", "config configuration"),
            ("クラス", "class classes"),
            ("継承", "extends inheritance"),
            ("関数", "function functions"),
            ("結合", "union intersection"),
            ("抽象", "abstract"),
            ("読み取り専用", "readonly"),
            ("変換", "transform compile"),
            ("非同期", "async await promise"),
            ("モジュール", "module modules import export"),
            ("宣言", "declaration declarations"),
            ("オプション", "options"),
            ("互換", "compatibility"),
            ("コンポーネント", "component components"),
            ("再描画", "レンダー render rendering"),
            ("状態", "state ステート"),
            ("画面部品", "component コンポーネント"),
            ("静的検査", "lint eslint"),
            ("最適化", "compiler コンパイラ optimize"),
            ("移行", "migration upgrade"),
            ("更新", "update upgrade"),
        ] {
            if q.contains(jp) {
                keys.extend(super::native_search::tokens(en))
            }
        }
        keys.sort();
        keys.dedup();
        self.search(&keys)
    }
}
