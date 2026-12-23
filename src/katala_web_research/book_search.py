"""Local edition-aware search for Japanese learning requests."""

import re
import sqlite3
from contextlib import closing
from functools import lru_cache

from .models import SearchResult

BOOK = re.compile(r"https://(?:doc\.rust-jp\.rs/book-ja|doc\.rust-lang\.org/book)/ch\d+-\d+-([a-z0-9_-]+)\.html\Z")
TOPICS = {
    "複数.*接続|マルチスレッド|並行.*処理": "multithreaded|web-server|concurrency",
    "ウェブサーバ|ウェブ.*サーバ": "web-server|single-threaded",
    "自動テスト|単体テスト|テスト.*書": "testing|writing-tests",
    "列挙型": "enums",
    "パターン.*分岐|パターンマッチ": "patterns|enums|match",
    "所有権": "ownership",
    "カプセル化|オブジェクト指向|継承": "what-is-oo|oop",
    "借用|参照.*借り": "references-and-borrowing",
    "ジェネリック|型引数": "generics",
    "非同期処理": "async|futures",
    "ライフタイム|生存期間": "lifetime",
    "スマートポインタ": "smart-pointers",
    "エラー処理": "error-handling",
    "トレイト": "traits",
}


def grams(text):
    return {text[i : i + 2] for i in range(len(text) - 1)}


@lru_cache(maxsize=2)
def _read(path, stamp):
    out = []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        for url, title, body in db.execute(
            "SELECT url,title,substr(content,1,1800) FROM pages WHERE url LIKE 'https://doc.rust-jp.rs/book-ja/ch%' OR url LIKE 'https://doc.rust-lang.org/book/ch%' ORDER BY url"
        ):
            match = BOOK.fullmatch(url)
            if match and body and len(body) > 90 and title and title != "Redirection":
                out.append((url, title, body[:480], match[1], grams(title.split(" - ")[0]), grams(body)))
    return tuple(out)


def chapters(archive):
    path = archive.resolve()
    # Committed changes may still live only in a writer's WAL.
    try:
        if path.with_name(path.name + "-wal").stat().st_size:
            return _read.__wrapped__(path, None)
    except FileNotFoundError:
        pass
    s = path.stat()
    return _read(path, (s.st_ino, s.st_mtime_ns, s.st_size))


def find(archive, query):
    if not re.search("学び|入門|初めて|練習|一から|基本|理解|例で|書き方|特徴|仕組み|列挙型.*分岐", query):
        return []
    # A primitive type or a type property is not itself a learning request.
    if not re.search("学び|入門|練習|初めて|理解|書き方|例で", query) and re.search(
        "借用.*所有.*変換|所有.*借用.*切り替|基本型|基本的な性質|組み込み命令|基本ソフト|基本的な特性", query
    ):
        return []
    signals = [p for cue, p in TOPICS.items() if re.search(cue, query)]
    if not signals or re.search("ではなく|以外|カーネル|ブラウザ|コンテナ", query):
        return []
    terms = grams(query)
    ranked = []
    for url, title, text, slug, head, body in chapters(archive):
        matches = sum(bool(re.search(p, slug)) for p in signals)
        if matches:
            score = matches + 0.11 * len(terms & head) + 0.013 * len(terms & body)
            if re.search("基本|学び|入門|練習|一から|書き方", query) and "-00-" in url:
                score += 0.4
            ranked.append(SearchResult(title=title, url=url, snippet=text, score=score, source="book"))
    ranked.sort(key=lambda h: -h.score)
    for i, h in enumerate(ranked, 1):
        h.rank = i
    return ranked[:5]
