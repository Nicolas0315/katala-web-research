"""Build a separate paragraph snapshot from official local rustup HTML."""

import html
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from katala_web_research import bilingual_sections as sections
from katala_web_research import examples, parallel_terms


def chunks(raw):
    main = re.search(r"<main[^>]*>(.*?)</main>", raw, re.S)
    if not main:
        return
    heading = ""
    group = ""
    for tag, text in re.findall(r"<(h[1-6]|p|li|pre|dt|dd)\b[^>]*>(.*?)</\1>", main[1], re.S):
        text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())
        if not text:
            continue
        if tag.startswith("h") or len(text) + len(group) >= 600:
            if group:
                yield heading, group
            group = ""
        if tag.startswith("h"):
            heading = text[:150]
            continue
        while len(text) > 599:
            cut = max(text.rfind(" ", 300, 599), text.rfind("。", 300, 599)) + 1 or 599
            yield heading, text[:cut]
            text = text[cut:]
        group = (group + " " + text).strip()
    if group:
        yield heading, group


def build(source, root, dest, *, supplemental=False):
    glossary = parallel_terms.load(source.with_suffix(".parallel.json"))
    dest.touch(exist_ok=False)
    try:
        with (
            closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(dest)) as db,
            db,
        ):
            if (
                supplemental
                and src.execute(
                    "SELECT 1 FROM lesson WHERE url LIKE 'https://doc.rust-lang.org/cargo/%' "
                    "OR url LIKE 'https://doc.rust-lang.org/edition-guide/%' "
                    "OR url LIKE 'https://doc.rust-lang.org/style-guide/%' LIMIT 1"
                ).fetchone()
            ):
                raise ValueError("Supplemental manuals already indexed")
            src.backup(db)
            groups = (
                ("cargo", "edition-guide", "style-guide")
                if supplemental
                else ("rustc", "nomicon", "rustdoc", "embedded-book", "reference", "book", "rust-by-example/ja")
            )
            for kind in groups:
                family = "reference" if kind == "reference" else "lesson"
                base = root / kind
                if not base.is_dir() or base.is_symlink():
                    raise ValueError(kind)
                pages = count = 0
                for path in sorted(base.rglob("*.html")):
                    name = path.relative_to(root).as_posix()
                    if (
                        path.is_symlink()
                        or not re.fullmatch("[a-zA-Z0-9_/-]+[.]html", name)
                        or path.stem in ("print", "404", "toc", "index")
                        or re.search(
                            "/(?:first-edition|second-edition|2018-edition|2015-edition|ch00-00-introduction)/", name
                        )
                    ):
                        continue
                    raw = path.read_text(encoding="utf8")
                    title = re.search("<title>(.*?)</title>", raw)
                    if not title:
                        continue
                    added = False
                    for heading, text in chunks(raw):
                        if len(text) < 35:
                            continue
                        sections.add(
                            db, family, html.unescape(title[1]) + " " + heading, examples.ROOT + name, text, glossary
                        )
                        count += 1
                        added = True
                    pages += int(added)
                print(kind, pages, count, flush=True)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--supplemental", action="store_true")
    build(**vars(parser.parse_args()))
