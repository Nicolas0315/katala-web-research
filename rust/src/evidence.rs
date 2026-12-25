//! Compact operation signatures from API documentation.
const OBJECT: &[&str] = &[
    "配列|array|ndarray",
    "文字列|string|str",
    "ファイル|file",
    "画像|image",
    "要素|element",
    "時刻|日時|date|time",
    "接続|connection|connect",
    "コンテナ|container",
    "リクエスト|request",
    "属性|attribute",
    "イベント|event",
    "型|type",
    "変数|variable",
    "関数|function",
    "行列|matrix",
    "キー|key",
    "オブジェクト|object",
    "データベース|database",
    "表|テーブル|table",
    "スレッド|thread",
    "色|color",
];
const ACTION: &[&str] = &[
    "削除|取り除|delete|remove",
    "作成|生成|create|new",
    "変換|convert|cast",
    "取得|取り出|get|retrieve",
    "追加|append|insert|add",
    "更新|変更|update|modify",
    "比較|compare|equal",
    "並べ替|整列|sort",
    "保存|書き込|save|write",
    "読み込|read|load",
    "分割|split",
    "結合|join|merge",
    "送信|send",
    "検証|validate|check",
    "表示|display|show",
    "検索|find|search",
    "開始|start",
    "停止|stop",
    "指定|設定|set",
];
const CONDITION: &[&str] = &[
    "非同期|async|asynchronous",
    "上書き|その場で|inplace|overwrite",
    "再帰|recursive",
    "真偽|真か偽|bool|boolean",
    "空の|empty",
    "一意|重複|unique",
    "既定|デフォルト|default",
    "読み取り専用|readonly",
    "大文字|uppercase",
    "小文字|lowercase",
    "例外|exception",
    "省略|optional",
];
fn bits(s: &str, dict: &[&str]) -> u32 {
    let mut b = 0;
    for (i, line) in dict.iter().enumerate() {
        if line.split('|').any(|term| {
            if term.is_ascii() {
                s.split(|c: char| !c.is_ascii_alphanumeric())
                    .any(|x| x.eq_ignore_ascii_case(term))
            } else {
                s.contains(term)
            }
        }) {
            b |= 1 << i
        }
    }
    b
}
#[derive(Default, Clone, Copy)]
pub struct Intent {
    object: u32,
    action: u32,
    condition: u32,
}
impl Intent {
    pub fn parse(s: &str) -> Self {
        Self {
            object: bits(s, OBJECT),
            action: bits(s, ACTION),
            condition: bits(s, CONDITION),
        }
    }
    fn score(self, d: Self) -> f64 {
        let object = self.object & d.object != 0;
        let action = self.action & d.action != 0;
        if !object && !action {
            return 0.;
        }
        let constraint = self.condition & d.condition != 0;
        if object && action {
            if constraint { 0.028 } else { 0.012 }
        } else if constraint {
            0.009
        } else {
            0.001
        }
    }
}
#[derive(Default)]
pub struct Evidence {
    rows: Vec<Intent>,
    pub views: Vec<String>,
}
impl Evidence {
    pub fn add(&mut self, title: &str, body: &str) {
        let mut text = title.chars().take(100).collect::<String>();
        let mut marked = 0;
        for line in body.lines().take(200) {
            let clean = line.trim().chars().take(150).collect::<String>();
            if clean.is_empty() {
                continue;
            }
            let heading = clean.to_ascii_lowercase();
            if [
                "argument",
                "parameter",
                "return",
                "example",
                "引数",
                "返り値",
                "戻り値",
                "使用例",
                "例:",
                "パラメータ",
            ]
            .iter()
            .any(|k| heading.starts_with(k))
            {
                marked = 2;
            }
            if marked > 0 && text.chars().count() < 650 {
                text.push(' ');
                text.push_str(&clean);
                marked -= 1;
            }
        }
        text.push(' ');
        text.extend(body.chars().take(160));
        self.rows.push(Intent::parse(&text));
        self.views.push(text);
    }
    pub fn apply(&self, q: &str, hits: &mut [(usize, f64)]) {
        if self.rows.is_empty() {
            return;
        }
        let intent = Intent::parse(q);
        for (id, s) in hits {
            *s += intent.score(self.rows[*id]);
        }
    }
}
#[test]
fn parameter_and_return_evidence() {
    let mut e = Evidence::default();
    e.add(
        "function",
        "Parameters\nfile\nReturns\nboolean\nExamples\nread(file)",
    );
    e.add("profile", "delete");
    let mut h = [(0, 0.), (1, 0.)];
    e.apply("ファイルを読み込んで真偽を返したい", &mut h);
    assert!(h[0].1 > h[1].1);
    assert_eq!(h[1].1, 0.);
}
