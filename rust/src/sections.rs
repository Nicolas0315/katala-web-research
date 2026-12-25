//! Read-only, in-memory retrieval over kernel documentation subsections.
use super::*;
use std::collections::{BTreeSet, HashMap};
#[derive(Default)]
pub struct Sections {
    entries: Vec<(usize, String)>,
    index: HashMap<String, Vec<(usize, f64)>>,
}
impl Sections {
    pub fn load(path: std::path::PathBuf, docs: &[(String, String, String)]) -> Result<Self> {
        let ids = docs
            .iter()
            .enumerate()
            .map(|(i, d)| (d.0.as_str(), i))
            .collect::<HashMap<_, _>>();
        let db = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY)?;
        let mut query=db.prepare("SELECT url,content FROM pages WHERE url LIKE 'https://docs.kernel.org/%' AND content IS NOT NULL ORDER BY url")?;
        let mut rows = query.query([])?;
        let mut result = Self::default();
        while let Some(r) = rows.next()? {
            if let Some(&id) = ids.get(r.get::<_, String>(0)?.as_str()) {
                let text = r.get::<_, String>(1)?;
                if std::env::var_os("KWR_GUIDE").is_some() {
                    result.add(id, &headings(&text));
                } else {
                    result.add(id, &text);
                }
            }
        }
        Ok(result)
    }
    fn add(&mut self, id: usize, text: &str) {
        let mut title = "";
        let mut body = String::new();
        for line in text.lines().chain(["¶"]) {
            if let Some(next) = line.trim().strip_suffix('¶') {
                if !title.is_empty() && !body.trim().is_empty() {
                    let slot = self.entries.len();
                    self.entries.push((
                        id,
                        format!("{} — {}", title, body.trim())
                            .chars()
                            .take(360)
                            .collect(),
                    ));
                    let mut weights = HashMap::new();
                    for (field, w) in [(body.as_str(), 1.), (title, 3.)] {
                        for k in native_search::tokens(field) {
                            if k.is_ascii() && k.len() >= 3 {
                                weights.insert(k, w);
                            }
                        }
                    }
                    for (k, w) in weights {
                        self.index.entry(k).or_default().push((slot, w));
                    }
                }
                title = next.trim();
                body.clear();
            } else if body.len() < 8192 {
                body.push_str(line);
                body.push(' ');
            }
        }
    }
    pub fn matches(&self, q: &str) -> HashMap<usize, (f64, &str)> {
        let mut keys = BTreeSet::new();
        for (jp, en) in [
            ("カーネル", "kernel"),
            ("割り込み", "interrupt interrupts"),
            ("デバイス", "device"),
            ("ドライバ", "driver"),
            ("起動", "boot"),
            ("メモリ", "memory"),
            ("ロック", "locking lock"),
            ("排他", "mutex"),
            ("仮想", "virtual"),
            ("通信", "network"),
            ("ネットワーク", "network"),
            ("電源", "power"),
            ("スケジューラ", "scheduler"),
            ("ファイルシステム", "filesystem"),
            ("障害", "fault"),
            ("ダンプ", "dump"),
            ("ページ", "page"),
            ("制御グループ", "cgroup"),
            ("キャッシュ", "cache"),
            ("負荷", "load"),
            ("トレース", "trace"),
            ("停止", "suspend"),
            ("復帰", "resume"),
            ("転送", "transfer"),
            ("待ち行列", "queue"),
            ("割り当て", "allocation"),
        ] {
            if q.contains(jp) {
                keys.extend(en.split_whitespace());
            }
        }
        let words = native_search::tokens(q);
        keys.extend(
            words
                .iter()
                .map(String::as_str)
                .filter(|w| w.is_ascii() && w.len() >= 3),
        );
        let mut sums = HashMap::<usize, f64>::new();
        for k in keys {
            if let Some(list) = self.index.get(k) {
                let idf = ((self.entries.len() + 1) as f64 / list.len() as f64).ln();
                for &(i, w) in list {
                    *sums.entry(i).or_default() += w * idf;
                }
            }
        }
        let mut best = HashMap::new();
        for (i, score) in sums {
            let (id, s) = &self.entries[i];
            let entry = best.entry(*id).or_insert((score, s.as_str()));
            if score > entry.0 || (score == entry.0 && s.as_str() < entry.1) {
                *entry = (score, s.as_str());
            }
        }
        best
    }
}
#[test]
fn selects_specific_section() {
    let mut s = Sections::default();
    s.add(
        3,
        "Index ¶\nintro\nBoot interrupts ¶\nboot interrupt controller\nResume ¶\nresume device",
    );
    assert_eq!(s.entries.len(), 3);
    assert!(
        s.matches("起動時の割り込み")[&3]
            .1
            .starts_with("Boot interrupts")
    );
    assert!(s.matches("画像を描く").is_empty());
}
#[test]
fn acronym_only_query() {
    let mut s = Sections::default();
    s.add(1, "RCU ¶\nGrace periods\nIRQ ¶\nInterrupts");
    assert!(s.matches("RCU")[&1].1.starts_with("RCU"));
    assert!(s.matches("irq")[&1].1.starts_with("IRQ"));
}

// Convert reStructuredText underlines to the same boundaries as rendered Sphinx.
fn headings(text: &str) -> String {
    let mut lines = text.lines().peekable();
    let mut output = String::new();
    while let Some(line) = lines.next() {
        let heading = !line.trim().is_empty()
            && lines.peek().is_some_and(|next| {
                let s = next.trim();
                s.len() >= 3
                    && b"=-~^+#*".contains(&s.as_bytes()[0])
                    && s.bytes().all(|c| c == s.as_bytes()[0])
            });
        output.push_str(line);
        if heading {
            lines.next();
            output.push_str(" ¶");
        }
        output.push('\n');
    }
    output
}
#[test]
fn kernel_source_sections() {
    let mut s = Sections::default();
    s.add(
        1,
        &headings("Chapter\n=======\nintro\nInterrupts\n----------\ninterrupt handler"),
    );
    assert_eq!(s.entries.len(), 2);
    assert!(s.matches("割り込み")[&1].1.starts_with("Interrupts"));
}
