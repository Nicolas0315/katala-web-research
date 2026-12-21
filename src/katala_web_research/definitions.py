"""Build an offline inverted index of definitions, not incidental mentions."""

import json
import os
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

from .archive import Archive
from .japanese import PRODUCTS, profile
from .models import SearchResult

NAME = r"[A-Za-z_][A-Za-z0-9_.-]{1,90}"
SIGNATURE = re.compile(rf"(?m)^(?:class |async |@)?({NAME})\s*\(([^()\n]{{0,320}})\)\s*¶")
SYNTAX = re.compile(r"Syntax:\s*\|?\s*([a-z][a-z0-9_]+)\b")
FLAG = re.compile(r"(?<![\w-])--([a-z][a-z0-9-]{2,50})\b")
PARAM = re.compile(r"^\s*\*{0,2}([A-Za-z_]\w*)")


def extract(url: str, title: str, body: str) -> dict[str, int]:
    terms: dict[str, int] = {}

    def add(word: str, weight: int) -> None:
        word = word.lower()
        if re.fullmatch(NAME, word) and word not in PRODUCTS:
            terms[word] = max(terms.get(word, 0), weight)

    def definition(name: str, args: str) -> None:
        add(name, 5)
        add(name.split(".")[-1], 4)
        for item in args.split(","):
            if match := PARAM.match(item):
                add(match[1], 1)

    leaf = unquote(url).rstrip("/").split("/")[-1].removesuffix(".html")
    if "developer.mozilla.org/" in url or "numpy.org/" in url:
        add(leaf, 5)
        add(leaf.split(".")[-1], 4)
        add(title.split(" — ")[0].removesuffix("()").replace(".prototype.", "."), 5)
        if m := re.match(r"numpy\.[\w.]+#\s*numpy\.[\w.]+\(([^)]{1,300})\)", body):
            definition(leaf, m[1])
    if "docs.python.org/" in url:
        add(leaf, 4)
        body = re.sub(r"(?m)^(@ |class |async )?([\w.]+\.) +([A-Za-z_]\w*)", r"\2\3", body)
        for api in re.findall(r"(?m)^([\w.]+) *¶", body):
            definition(api, "")
        for m in SIGNATURE.finditer(body):
            definition(m[1], m[2])
    if "nginx.org/" in url:
        for word in SYNTAX.findall(body):
            add(word, 5)
    if "/commands/" in url or "/reference/cli/" in url or "git-scm.com/docs/" in url:
        for word in FLAG.findall(body):
            add(word, 2)
    return terms


def build(archive: Path, directory: Path) -> None:
    postings: dict[str, list[tuple[str, int]]] = defaultdict(list)
    with closing(sqlite3.connect(archive.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for url, title, body in db.execute("SELECT url,title,content FROM pages ORDER BY url"):
            for word, w in extract(url, title, body).items():
                postings[word].append((url, w))
    (directory / "definitions.json").write_text(json.dumps(postings, sort_keys=True), encoding="utf-8")


@lru_cache(maxsize=1)
def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def find(db: Archive, query: str, directory: Path) -> list[SearchResult]:
    path = directory / "definitions.json"
    if os.getenv("KWR_DEFINITIONS") == "0" or not path.is_file():
        return []
    key, words, hints = profile(query)
    if not key:
        return []
    prefix = "https://" + PRODUCTS[key]
    index = load(path)
    scores: dict[str, float] = defaultdict(float)
    literal = {w.lower() for w in words}
    for word in sorted(literal | set(hints[:3])):
        entries = [(u, w) for u, w in index.get(word, []) if u.startswith(prefix)]
        if len(entries) > 24:
            continue
        for u, w in entries:
            scores[u] += w * (1 if word in literal else 0.4) / max(1, len(entries) ** 0.5)
    hits: list[SearchResult] = []
    for url in sorted(scores, key=lambda u: (-scores[u], u))[:10]:
        row = db.conn.execute("SELECT title,substr(content,1,480) FROM pages WHERE url=?", (url,)).fetchone()
        if row:
            hits.append(
                SearchResult(
                    title=row[0],
                    url=url,
                    snippet=row[1],
                    source="definition",
                    rank=len(hits) + 1,
                    metadata={"definition_score": min(7, scores[url])},
                )
            )
    return hits


if __name__ == "__main__":
    import sys

    build(Path(sys.argv[1]), Path(sys.argv[2]))
