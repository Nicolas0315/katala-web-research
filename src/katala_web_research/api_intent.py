"""Map Japanese purpose words to local MDN families and affirmative lookup targets."""

import re
from functools import lru_cache

from . import operations, routing
from .archive import Archive
from .intent import parse
from .models import SearchResult

ROOT = "https://developer.mozilla.org/ja/docs/Web/API/"
FAMILIES = (
    ("双方向|常時接続|ソケット", "WebSocket"),
    ("通知", "Notification"),
    ("音声処理|音響|音声.{0,8}ノード", "AudioContext"),
    ("動画|メディア要素|再生速度", "HTMLMediaElement"),
    ("ファイル.{0,10}(読|非同期)|ローカルファイル", "FileReader"),
    ("描画|図形|画素|塗り|キャンバス", "CanvasRenderingContext2D"),
    ("リクエストヘッダー|ヘッダー|ヘッダを", "Headers"),
    ("検索パラメータ|クエリ文字列", "URLSearchParams"),
    ("フォームデータ", "FormData"),
    ("クリップボード", "Clipboard"),
    ("位置情報|現在地|緯度", "Geolocation"),
    ("ページ遷移|閲覧履歴|ブラウザの履歴", "History"),
    ("ローカルストレージ|ブラウザ.{0,6}保存", "Storage"),
    ("マウスイベント|マウスのボタン", "MouseEvent"),
    ("キー入力|キーボード", "KeyboardEvent"),
    ("ドラッグ|ドロップ", "DataTransfer"),
    ("サーバー送信|一方向.{0,8}イベント", "EventSource"),
    ("データベース.{0,8}トランザクション", "IDBTransaction"),
    ("バックグラウンド.{0,8}キャッシュ", "Cache"),
    ("スクロール|ウィンドウ", "Window"),
    ("文書|ページ全体", "Document"),
    ("要素|属性", "Element"),
)
ACTIONS = (
    ("取り消|中止", "abort cancel"),
    ("消去|消したい|削除", "clear remove delete"),
    ("変更|設定|指定", "set"),
    ("送信|送りたい", "send post"),
    ("受信|メッセージが", "message"),
    ("終了|閉じ", "close end"),
    ("開始|接続が確立", "open start"),
    ("エラー|失敗", "error"),
    ("許可|権限", "permission"),
    ("大きさ|サイズ", "size"),
    ("状態", "state"),
    ("追加", "add append"),
    ("取得|取り出", "get"),
    ("読み込|読み取", "read load"),
    ("書き込", "write"),
    ("待ち|残量", "buffered"),
    ("選択", "select"),
    ("子要素", "children child"),
    ("画面の幅", "width"),
    ("高さ", "height"),
)


@lru_cache(maxsize=256)
def family(q: str) -> tuple[str, frozenset[str]]:
    name = next((name for pattern, name in FAMILIES if re.search(pattern, q)), "")
    words = frozenset(w for pattern, values in ACTIONS if re.search(pattern, q) for w in values.split())
    return (ROOT + name + "/" if name else ""), words


def bonus(q: str, url: str) -> float:
    prefix, words = family(q)
    if not prefix or not url.startswith(prefix):
        return 0.0
    leaf = url[len(prefix) :].lower()
    return 4.0 + min(5.0, 2.5 * sum(w in leaf for w in words))


def retrieve(db: Archive, q: str) -> list[SearchResult]:
    prefix, _ = family(q)
    if not prefix:
        return []
    rows = db.conn.execute(
        "SELECT url,title FROM pages WHERE url>=? AND url<? ORDER BY url", (prefix, prefix[:-1] + "0")
    )
    order = sorted(rows, key=lambda row: -bonus(q, row[0]))[:48]
    return [SearchResult(url=u, title=t, source="family", rank=i) for i, (u, t) in enumerate(order, 1)]


def lookup(key: str, q: str) -> str:
    if not operations.read_only(q) or not re.search("せず|しない|さず|ずに|なく|取り除かず", q):
        return ""
    if key == "git" and "一覧" in q:
        objects = {"作業ツリー": "worktree", "ブランチ": "branch", "タグ": "tag", "リモート": "remote"}
        nouns = "|".join(objects)
        focus = re.split("せず|しない|さず|ずに|なく|取り除かず", q)[-1]
        requested = set(re.findall(nouns, focus))
        if not requested and re.fullmatch(r"(?:で|に|、|\s)*一覧.*", focus):
            requested = set(re.findall(nouns, q))
        if len(requested) == 1:
            return routing.GIT + objects[requested.pop()]
    if key == "docker":
        found = operations.docker_target(q)
        if found:
            return routing.DOCKER + found
        obj = parse(q).target
        if "一覧" in q and "compose" not in q.lower():
            for label, name in (
                ("コンテナ", "container"),
                ("イメージ", "image"),
                ("ボリューム", "volume"),
                ("ネットワーク", "network"),
            ):
                if obj == label:
                    return routing.DOCKER + name + "/ls"
    return ""


def active(hits: list[SearchResult]) -> list[SearchResult]:
    if len(hits) <= 160:
        return hits
    return hits[:112] + [
        h
        for h in hits[112:]
        if len(h.metadata["engine_ranks"]) > 1 or min(h.metadata["engine_ranks"].values(), default=999) <= 32
    ]
