//! Supervised character n-gram classifier for operation descriptions.
//! A domain vote can promote an existing match, never exclude one.
use super::*;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Deserialize)]
struct Example {
    query: String,
    url: String,
}

#[derive(Default, Serialize, Deserialize)]
pub struct Model {
    domains: Vec<String>,
    counts: BTreeMap<String, BTreeMap<usize, usize>>,
}
impl Model {
    fn train(rows: Vec<Example>) -> Result<Self> {
        let mut m = Self::default();
        for x in rows {
            let u = url::Url::parse(&x.url)?;
            let host = u.host_str().ok_or("missing host")?;
            let id = m.domains.iter().position(|x| x == host).unwrap_or_else(|| {
                m.domains.push(host.into());
                m.domains.len() - 1
            });
            for t in native_search::tokens(&positive(&x.query))
                .into_iter()
                .collect::<HashSet<_>>()
            {
                *m.counts.entry(t).or_default().entry(id).or_default() += 1;
            }
        }
        if m.domains.is_empty() {
            return Err("empty training set".into());
        }
        Ok(m)
    }
    pub fn predict(&self, keys: &[String]) -> Option<(&str, f64)> {
        let mut votes = vec![0.; self.domains.len()];
        let mut total = 0.;
        for key in keys {
            if let Some(row) = self.counts.get(key) {
                let n: f64 = row.values().map(|v| *v as f64).sum();
                let weight = if key.chars().count() >= 3 { 2. } else { 1. } / (1. + n / 40.);
                for (&id, &c) in row {
                    *votes.get_mut(id)? += weight * c as f64 / n;
                }
                total += weight;
            }
        }
        if total < 2. {
            return None;
        }
        let (i, &top) = votes.iter().enumerate().max_by(|a, b| a.1.total_cmp(b.1))?;
        votes[i] = 0.;
        let margin = (top - votes.into_iter().fold(0., f64::max)) / total;
        (margin > 0.08).then_some((&self.domains[i], margin.min(0.6)))
    }
}
pub fn fit(path: &std::path::Path) -> Result<()> {
    let model = Model::train(serde_json::from_reader(std::fs::File::open(path)?)?)?;
    serde_json::to_writer(std::io::stdout().lock(), &model)?;
    Ok(())
}
#[test]
fn intent_abstains_on_unseen_terms() {
    let m = Model::train(vec![Example {
        query: "画像を圧縮".into(),
        url: "https://example.org/a".into(),
    }])
    .unwrap();
    assert_eq!(
        m.predict(&native_search::tokens("画像を圧縮")).unwrap().0,
        "example.org"
    );
    assert!(m.predict(&native_search::tokens("再起動")).is_none());
}

