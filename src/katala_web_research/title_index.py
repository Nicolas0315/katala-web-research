"""Build an optional local title posting index outside the request path."""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from .archive import Archive
from .section_terms import generation


def build(archive: Path, destination: Path) -> None:
    with TemporaryDirectory(dir=destination.parent) as tmp:
        staging = Path(tmp) / "index"
        _build(archive, staging)
        os.link(staging, destination)


def _pending(archive: Path) -> bool:
    try:
        return Path(str(archive) + "-wal").stat().st_size > 0
    except FileNotFoundError:
        return False


def _build(archive: Path, destination: Path) -> None:
    from .japanese import PRODUCTS, _postings

    archive = archive.resolve()
    if _pending(archive):
        raise ValueError("Use a closed archive snapshot")
    key = generation(archive)
    destination.touch(exist_ok=False)
    with closing(Archive(archive, read_only=True)) as db, closing(sqlite3.connect(destination)) as index:
        index.execute("CREATE TABLE terms(prefix TEXT,k TEXT,ids TEXT,PRIMARY KEY(prefix,k)) WITHOUT ROWID")
        index.execute("CREATE TABLE docs(id INTEGER PRIMARY KEY,url TEXT,title TEXT)")
        index.execute("CREATE TABLE version(value TEXT)")
        offset = 1
        for prefix in sorted({"https://" + s for s in PRODUCTS.values()}):
            rows = tuple(
                (u, t)
                for u, t in db.conn.execute(
                    "SELECT url,title FROM pages WHERE url>=? AND url<? ORDER BY url", (prefix, prefix[:-1] + "0")
                )
            )
            index.executemany("INSERT INTO docs VALUES(?,?,?)", ((i, u, t) for i, (u, t) in enumerate(rows, offset)))
            index.executemany(
                "INSERT INTO terms VALUES(?,?,?)",
                ((prefix, k, json.dumps([offset + i for i in ids])) for k, ids in _postings(prefix, rows).items()),
            )
            offset += len(rows)
        if _pending(archive) or generation(archive) != key:
            raise ValueError("Archive changed")
        index.execute("INSERT INTO version VALUES(?)", (json.dumps(key),))
        index.commit()


def lookup(db: Archive, prefix: str, keys: set[str]) -> list[tuple[str, str]] | None:
    archive = db.path.resolve()
    path = archive.with_name(archive.name + ".titles")
    if db.conn.in_transaction or not path.is_file() or _pending(archive):
        return None
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as index:
            if index.execute("SELECT value FROM version").fetchone() != (json.dumps(generation(archive)),):
                return None
            return list(
                index.execute(
                    """SELECT url,title FROM docs WHERE id IN (
                SELECT j.value FROM terms t,json_each(t.ids) j
                WHERE t.prefix=? AND t.k IN (SELECT value FROM json_each(?))) ORDER BY id""",
                    (prefix, json.dumps(sorted(keys))),
                )
            )
    except (sqlite3.Error, OSError):
        return None


if __name__ == "__main__":
    import sys

    source = Path(sys.argv[1]).resolve()
    build(source, source.with_name(source.name + ".titles"))
