"""Offline purpose-question retrieval and supervised description reranking."""

import json
import os
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from .japanese import PRODUCTS, profile

# Object, operation, constraint. The same vocabulary is used for both languages.
OBJECTS = """array 配列
string 文字列
element 要素
attribute 属性
node ノード
file ファイル
directory ディレクトリ フォルダ
path パス
line 行
text テキスト
key キー
value 値
number 数値
integer 整数
date 日付
time 時刻 時間
length 長さ
index 添字 インデックス
row 行
column 列
axis 軸
matrix 行列
image 画像 イメージ
container コンテナ
network ネットワーク
volume ボリューム
service サービス
branch ブランチ
commit コミット
tag タグ
repository リポジトリ
object オブジェクト
function 関数
process プロセス
thread スレッド
event イベント
window ウィンドウ
document 文書 ドキュメント
request リクエスト
response 応答 レスポンス
header ヘッダー
cache キャッシュ
error エラー
exception 例外
memory メモリ
color 色
size サイズ 大きさ
position 位置
type 型 種類
version バージョン
list リスト
map マップ
set 集合
package パッケージ
dependency 依存関係
configuration 設定
message メッセージ
buffer バッファ
user ユーザー
server サーバー
character 文字
name 名前
page ページ"""
ACTIONS = """get 取得 取り出 調べ
return 返す 返し
find 検索 探す 探し 見つけ
create 作成 作る 生成
remove 削除 消す 取り除 delete
show 表示 確認 見る 見たい display
list 一覧 列挙
change 変更 変え modify
convert 変換 直す
write 書き込 書き出
read 読み込 読む
check 判定 調べ 検査 確認
compare 比較 比べ
add 追加 加え
insert 挿入 差し込
replace 置換 置き換
copy コピー 複製
update 更新
start 開始 起動
stop 停止 止め
send 送信 送る
save 保存
load 読み込
split 分割 区切
join 連結 結合
sort 並べ替 ソート
count 数え 個数
calculate 計算 求め
test テスト 検証
wait 待つ 待機
run 実行 動か
print 出力
open 開く
close 閉じ
match 一致
reset 初期化 リセット
move 移動
resize サイズ変更"""
CONDITIONS = """first 最初 先頭
last 最後 末尾
all すべて 全て 全部
only のみ だけ
empty 空の
current 現在 今の
default 既定 デフォルト
local ローカル
remote リモート
recursive 再帰
unique 重複 一意
maximum 最大
minimum 最小
asynchronous 非同期
synchronous 同期
random ランダム 乱数
zero ゼロ
negative 負の
positive 正の
without せず しない ずに
before 前に
after 後に
multiple 複数
single 単一
new 新し
existing 既存
temporary 一時
specific 指定 特定
parent 親
child 子"""
LEX = [
    dict((row.split()[0], row.split()[1:]) for row in block.splitlines()) for block in (OBJECTS, ACTIONS, CONDITIONS)
]


def facets(text: str) -> list[list[str]]:
    text = unicodedata.normalize("NFKC", text).lower()
    tokens = set(re.findall(r"[a-z]+", text))
    return [
        [
            en
            for en, aliases in group.items()
            if en in tokens or en + "s" in tokens or any(alias in text for alias in aliases)
        ]
        for group in LEX
    ]


def question(body: str) -> str:
    text = re.sub(r"\{\{[^}]*\}\}|[~#*|\x60]", " ", body)
    text = re.sub(r"\s+", " ", text).strip()
    if re.search("[ぁ-ん]", text[:180]):
        text = re.split(r"(?:メソッド|プロパティ|関数)(?:は|で、|により)", text, maxsplit=1)[-1]
        sentence = text.split("。")[0].strip(" 、")
        if not 6 <= len(sentence) <= 110 or "言語: " in sentence:
            return ""
        return "「" + sentence + "」とある機能を使うには？"
    obj, act, cond = facets(text[:160])
    if not obj or not act:
        return ""
    target = "・".join(LEX[0][o][0] for o in obj[:3])
    constraint = "・".join(LEX[2][c][0] for c in cond[:2])
    verbs = "取得する 返す 探す 作成する 削除する 表示する 一覧にする 変更する 変換する 書き込む 読み込む 確認する 比較する 追加する 挿入する 置き換える コピーする 更新する 開始する 停止する 送信する 保存する 読み込む 分割する 連結する 並べ替える 数える 計算する テストする 待つ 実行する 出力する 開く 閉じる 照合する 初期化する 移動する サイズ変更する".split()
    action = min(act, key=lambda a: text.lower().find(a) if a in text.lower() else len(text))
    return (
        target
        + "を"
        + verbs[list(LEX[1]).index(action)]
        + "には？"
        + ("（条件：" + constraint + "）" if constraint else "")
    )


