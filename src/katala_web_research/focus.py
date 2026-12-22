"""Compare candidate API families and bilingual operations on a closed local corpus."""

import re
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from . import api_intent, title_index
from .archive import Archive
from .models import SearchResult
from .section_terms import generation

FAMILIES = api_intent.FAMILIES + (
    ("範囲|始点|終点|文書断片", "Range"),
    ("マウス|クリック位置", "MouseEvent"),
    ("打鍵|キーが|キーの|キーを|長押し", "KeyboardEvent"),
    ("イベント", "Event"),
    ("端末|ブラウザが|デバイス", "Navigator"),
    ("ノード|兄弟", "Node"),
    ("タッチ|指先", "TouchEvent"),
    ("ポインタ", "PointerEvent"),
    ("選択範囲|選択中", "Selection"),
    ("アニメーション", "Animation"),
    ("映像トラック|音声トラック", "MediaStreamTrack"),
    ("音声|音量|動画", "HTMLMediaElement"),
    ("ファイル|バイナリ", "Blob"),
    ("応答|レスポンス", "Response"),
    ("要求|リクエスト", "Request"),
    ("スタイル|書式", "CSSStyleDeclaration"),
    ("ページ|画面", "Window"),
)
ACTIONS = api_intent.ACTIONS + (
    ("複製|コピー", "clone copy"),
    ("切り取", "extract"),
    ("移動量", "movement"),
    ("横方向|横座標", "x"),
    ("縦方向|縦座標", "y"),
    ("再開", "resume play"),
    ("停止|一時停", "stop pause"),
    ("キャンセル", "cancel abort"),
    ("挿入", "insert"),
    ("作成|生成|作り", "create"),
    ("属性", "attribute"),
    ("押され|ボタン", "buttons button"),
    ("繰り返|連打", "repeat"),
    ("既定", "default"),
    ("発生元|対象", "target"),
    ("先頭|最初", "first start"),
    ("末尾|最後", "last end"),
    ("親", "parent"),
    ("次の", "next"),
    ("前の", "previous"),
    ("子", "child"),
    ("文字列", "text string"),
    ("位置|座標", "position point"),
    ("幅", "width"),
    ("長さ", "length"),
    ("有効", "enabled"),
    ("フォーカス", "focus"),
    ("全画面", "fullscreen"),
    ("画面移動|スクロール", "scroll"),
    ("再生", "play"),
    ("再生速度", "rate"),
    ("変化|変更", "change"),
    ("接続", "connect"),
    ("名前", "name"),
    ("種類|形式", "type"),
    ("内容", "contents content"),
    ("比較", "compare"),
    ("音量", "volume"),
    ("色", "color"),
    ("描画|描き", "draw"),
    ("画像", "image"),
)
LEXICON = (
    ("マスク|欠測|欠損", "ma masked mask"),
    ("無効|除外", "invalid mask"),
    ("置換|埋め", "fill filled replace"),
    ("行列", "matrix"),
    ("形状|形を", "shape reshape"),
    ("転置", "transpose"),
    ("並べ替|整列", "sort sorted"),
    ("最大", "max maximum"),
    ("最小", "min minimum"),
    ("平均", "mean average"),
    ("合計|総和", "sum"),
    ("分散", "var variance"),
    ("中央値", "median"),
    ("標準偏差", "std"),
    ("累積", "cum cumulative"),
    ("積", "prod product"),
    ("差分", "diff difference"),
    ("真偽|論理", "logical bool"),
    ("複素", "complex"),
    ("対角", "diag diagonal"),
    ("連結|結合", "join concatenate stack"),
    ("分割", "split"),
    ("抽出", "extract select"),
    ("番号|添字|位置", "index indices"),
    ("次元", "axis ndim dimension"),
    ("型", "type dtype"),
    ("文字列", "str string strings"),
    ("一致|等しい", "equal match"),
    ("丸め", "round"),
    ("要素数", "size length"),
    ("除算|割り", "divide division"),
    ("平方", "square sqrt"),
    ("対数", "log"),
    ("逆行列", "inv inverse"),
    ("乱数", "random"),
    ("読み込", "read load"),
    ("書き込", "write"),
    ("ファイル", "file fs"),
    ("パス", "path"),
    ("ディレクトリ", "dir directory"),
    ("スレッド", "thread"),
    ("共有", "shared sync"),
    ("参照", "ref reference"),
    ("可変", "mut mutable"),
    ("借用", "borrow"),
    ("排他", "mutex lock"),
    ("待ち|同期", "wait sync"),
    ("時間|時刻", "time duration instant"),
    ("反復", "iter iterator"),
    ("標準入力", "stdin"),
    ("標準出力", "stdout"),
    ("標準エラー", "stderr"),
    ("バッファ", "buf buffer"),
    ("アドレス", "addr address"),
    ("通信|接続", "net socket"),
    ("プロセス", "process"),
    ("子プロセス", "child"),
    ("失敗|エラー", "error err"),
    ("集合", "set"),
    ("ハッシュ", "hash"),
    ("対応表", "map"),
    ("優先度", "heap priority"),
    ("両端", "deque"),
    ("順序|昇順", "ordered btree"),
    ("リスト", "list"),
    ("ポインタ", "ptr pointer"),
    ("変換", "convert into from"),
    ("初期化", "init initialize"),
    ("環境変数", "env var"),
)


