"""Add stable proc_macro items, Reference chapters and English RBE title pairs."""

import argparse
import re
from contextlib import closing
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

from katala_web_research.archive import Archive
from katala_web_research.examples import PREFIX
from katala_web_research.models import PageSnapshot


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("docs", type=Path)
    p.add_argument("english", type=Path)
    p.add_argument("archive", type=Path)
    a = p.parse_args()
    path = a.archive.with_name(a.archive.name + ".examples")
    if not path.is_file() or not a.archive.is_file():
        p.error("Import Japanese examples first")
    pairs = []
    pages = []
    with closing(Archive(path)) as db:
        for url, title in db.conn.execute("select url,title from pages where url like ?", (PREFIX + "%",)):
            slug = url[len(PREFIX) :]
            if not re.fullmatch(r"[A-Za-z0-9_/-]+\.html", slug):
                continue
            f = a.english / slug
            if not f.is_file() or f.is_symlink():
                continue
            m = re.search("<title>(.*?) - Rust By Example</title>", f.read_text(encoding="utf8"))
            if m and re.search("[一-龥ァ-ヶ]", title):
                pairs.append((url, unescape(m[1]), title))
        for f in sorted(a.docs.glob("*/*.html")):
            slug = f.relative_to(a.docs).as_posix()
            if (
                not re.fullmatch(
                    r"(?:reference/[a-z_-]+|proc_macro/(?:struct|enum|fn|trait)\.[a-zA-Z0-9_]+)\.html", slug
                )
                or f.is_symlink()
            ):
                continue
            html = f.read_text(encoding="utf8")
            title = re.search("<title>(.*?) - (?:The Rust Reference|Rust)</title>", html)
            body = re.search("<main>(.*?)</main>", html, re.S)
            if not title or not body:
                continue
            text = unescape(re.sub("<[^>]*>", " ", body[1]))
            text = " ".join(text.split())
            if slug.startswith("proc_macro/") and not re.search(r"Copy item path [0-9]+[.][0-9]+[.][0-9]+", text[:180]):
                continue
            if len(text) < 110:
                continue
            pages.append(
                PageSnapshot(
                    "https://doc.rust-lang.org/" + slug,
                    unescape(title[1]),
                    text,
                    "rust-" + f.parent.name,
                    datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).isoformat(),
                    200,
                    "text/html",
                )
            )
        if not pages or not pairs:
            p.error("Missing documentation or matching titles")
        for page in pages:
            db.upsert_page(page)
        with db.conn:
            db.conn.execute("CREATE TABLE IF NOT EXISTS rust_titles(url TEXT PRIMARY KEY,en TEXT,ja TEXT)")
            db.conn.execute("DELETE FROM rust_titles")
            db.conn.executemany("INSERT INTO rust_titles VALUES (?,?,?)", pairs)
        print(len(pages), len(pairs))


if __name__ == "__main__":
    main()