def description(title: str, body: str) -> str:
    for marker in ("\nNAME\n", "\nAPI documentation\n", "\n英語版\n", "Always switch to English"):
        if marker in body:
            body = body.split(marker, 1)[1]
    if "このページに記載されている情報は古い可能性があります" in body[:350]:
        body = re.split(r"英語版のページをご覧ください[:：]", body, maxsplit=1)[-1]
    if "助けを求める 言語:" in body[:350]:
        body = body.split("¶", 1)[-1] if "¶" in body else title
    body = re.sub(r"Copy item path|Copy page Copy|<!--.*?-->|ソースコード: [^\s]+", " ", body)
    body = re.sub(r"^.{1,220}?¶\s*", "", body, count=1)
    body = re.sub(r"^numpy\..{1,400}?#\s*numpy\..{1,400}?\)#|^numpy\..{1,450}?\[source\]#", "", body)
    body = re.sub(r"\{\{[^}]*\}\}|\[source\]|[~#*|\x60]", " ", body)
    return re.sub(r"\s+", " ", body).strip()[:360] or title


def build(db: Path, directory: Path) -> None:
    import numpy as np

    from .dense import Encoder

    commands = (
        {x["url"]: x["description"] for x in json.loads((directory / "commands.json").read_text())}
        if (directory / "commands.json").exists()
        else {}
    )
    rows = []
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        for url, title, content in conn.execute("SELECT url,title,substr(content,1,8000) FROM pages ORDER BY url"):
            desc = commands.get(url) or description(title, content)
            example = question(desc)
            rows.append((url, desc, example, facets(desc[:180])))
    model = Encoder(directory, 8)
    texts = ["passage: " + q + " " + desc[:180] for _, desc, q, _ in rows]
    matrix = np.vstack([model.encode(texts[i : i + 32]) for i in range(0, len(texts), 32)])
    np.save(directory / "purpose.npy", matrix, allow_pickle=False)
    (directory / "purpose.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print(len(rows), sum(bool(r[2]) for r in rows))


def tokens(text: str) -> set[str]:
    parts = set()
    for word in re.findall("[一-龥ァ-ヶー]+|[a-zA-Z0-9_]{3,}", text.lower()):
        if word.isascii():
            if word not in PRODUCTS:
                parts.add(word)
        else:
            parts.update(word[i : i + 2] for i in range(len(word) - 1))
    return parts - {"方法", "場合", "取得", "使用", "指定", "確認", "表示", "利用"}


class Purpose:
    def __init__(self, directory: Path, urls: list[str]):
        import numpy as np

        rows = json.loads((directory / "purpose.json").read_text(encoding="utf-8"))
        self.matrix = np.load(directory / "purpose.npy", allow_pickle=False)
        if [r[0] for r in rows] != urls or self.matrix.shape != (len(urls), 384):
            raise ValueError("Incompatible purpose index")
        self.urls = urls
        self.words = []
        self.parts = []
        self.postings: dict[str, list[int]] = defaultdict(list)
        for i, (_, desc, example, groups) in enumerate(rows):
            words = tokens(desc[:240] + " " + example)
            self.words.append(words)
            self.parts.append([set(g) for g in groups])
            for w in words:
                self.postings[w].append(i)
        self.weights = None
        if (directory / "purpose-weights.json").exists() and os.getenv("KWR_PURPOSE_RANK") != "0":
            self.weights = np.array(json.loads((directory / "purpose-weights.json").read_text()), dtype=float)
            if self.weights.shape != (10,) or not np.isfinite(self.weights).all():
                raise ValueError("Invalid purpose weights")

    def search(self, query, vector, start, end, training=False):
        from bisect import bisect_left
        from math import log

        import numpy as np

        scores = self.matrix[start:end] @ vector
        top = scores.argsort()[::-1][:36]
        rank = {int(j) + start: i + 1 for i, j in enumerate(top)}
        query_words = tokens(query)
        overlap: Counter[int] = Counter()
        total = 0.0
        for w in sorted(query_words):
            posting = self.postings.get(w, [])
            a, b = bisect_left(posting, start), bisect_left(posting, end)
            if b > a:
                weight = log(1 + (end - start) / (b - a))
                total += weight
                for i in posting[a:b]:
                    overlap[i] += weight
        groups = facets(query) if os.getenv("KWR_FACETS") != "0" else [[], [], []]
        best = float(scores[top[0]])
        rows = {}
        for i in sorted(set(rank) | {i for i, _ in overlap.most_common(32)}):
            sim = float(scores[i - start])
            lex = overlap[i] / max(total, 1)
            obj, act, cond = [len(set(q) & g) / max(1, len(q)) for q, g in zip(groups, self.parts[i], strict=True)]
            r = rank.get(i, 0)
            rows[self.urls[i]] = [
                max(-2, 15 * (sim - best)),
                1 / r if r else 0,
                lex,
                lex**2,
                obj,
                act,
                cond,
                obj * act,
                act * cond,
                len(query_words & self.words[i]) / max(1, len(self.words[i])),
            ]
        if training:
            return rows
        weights = self.weights
        if weights is None:
            weights = np.array([1, 1, 2, 0, 0.5, 0.5, 0.5, 0, 0, 0])
        values = np.asarray(list(rows.values())) @ weights
        order = values.argsort()[::-1][:14]
        names = list(rows)
        median = float(np.median(values))
        return {names[i]: float(max(0, min(7, values[i] - median + 1.5 / (j + 1)))) for j, i in enumerate(order)}


def train(source: Path, directory: Path) -> None:
    from bisect import bisect_left

    import numpy as np

    from .dense import Encoder

    with np.load(directory / "index.npz", allow_pickle=False) as data:
        urls = data["urls"].tolist()
    index = Purpose(directory, urls)
    labels = json.loads(source.read_text(encoding="utf-8"))
    model = Encoder(directory, 6)
    differences = []
    for at in range(0, len(labels), 32):
        batch = labels[at : at + 32]
        vectors = model.encode(["query: " + x["query"] for x in batch])
        for x, v in zip(batch, vectors, strict=True):
            key = profile(x["query"])[0]
            if not key:
                continue
            prefix = "https://" + PRODUCTS[key]
            lo, hi = bisect_left(urls, prefix), bisect_left(urls, prefix[:-1] + "0")
            if lo == hi:
                continue
            rows = index.search(x["query"], v, lo, hi, True)
            gold = {u.split("#")[0].rstrip("/") for u in x["gold"]}
            wrong = [f for u, f in rows.items() if u.rstrip("/") not in gold]
            if not wrong:
                continue
            for u, f in rows.items():
                if u.rstrip("/") in gold:
                    differences.extend(np.array(f) - wrong)
    if not differences:
        raise ValueError("No matched examples")
    x = np.array(differences)
    weights = np.zeros(10)
    for _ in range(15):
        p = 1 / (1 + np.exp(np.clip(x @ weights, -40, 40)))
        weights += np.linalg.solve((x.T * (p * (1 - p))) @ x + 20 * np.eye(10), x.T @ p - 20 * weights)
    print(len(x), weights)
    (directory / "purpose-weights.json").write_text(json.dumps(weights.tolist()))


if __name__ == "__main__":
    import sys

    if len(sys.argv) == 4 and sys.argv[3] == "--train":
        train(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        build(Path(sys.argv[1]), Path(sys.argv[2]))