// Match operation, object and constraint separately. Unknown slots are neutral.
#[derive(Clone, Copy, Default)]
pub struct Goal([u32; 3]);
impl Goal {
    pub fn parse(text: &str) -> Self {
        static PATTERNS: LazyLock<Vec<regex::RegexSet>> = LazyLock::new(|| {
            [
                &[
                    "作成|生成|新規|create|generate",
                    "読[みむ]|取得|取り出|参照|read|get|fetch",
                    "変更|更新|置き換|設定|update|set|modify",
                    "削除|消去|取り除|delete|remove|drop",
                    "検証|確認|判定|check|valid|test",
                    "終了|閉じ|解放|close|free|finish",
                    "変換|convert|cast",
                    "比較|並べ|sort|compare",
                    "追加|挿入|append|insert",
                    "集計|総和|合計|sum|aggregate",
                    "連結|結合|join|concatenate|stack",
                    "分割|切り分|split",
                    "復元|リストア|restore|recover",
                    "複製|レプリケーション|replicat",
                    "監視|通知|検知|watch|listen|event",
                ][..],
                &[
                    "型|type",
                    "配列|行列|array|matrix",
                    "乱数|分布|random|distribution",
                    "接続|connection|connect",
                    "データベース|database",
                    "ファイル|file",
                    "文字列|string",
                    "関数|function",
                    "例外|エラー|error|exception",
                    "画面|表示|display|screen",
                    "イベント|event",
                    "権限|許可|permission",
                    "引数|パラメータ|argument|parameter",
                    "時刻|日付|日時|date|time",
                    "列名|カラム|column",
                    "メモリ|memory",
                    "クラス|class",
                    "属性|プロパティ|property|attribute",
                    "利用者|ユーザ|user",
                    "軸|axis|axes",
                    "形状|次元|shape|dimension",
                    "要素|element",
                    "索引|インデックス|index",
                    "トランザクション|transaction",
                    "バックアップ|backup|dump",
                    "統計|statistics",
                    "要求|リクエスト|request",
                ][..],
                &[
                    "非同期|async",
                    "同時|並行|並列|concurrent|parallel",
                    "自動|automatic",
                    "一時|temporary",
                    "既定|初期値|デフォルト|default",
                    "読み取り専用|read.only",
                    "複数|一括|multiple|batch",
                    "安全|safe",
                    "欠損|欠測|missing|\\bnan\\b",
                    "順序|順番|order",
                    "再帰|recursive",
                    "圧縮|compress",
                    "重複|duplicate|unique",
                ][..],
            ]
            .iter()
            .map(|p| regex::RegexSet::new(*p).unwrap())
            .collect()
        });
        let text = text.to_lowercase();
        Self(std::array::from_fn(|i| {
            PATTERNS[i]
                .matches(&text)
                .into_iter()
                .fold(0, |bits, k| bits | (1 << k))
        }))
    }
    pub fn affinity(self, doc: Self) -> f64 {
        let common = std::array::from_fn::<_, 3, _>(|i| self.0[i] & doc.0[i] != 0);
        let joint = match common {
            [true, true, true] => 0.021,
            [true, true, false] | [false, true, true] => 0.010,
            _ => 0.,
        };
        joint
            + [0.012, 0.032, 0.019]
                .into_iter()
                .enumerate()
                .map(|(i, w)| {
                    let a = self.0[i];
                    let b = doc.0[i];
                    let overlap = (a & b).count_ones() as f64;
                    w * overlap / ((a.count_ones() * b.count_ones()).max(1) as f64).sqrt()
                })
                .sum::<f64>()
    }
}
#[test]
fn operation_and_constraint_break_object_ties() {
    let q = Goal::parse("接続を非同期で閉じる");
    assert!(
        q.affinity(Goal::parse("async close connection"))
            > q.affinity(Goal::parse("create connection"))
    );
    assert_eq!(Goal::parse("未知").affinity(q), 0.);
}

#[test]
fn condition_and_operation_break_similar_page_ties() {
    for (q, good, other) in [
        (
            "欠損値を除いて軸ごとに合計",
            "sum along axis ignoring missing values",
            "sum along axis",
        ),
        (
            "圧縮したバックアップを復元",
            "restore compressed backup",
            "create compressed backup",
        ),
    ] {
        let goal = Goal::parse(q);
        assert!(goal.affinity(Goal::parse(good)) > goal.affinity(Goal::parse(other)));
    }
}

pub fn fit_index(path: &std::path::Path) -> Result<()> {
    let mut rows = Vec::new();
    for line in BufReader::new(std::fs::File::open(path)?).lines() {
        let doc: Value = serde_json::from_str(&line?)?;
        let Some(doc) = native_search::snapshot_doc(&doc) else {
            continue;
        };
        let Some(url) = doc["url"].as_str() else {
            continue;
        };
        let Some(terms) = doc["intents"].as_array() else {
            continue;
        };
        if let Some(q) = terms
            .iter()
            .rev()
            .filter_map(Value::as_str)
            .find(|s| s.chars().any(|c| ('ぁ'..='ん').contains(&c)))
        {
            rows.push(Example {
                query: q.to_owned(),
                url: url.to_owned(),
            });
        }
    }
    let mut model = Model::train(rows)?;
    let mut totals = vec![0.; model.domains.len()];
    for row in model.counts.values() {
        for (&i, &n) in row {
            totals[i] += n as f64;
        }
    }
    let high = totals.iter().copied().fold(1., f64::max);
    for row in model.counts.values_mut() {
        for (i, n) in row {
            *n = (*n as f64 * (high / totals[*i]).sqrt().min(5.)).round() as usize;
        }
    }
    serde_json::to_writer(std::io::stdout().lock(), &model)?;
    Ok(())
}
