"""Reject reused labels across locales and export only verified test inputs."""

import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit


def canonical(url: str) -> str:
    info = urlsplit(url)
    if info.scheme != "https" or not info.hostname:
        raise ValueError("Expected an official HTTPS URL")
    host = {"ja.react.dev": "react.dev", "doc.rust-jp.rs": "doc.rust-lang.org"}.get(info.hostname, info.hostname)
    path = re.sub(r"^/(ja|en-US|en)(?=/)", "", unquote(info.path).rstrip("/"))
    if host == "git-scm.com":
        path = path.removesuffix("/ja")
    if host == "doc.rust-lang.org":
        path = path.replace("/book-ja/", "/book/")
    if host == "docs.python.org":
        path = (
            path.replace("/library/", "/builtins/")
            if path.split("/")[-1]
            in {
                "functions.html",
                "stdtypes.html",
                "constants.html",
                "exceptions.html",
                "threadsafety.html",
                "time-complexity.html",
            }
            else path
        )
    return host + path


def validate(past: list[dict], rows: list[dict]) -> None:
    def norm(q: str) -> str:
        return re.sub(r"[_\W]+", "", unicodedata.normalize("NFKC", q).casefold())

    ids = {x.get("id") for x in past}
    seen = {norm(x["query"]) for x in past}
    known = {canonical(u) for x in past for u in x["gold"]}
    for row in rows:
        key = norm(row["query"])
        pages = {canonical(u) for u in row["gold"]}
        if not key or key in seen or not row["id"] or row["id"] in ids or not pages or pages & known:
            raise ValueError(f"Invalid or repeated case or page: {row['id']}")
        seen.add(key)
        ids.add(row["id"])
        known.update(pages)


if __name__ == "__main__":
    prior = [row for path in sys.argv[2:] for row in json.loads(Path(path).read_text(encoding="utf-8"))]
    test = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if not prior or not test:
        raise ValueError("Both historical and test sets are required")
    validate(prior, test)
    print(len(prior), len(test))
