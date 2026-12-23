"""Import an offline mirror of the official Japanese Rust By Example book."""

import argparse
import re
from contextlib import closing
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

from katala_web_research.archive import Archive
from katala_web_research.models import PageSnapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    count = 0
    if not args.archive.is_file():
        parser.error("Pass the existing primary archive path")
    with closing(Archive(args.archive.with_name(args.archive.name + ".examples"))) as db:
        for p in sorted(args.directory.rglob("*.html")):
            slug = p.relative_to(args.directory).as_posix()
            if not re.fullmatch(r"[a-zA-Z0-9_/-]+\.html", slug) or p.is_symlink():
                continue
            html = p.read_text(encoding="utf-8")
            title = re.search(r"<title>(.*?) - Rust By Example</title>", html)
            body = re.search(r"<main>(.*?)</main>", html, re.S)
            if not title or not body:
                continue
            content = unescape(re.sub(r"<[^>]*>", "", body[1])).strip()
            url = "https://doc.rust-lang.org/rust-by-example/ja/" + slug
            db.upsert_page(
                PageSnapshot(
                    url,
                    unescape(title[1]),
                    content,
                    "rust-by-example",
                    datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat(),
                    200,
                    "text/html",
                )
            )
            count += 1
    print(count)


if __name__ == "__main__":
    main()
