"""Create native uint32 postings locally. Rebuild on a different architecture."""

import json
import sqlite3
import sys
from array import array
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from katala_web_research.section_terms import tokens


def build(root):
    path = root / "e5/chunks.tmp"
    intents = dict(map(json.loads, (root / "neural/accepted.jsonl").read_text().splitlines()))
    with (
        closing(sqlite3.connect((root / "katala.db").resolve().as_uri() + "?mode=ro", uri=True)) as db,
        closing(sqlite3.connect(path)) as out,
        out,
    ):
        out.executescript(
            "DROP TABLE IF EXISTS docs; DROP TABLE IF EXISTS postings; CREATE TABLE docs(id INTEGER PRIMARY KEY,url,title); CREATE TABLE postings(host,term,n,ids,PRIMARY KEY(host,term)) WITHOUT ROWID;"
        )
        groups = defaultdict(list)
        for i, (u, t) in enumerate(db.execute("select url,title from pages order by url")):
            groups[urlsplit(u).netloc].append((i, u, t))
            out.execute("insert into docs values(?,?,?)", (i, u, t))
        for host, entries in groups.items():
            postings = defaultdict(lambda: array("I"))
            for i, u, t in entries:
                s = db.execute("select content from pages where url=?", (u,)).fetchone()[0] or ""
                if len(s) > 4095 * 640:
                    raise ValueError("Section overflow")
                for j in range(0, len(s), 640):
                    n = 1 + j // 640
                    for term in tokens(s[j : j + 720]):
                        a = postings[term]
                        if len(a) <= 420:
                            a.append((i << 14) + (n << 2) + int(j == 0))
                for term in tokens(t + " " + u.rstrip("/").split("/")[-1] + " " + intents.get(u, "")):
                    a = postings[term]
                    if len(a) <= 420:
                        a.append((i << 14) + 3)
            out.executemany(
                "INSERT INTO postings VALUES(?,?,?,?)",
                ((host, w, len(a), a.tobytes()) for w, a in postings.items() if len(a) <= 420),
            )
            print(host, len(entries), flush=True)
    path.replace(root / "e5/chunks.sqlite")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
