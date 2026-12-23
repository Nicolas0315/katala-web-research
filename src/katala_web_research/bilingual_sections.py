"""Local paragraph search with independent candidate budgets per documentation family."""

import os
import re
import sqlite3
from contextlib import closing
from functools import lru_cache

from . import examples, native_sections, parallel_terms
from .models import SearchResult

FAMILIES = ("lesson", "reference", "library")
SIGNAL = re.compile(
    "列挙型|所有権|借用|コンパイル|コンパイラ|トレイト|マクロ|ジェネリック|型引数|型推論|構造体|クロージャ|ライフタイム|スコープ|束縛|戻り値|関数|変数|型変換|型の|引数|タプル|イテレータ|反復子|スレッド|パターン|分岐|文字列|整数|配列|エラー|言語仕様|ソースコード|標準ライブラリ|メモリ|パニック|モジュール|クレート|コンストラクタ|ポインタ|ビルド|実行時|コンパイル時"
)


def terms(text):
    return set(examples.words(text)) | set(re.findall("[a-z]{3,}", text.lower()))


def initialize(db):
    db.execute("CREATE VIRTUAL TABLE lesson USING fts5(title UNINDEXED,url UNINDEXED,body UNINDEXED,heading,content)")
    db.execute(
        "CREATE VIRTUAL TABLE reference USING fts5(title UNINDEXED,url UNINDEXED,body UNINDEXED,heading,content)"
    )
    db.execute("CREATE VIRTUAL TABLE library USING fts5(title UNINDEXED,url UNINDEXED,body UNINDEXED,heading,content)")


def add(db, family, title, url, body, glossary):
    if family not in FAMILIES:
        raise ValueError(family)

    def expand(text):
        tokens = terms(text)
        for token in tuple(tokens):
            if token in glossary:
                tokens.update(examples.words(glossary[token]))
        return " ".join(sorted(tokens))

    slug = url.rsplit("/", 1)[-1].removesuffix(".html")
    insert = {
        "lesson": "INSERT INTO lesson VALUES(?,?,?,?,?)",
        "reference": "INSERT INTO reference VALUES(?,?,?,?,?)",
        "library": "INSERT INTO library VALUES(?,?,?,?,?)",
    }
    db.execute(insert[family], (title, url, body[:600], expand(title + " " + slug), expand(body)))


@lru_cache(maxsize=4)
def vocabulary(path, stamp):
    return parallel_terms.load(path)


def find(archive, query):
    query = parallel_terms.positive(query)
    if not SIGNAL.search(query) or examples.OTHER.search(query):
        return []
    path = archive.with_name(archive.name + ".sections")
    if not path.is_file():
        return []
    lex = archive.with_name(archive.name + ".parallel.json")
    keys = set()
    if lex.is_file():
        keys.update(k for k, v in vocabulary(lex, lex.stat().st_mtime_ns).items() if any(w in query for w in v.split()))
    native = native_sections.request(path, query=query, keys=sorted(keys))
    if native is not None:
        return [SearchResult(**row) for row in native]
    keys.update(terms(query))
    if not keys:
        return []
    match = " OR ".join('"' + k + '"' for k in sorted(keys, key=lambda t: (-len(t), t))[:48])
    groups = []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for family in FAMILIES:
            hits = {}
            sql = {
                "lesson": "SELECT title,url,body,-bm25(lesson,0,0,0,2,1) FROM lesson WHERE lesson MATCH ? ORDER BY 4 DESC,rowid",
                "reference": "SELECT title,url,body,-bm25(reference,0,0,0,2,1) FROM reference WHERE reference MATCH ? ORDER BY 4 DESC,rowid",
                "library": "SELECT title,url,body,-bm25(library,0,0,0,2,1) FROM library WHERE library MATCH ? ORDER BY 4 DESC,rowid",
            }[family]
            for title, url, body, score in db.execute(sql, (match,)):
                hits.setdefault(url, SearchResult(title, url, body, source="section-" + family, score=score))
                if len(hits) == 3:
                    break
            groups.append(list(hits.values()))
    # Scores from differently sized corpora are not comparable.
    return [group[i] for i in range(3) for group in groups if len(group) > i]


def combine(query, primary, extra):
    if not extra:
        return primary
    style = examples.kind(query)
    if not style and re.search(
        "トレイト|ジェネリック|列挙型|クロージャ|借用|タプル|ライフタイム|イテレータ|構造体|コンパイル|マクロ", query
    ):
        style = "lesson"
    rust = any(h.url.startswith(examples.ROOT) for h in primary[:2])
    if not style and not rust:
        return primary
    if not style:
        style = "library" if "/std/" in primary[0].url else "lesson"
    if os.getenv("KWR_SECTION_BINARY"):
        native = native_sections.request(
            primary=[h.to_dict() for h in primary], extra=[h.to_dict() for h in extra], style=style, rust=rust
        )
        if native is not None:
            return [SearchResult(**row) for row in native]
    targeted = [h for h in extra if h.source == "section-" + style]
    # Protect the two leaders. Promote supporting evidence for a weak specialist tail.
    slots = 2 if not rust else 4
    result = []
    seen = set()
    for h in primary[:slots] + targeted[:2] + primary[slots:] + extra:
        if h.url not in seen:
            seen.add(h.url)
            h.rank = len(result) + 1
            result.append(h)
        if len(result) == 5:
            break
    return result


def rerank(archive, hits, semantic):
    """Fuse independent passage rankings, retrieving only local rows by URL."""
    if not semantic:
        return hits
    scores = {h.url: 1 / (8 + i // 3) for i, h in enumerate(hits)}
    rows = {h.url: h for h in hits}
    path = archive.with_name(archive.name + ".sections")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for i, url in enumerate(sorted(semantic, key=semantic.get, reverse=True)[:12]):
            if not url.startswith(examples.ROOT):
                continue
            if url not in rows:
                if "/reference/" in url:
                    family, sql = "reference", "SELECT title,body FROM reference WHERE rowid=?"
                elif "/std/" in url:
                    family, sql = "library", "SELECT title,body FROM library WHERE rowid=?"
                else:
                    family, sql = "lesson", "SELECT title,body FROM lesson WHERE rowid=?"
                lookup = section_ids(path, path.stat().st_mtime_ns)
                if (family, url) not in lookup:
                    continue
                row = db.execute(sql, (lookup[family, url],)).fetchone()
                if not row:
                    continue
                rows[url] = SearchResult(row[0], url, row[1], source="section-" + family, score=semantic[url])
            scores[url] = scores.get(url, 0) + 1.3 / (8 + i)
    return sorted(rows.values(), key=lambda h: scores[h.url], reverse=True)


@lru_cache(maxsize=4)
def section_ids(path, stamp):
    ids = {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for family, sql in (
            ("reference", "SELECT rowid,url FROM reference"),
            ("library", "SELECT rowid,url FROM library"),
            ("lesson", "SELECT rowid,url FROM lesson"),
        ):
            for rid, url in db.execute(sql):
                ids.setdefault((family, url), rid)
    return ids
