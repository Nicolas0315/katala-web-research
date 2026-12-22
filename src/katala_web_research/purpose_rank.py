"""Purpose hints for the optional local reranker."""

import re
from functools import lru_cache

from . import contrast, routing
from .models import SearchResult

RUST = (
    ("書き込|出力", "write writer", "io fs"),
    ("読み取|読み込|読出", "read reader", "io fs"),
    ("バッファ|まとめて|回数を減", "buf buffered", "io"),
    ("スレッド|並行", "thread sync", "thread sync"),
    ("参照カウント|共同所有|所有権を共有", "arc rc", "sync rc"),
    ("子プロセス|外部プログラム", "child command", "process"),
    ("パス|ディレクトリ|フォルダ", "path dir directory", "fs path"),
    ("ファイル", "file", "fs"),
    ("接続|ソケット|アドレス", "socket addr ip tcp udp", "net"),
    ("待ち受け|受け入れ", "listener accept", "net"),
    ("エラー|失敗", "error result", "io error"),
    ("待ち時間|経過時間|時刻", "duration instant time", "time"),
    ("反復|順に|一つずつ", "iter iterator", "iter"),
    ("排他|ロック", "mutex lock guard", "sync"),
    ("文字列", "str string", "str string"),
    ("メモリ|バイト数", "size align", "mem"),
)


def rust_intent(q: str) -> tuple[set[str], set[str], str]:
    names: set[str] = set()
    modules: set[str] = set()
    for pattern, words, scope in RUST:
        if re.search(pattern, q):
            names.update(words.split())
            modules.update(scope.split())
    kind = (
        "fn"
        if re.search("関数|一度だけ|を返す|呼び出す", q)
        else "trait"
        if re.search("トレイト|実装すべき", q)
        else "enum"
        if re.search("列挙型|バリアント", q)
        else "struct"
        if re.search("構造体|保持|設定|管理|包ん|読みながら|繰り返し|まとめて|共有|待ち受け", q)
        else ""
    )
    return names, modules, kind


@lru_cache(maxsize=8192)
def rust_parts(url: str) -> tuple[str, str, set[str]]:
    path = url.partition("/std/")[2]
    leaf = path.rsplit("/", 1)[-1]
    return (
        path.split("/")[0],
        leaf.split(".")[0],
        set(re.findall(r"[a-z]+", re.sub("([A-Z])", r" \1", leaf.removesuffix(".html")).lower())),
    )


def rust_score(intent: tuple[set[str], set[str], str], url: str) -> float:
    names, modules, kind = intent
    scope, item, words = rust_parts(url)
    if not scope or item not in {"struct", "fn", "enum", "trait"}:
        return 0.0
    return (
        min(6.0, 2.2 * len(names & words)) + 1.1 * (scope in modules) + (2.0 if item == kind else -0.8 if kind else 0.0)
    )


def indirect(key: str, q: str) -> str:
    if re.search(
        "削除しない|取り下げない|取り下げず|戻したい|再び使|解除|防ぎたくない|したくない|せず|せぬ|消さない|しないで|ではなく|禁止しない",
        q,
    ):
        return ""
    explicit = routing.deletion(key, q)
    if explicit:
        return explicit
    if (
        key == "cargo"
        and re.search("公開|配布", q)
        and re.search("バージョン|版|リリース", q)
        and re.search("使われないよう|選ばれないよう|利用されないよう|新規.*防ぎ", q)
    ):
        return routing.CARGO + "yank"
    return ""


@lru_cache(maxsize=24000)
def terms(title: str, goal: str) -> set[str]:
    return contrast.grams(title + " " + goal)


def refine(text: str, prefix: str, hits: list[SearchResult], facts: dict[str, list[str]]) -> None:
    intent = rust_intent(text) if prefix == "https://doc.rust-lang.org/" else None
    grams = contrast.grams(text)
    for h in hits:
        goal = facts.get(h.url, [""])[0]
        overlap = len(grams & terms(h.title, goal))
        support = overlap / max(3, len(grams))
        delta = rust_score(intent, h.url) if intent else 0.0
        m = h.metadata
        m["purpose_delta"] = delta + min(4.0, 8 * support)
        m["selection_score"] += delta * 0.25 + 2 * support
        ranks = m["engine_ranks"]
        if overlap >= 2 and ("tasks" in ranks or "ruri" in ranks):
            m["vector_support"] = support
