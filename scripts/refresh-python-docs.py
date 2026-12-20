"""Copy an archive, resolve Python stubs, emit RustXNG updates for a staging index."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from katala_web_research.redirects import resolve


def refresh(source: Path, destination: Path) -> None:
    changes = []
    stubs = "You should have been redirected.%"
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
        destination.touch(exist_ok=False)
        with closing(sqlite3.connect(destination)) as db, db:
            src.backup(db)
            rows = db.execute(
                "SELECT id,url FROM pages WHERE url LIKE 'https://docs.python.org/%' AND content LIKE ?", (stubs,)
            ).fetchall()
            for page_id, url in rows:
                page = resolve(url)
                if page.url == url or len(page.content) < 100:
                    raise ValueError(f"Unresolved stub {url}")
                changes.append([url, "", "", ""])
                duplicate = db.execute("SELECT content FROM pages WHERE url=?", (page.url,)).fetchone()
                if duplicate:
                    if not duplicate[0] or duplicate[0].startswith(stubs[:-1]):
                        raise ValueError(f"Invalid existing destination {page.url}")
                    db.execute("DELETE FROM pages WHERE id=?", (page_id,))
                    continue
                db.execute(
                    "UPDATE pages SET url=?,title=?,content=?,fetched_at=?,status_code=200,content_type='text/html' "
                    "WHERE id=?",
                    (page.url, page.title, page.content, page.fetched_at, page_id),
                )
                changes.append([page.url, page.title, page.content, "ja" if "/ja/" in page.url else "en"])
            db.execute("INSERT INTO pages_fts(pages_fts,rank) VALUES('integrity-check',1)")
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("Invalid database")
    for change in changes:
        print(json.dumps(change, ensure_ascii=False))


if __name__ == "__main__":
    refresh(Path(sys.argv[1]), Path(sys.argv[2]))
