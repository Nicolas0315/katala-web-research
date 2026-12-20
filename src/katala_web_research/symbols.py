"""Recover rare API identifiers appearing only in archived page bodies."""

from .archive import Archive
from .japanese import PRODUCTS, profile
from .models import SearchResult


def find(db: Archive, query: str) -> list[SearchResult]:
    key, words, _ = profile(query)
    prefix = "https://" + PRODUCTS[key]
    terms = [w for w in words if w.lower() not in PRODUCTS and len(w) >= 4]
    hits: list[SearchResult] = []
    seen = set()
    for w in sorted(terms, key=len, reverse=True)[:2]:
        # Only literal, bounded identifier phrases. Skip common terms.
        phrase = '"' + w.replace('"', '""') + '"'
        if (
            len(db.conn.execute("SELECT rowid FROM pages_fts WHERE pages_fts MATCH ? LIMIT 161", (phrase,)).fetchall())
            > 160
        ):
            continue
        for url, title, body in db.conn.execute(
            """
            SELECT p.url,p.title,substr(p.content,1,480) FROM pages_fts
            JOIN pages p ON p.id=pages_fts.rowid
            WHERE pages_fts MATCH ? AND p.url>=? AND p.url<?
            ORDER BY bm25(pages_fts,4,1),p.url LIMIT 5""",
            (phrase, prefix, prefix[:-1] + "0"),
        ):
            if url not in seen:
                hits.append(SearchResult(url=url, title=title, snippet=body, source="identifier", rank=len(hits) + 1))
                seen.add(url)
    return hits
