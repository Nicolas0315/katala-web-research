"""Build an offline index beside an existing archive from paired Rust By Example trees."""

import argparse
import html
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from katala_web_research import bilingual_sections as sections
from katala_web_research import examples, parallel_terms


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("english", "japanese", "archive"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--reference", type=Path, help="Optional rustup html/reference tree")
    parser.add_argument("--supplement", action="store_true", help="Also include rustc and Nomicon from --rust-html")
    parser.add_argument("--rust-html", type=Path, help="Optional rustup HTML root for rustdoc and embedded-book")
    args = parser.parse_args()
    archive = args.archive.resolve()
    glossary = parallel_terms.load(archive.with_name(archive.name + ".parallel.json"))
    dest = archive.with_name(archive.name + ".sections")
    dest.touch(exist_ok=False)
    try:
        with closing(sqlite3.connect(dest)) as db, db:
            sections.initialize(db)
            for family, dbfile, prefix in [
                ("library", archive, "std/"),
                ("reference", archive.with_name(archive.name + ".examples"), "reference/"),
            ]:
                with closing(sqlite3.connect(dbfile.as_uri() + "?mode=ro", uri=True)) as source:
                    for url, title, body in source.execute(
                        "SELECT url,title,content FROM pages WHERE url LIKE ? ORDER BY url",
                        (examples.ROOT + prefix + "%",),
                    ):
                        if body and title and not body.startswith("Redirecting to"):
                            sections.add(db, family, title, url, body[:2400], glossary)
            for ja in sorted(args.japanese.rglob("*.html")):
                name = ja.relative_to(args.japanese)
                en = args.english / name
                if (
                    not en.is_file()
                    or ja.is_symlink()
                    or en.is_symlink()
                    or not re.fullmatch("[a-zA-Z0-9_/-]+[.]html", name.as_posix())
                ):
                    continue
                heading = name.stem
                for tag, left, right in parallel_terms.align(
                    en.read_text(encoding="utf8"), ja.read_text(encoding="utf8")
                ):
                    if tag != "p":
                        heading = right + " / " + left
                    else:
                        sections.add(
                            db, "lesson", heading, examples.PREFIX + name.as_posix(), right + " / " + left, glossary
                        )
            if args.reference:
                for file in sorted(args.reference.rglob("*.html")):
                    name = file.relative_to(args.reference).as_posix()
                    if file.is_symlink() or "/" not in name or not re.fullmatch("[a-zA-Z0-9_/-]+[.]html", name):
                        continue
                    url = examples.ROOT + "reference/" + name
                    if db.execute("SELECT 1 FROM reference WHERE url=?", (url,)).fetchone():
                        continue
                    raw = file.read_text(encoding="utf8")
                    main = re.search(r"<main[^>]*>(.*?)</main>", raw, re.S)
                    title = re.search("<title>(.*?)</title>", raw)
                    if main and title:
                        body = " ".join(html.unescape(re.sub("<[^>]*>", " ", main[1])).split())
                        if len(body) >= 150:
                            sections.add(db, "reference", html.unescape(title[1]), url, body[:2400], glossary)
            if args.rust_html:
                groups = ("rustdoc", "embedded-book") + (("rustc", "nomicon") if args.supplement else ())
                for group in groups:
                    base = args.rust_html / group
                    if not base.is_dir() or base.is_symlink():
                        raise ValueError("Missing rustup documentation tree")
                    for file in sorted(base.rglob("*.html")):
                        name = file.relative_to(args.rust_html).as_posix()
                        if (
                            file.is_symlink()
                            or not re.fullmatch("[a-zA-Z0-9_/-]+[.]html", name)
                            or file.stem in {"index", "print", "404", "toc", "deprecated-features", "unstable-features"}
                        ):
                            continue
                        raw = file.read_text(encoding="utf8")
                        main = re.search(r"<main[^>]*>(.*?)</main>", raw, re.S)
                        title = re.search("<title>(.*?)</title>", raw)
                        if main and title:
                            body = " ".join(html.unescape(re.sub("<[^>]+>", " ", main[1])).split())
                            if len(body) >= 150:
                                sections.add(
                                    db, "lesson", html.unescape(title[1]), examples.ROOT + name, body[:2400], glossary
                                )
            for family, sql in (
                ("lesson", "SELECT count(*),count(distinct url) FROM lesson"),
                ("reference", "SELECT count(*),count(distinct url) FROM reference"),
                ("library", "SELECT count(*),count(distinct url) FROM library"),
            ):
                count = db.execute(sql).fetchone()
                if not count[0]:
                    raise ValueError(f"Empty {family}")
                print(family, count)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    main()
