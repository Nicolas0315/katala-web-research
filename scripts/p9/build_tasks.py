"""Compile local task and I/O vectors from archived descriptions and specifications."""

import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

import numpy as np
from build_goals import LEXICON
from embed import encode
from transformers import AutoModel, AutoTokenizer

EXTRA = """argument 引数
parameter 引数
output 出力
input 入力
result 結果
return 返り値
compute 計算
calculate 計算
evaluate 評価
matrix 行列
row 行
column 列
axis 軸
axes 複数の軸
mean 平均
variance 分散
distribution 分布
random 乱数
polynomial 多項式
coefficient 係数
mask マスク
missing 欠損値
slice 部分取得
bit ビット
character 文字
string 文字列
integer 整数
float 浮動小数点数
boolean 真偽値
bool 真偽値
tuple タプル
ndarray 配列
array 配列
dimension 次元
shape 形状
transform 変換
frequency 周波数
thread スレッド
task タスク
allocation 割り当て
memory メモリ
storage ストレージ
process プロセス
processor プロセッサ
hardware ハードウェア
schedule スケジュール
network ネットワーク
packet パケット
interface インターフェース
buffer バッファ
cache キャッシュ
filesystem ファイルシステム
directory ディレクトリ
path パス
permission 権限
read 読み取り
write 書き込み
load 読み込み
save 保存
image イメージ
container コンテナ
build ビルド
service サービス
configuration 設定
configure 設定
volume ボリューム
environment 環境
variable 変数
port ポート
log ログ
message メッセージ
error エラー
stream ストリーム
size サイズ
value 値
list 一覧
convert 変換
create 作成
check 確認
compare 比較
count 件数
position 位置
index 添字
sort 並べ替え
split 分割
join 結合
replace 置換
filter 絞り込み
copy コピー
delete 削除
remove 削除
select 選択
find 検索
search 検索
test テスト
enable 有効化
disable 無効化
update 更新
install インストール
monitor 監視
trace 追跡
debug デバッグ
limit 制限
suspend 一時停止
resume 再開"""
WORDS = LEXICON | dict(line.split() for line in EXTRA.splitlines())
ACTIONS = set(
    "compute calculate evaluate transform read write load save build configure convert create check compare sort split join replace filter copy delete remove select find search enable disable update install monitor trace debug limit suspend resume".split()
)


def terms(text):
    return [
        w if w in WORDS else w.removesuffix("s")
        for w in re.findall("[a-z]+", re.sub("([a-z])([A-Z])", r"\1 \2", text).lower())
    ]


def render(url, desc, spec):
    leaf = unquote(url.rstrip("/").split("/")[-1]).removesuffix(".html")
    tokens = terms(leaf + " " + desc[:360])
    verb = next((w for w in tokens if w in ACTIONS), "")

    def labels(words, n):
        return "・".join(list(dict.fromkeys(WORDS[w] for w in words if w in WORDS and w != verb))[:n])

    target = labels(tokens, 7) or leaf
    text = target + "を" + WORDS.get(verb, "操作") + "したい"
    for key, label in [("input", "入力"), ("output", "返り値")]:
        if spec.get(key):
            text += " " + label + " " + (labels(terms(spec[key]), 4) or spec[key][:32])
    return text + " " + desc[:100]


if __name__ == "__main__":
    directory, root = map(Path, sys.argv[1:])
    specs = dict(json.loads(line) for line in (root / "neural/specs.jsonl").read_text().splitlines())
    rows = sorted((u, render(u, d, specs[u])) for u, d, *_ in json.loads((root / "e5/purpose.json").read_text()))
    (root / "neural/tasks.json").write_text(json.dumps(rows, ensure_ascii=False))
    t = AutoTokenizer.from_pretrained(directory, local_files_only=True)
    m = AutoModel.from_pretrained(directory, local_files_only=True, attn_implementation="eager").eval().half().to("mps")
    texts = ["検索文書: " + s for _, s in rows]
    matrix = np.vstack([encode(m, t, texts[i : i + 128]) for i in range(0, len(texts), 128)])
    if not np.isfinite(matrix).all():
        raise ValueError("Invalid task vectors")
    np.savez(root / "neural/tasks.npz", urls=[u for u, _ in rows], vectors=matrix)
    print(matrix.shape)