def words(q: str, rules: tuple[tuple[str, str], ...]) -> set[str]:
    return {w for pattern, tokens in rules if re.search(pattern, q) for w in tokens.split()}


def tokens(text: str) -> set[str]:
    return set(re.findall("[a-z]+", re.sub("([a-z])([A-Z])", r"\1 \2", text).lower()))


def families(db: Archive, q: str) -> list[SearchResult]:
    names = sorted({name for p, name in FAMILIES if re.search(p, q)})
    actions = words(q, ACTIONS)
    if not names or not actions:
        return []
    choices = []
    for name in names:
        prefix = api_intent.ROOT + name + "/"
        for url, t in db.conn.execute(
            "SELECT url,title FROM pages WHERE url>=? AND url<? ORDER BY url", (prefix, prefix[:-1] + "0")
        ):
            matches = actions & tokens(url[len(prefix) :])
            if matches:
                choices.append((min(11, 4 + 3 * len(matches)), url, t))
    return ranked(choices)


def ranked(choices: list[tuple[int, str, str]]) -> list[SearchResult]:
    return [
        SearchResult(url=u, title=t, source="focus", rank=i, metadata={"focus_bonus": s})
        for i, (s, u, t) in enumerate(sorted(choices, key=lambda x: (-x[0], x[1]))[:40], 1)
    ]


@lru_cache(maxsize=4)
def postings(path: Path, version: tuple[int, int, int], prefix: str) -> dict[str, list[tuple[str, str, bool]]]:
    index: dict[str, list[tuple[str, str, bool]]] = defaultdict(list)
    vocabulary = set(" ".join(w for _, w in LEXICON).split())
    with closing(Archive(path, read_only=True)) as db:
        for u, t, s in db.conn.execute(
            "SELECT url,title,substr(content,1,480) FROM pages WHERE url>=? AND url<? ORDER BY url",
            (prefix, prefix[:-1] + "0"),
        ):
            if t == "Redirection":
                continue
            name = tokens(u[len(prefix) :].removesuffix(".html"))
            for term in vocabulary & (name | tokens(t + " " + s)):
                index[term].append((u, t, term in name))
    return index


def retrieve(db: Archive, key: str, q: str) -> list[SearchResult]:
    if key in ("mdn", "javascript", "ブラウザ"):
        return families(db, q)
    if key not in ("rust", "numpy") or db.conn.in_transaction:
        return []
    path = db.path.resolve()
    if title_index._pending(path):
        return []
    prefix = "https://doc.rust-lang.org/std/" if key == "rust" else "https://numpy.org/doc/stable/reference/generated/"
    # Prefix scan uses a slash-terminated directory.

    version = generation(path)
    index = postings(path, version, prefix)
    if title_index._pending(path) or generation(path) != version:
        return []
    scores: dict[tuple[str, str], int] = defaultdict(int)
    for word in sorted(words(q, LEXICON)):
        for u, t, strong in index.get(word, ()):
            scores[u, t] += 4 if strong else 1
    return ranked([(min(14, s), u, t) for (u, t), s in scores.items() if s >= 4])


@lru_cache(maxsize=1)
def snapshot(path: Path, version: tuple[int, int, int]) -> dict[str, tuple[str, str]] | None:
    with closing(Archive(path, read_only=True)) as db:
        if db.conn.execute("SELECT count(*) FROM pages").fetchone()[0] > 30000:
            return None
        return {u: (t, s) for u, t, s in db.conn.execute("SELECT url,title,substr(content,1,480) FROM pages")}


def projection(path: Path) -> dict[str, tuple[str, str]] | None:
    path = path.resolve()
    if title_index._pending(path):
        return None
    version = generation(path)
    data = snapshot(path, version)
    if generation(path) != version or title_index._pending(path):
        return None
    return data


def warm(path: Path) -> None:
    if projection(path) is not None:
        with closing(Archive(path, read_only=True)) as db:
            for key in ("rust", "numpy"):
                retrieve(db, key, "")


def reserve(ordered: list[SearchResult]) -> list[SearchResult]:
    """Retain strong bilingual matches before filling the ordinary route budget."""
    from .routing import reserve as ordinary

    keep = [h for h in ordered if h.metadata.get("focus_bonus", 0) >= 7][:8]
    ids = {h.url for h in keep}
    return (keep + [h for h in ordinary(ordered) if h.url not in ids])[:64]
