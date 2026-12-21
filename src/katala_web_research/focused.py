"""Object/action features for the optional focused retrieval path."""

import re
from functools import lru_cache
from urllib.parse import unquote, urlsplit

from . import diverse
from .models import SearchResult

NOUNS = """
plugin プラグイン 拡張機能
manifest マニフェスト
worktree 作業ツリー 作業ディレクトリ
branch ブランチ
commit コミット
volume ボリューム
network ネットワーク
container コンテナ
image イメージ
repository リポジトリ
package パッケージ クレート
version バージョン
process プロセス
thread スレッド
device デバイス 装置
buffer バッファ
memory メモリ
module モジュール
driver ドライバ
disk ディスク
service サービス
file ファイル
directory フォルダ ディレクトリ
config 設定
secret 秘密
token トークン
stream ストリーム
client クライアント
request リクエスト 要求
response レスポンス 応答
server サーバ
event イベント
type 型
text テキスト
string 文字列
grid 格子 グリッド
color 色
array 配列
matrix 行列
axis 軸
element 要素
polynomial 多項式
function 関数
object オブジェクト
"""
ACTIONS = """
remove 削除 取り除 消去 消した
disable 無効に 無効化
enable 有効に 有効化 再び使
list 一覧 列挙
show 表示 見たい
inspect 詳細 調べ
create 作成 作り 新規
add 追加
update 更新
stop 停止 止め
start 起動 開始
restart 再起動
push 送信 送り アップロード
pull 取得 ダウンロード
save 保存
restore 復元 元に戻
copy コピー 複製
move 移動
rename 改名 名前を変更
search 検索 探す
compare 比較
convert 変換
split 分割 分け
join 結合
sort 並べ替 ソート
read 読み込
write 書き込
count 個数 数え
check 検査 確認
run 実行
"""
ALIASES = {
    "rm": "remove",
    "delete": "remove",
    "ls": "list",
    "get": "show",
    "new": "create",
    "exec": "run",
    "configuration": "config",
}
PAIRS = [
    (line.split()[0], line.split()[1:], i)
    for i, block in enumerate((NOUNS, ACTIONS))
    for line in block.strip().splitlines()
]


def parse(query: str) -> tuple[set[str], set[str]]:
    result: tuple[set[str], set[str]] = (set(), set())
    words = {ALIASES.get(w, w) for w in re.findall("[a-z0-9_]+", query.casefold())}
    for key, values, group in PAIRS:
        if key in words or any(v in query for v in values):
            result[group].add(key)
    if "restart" in result[1]:
        result[1].discard("start")
    return result


@lru_cache(maxsize=24000)
def labels(url: str, title: str) -> set[str]:
    path = unquote(urlsplit(url).path).rstrip("/").removesuffix(".html")
    text = "/".join(path.split("/")[-2:]) + " " + title.split(" — ")[0][:70]
    words = set(re.findall("[a-z]+", text.lower()))
    words.update(w[:-1] for w in list(words) if len(w) > 3 and w.endswith("s"))
    return {ALIASES.get(w, w) for w in words}.union(*parse(text))


def boost(intent: tuple[set[str], set[str]], h: SearchResult) -> float:
    objects, actions = intent
    if not objects or not actions:
        return 0.0
    terms = labels(h.url, h.title)
    if not objects & terms:
        return 0.0
    if actions & terms:
        return 6.0
    return 0.75


def scope(query: str, h: SearchResult) -> int:
    # A kernel documentation site already fixes the platform.
    if urlsplit(h.url).hostname == "docs.kernel.org":
        return 0
    return diverse.scope(query, h)


def budget(size: int, gap: float) -> int:
    return min(5, size) if gap < 0.8 else 0
