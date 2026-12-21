"""Materialize previous training pairs with the same E5 passages used at inference."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path


def passage(desc, section):
    return desc[:56] + " " + section if section else desc


def prepare(root, source):
    import numpy as np

    from katala_web_research.dense import Encoder
    from katala_web_research.sections import SectionIndex

    directory = root / "e5"
    with np.load(directory / "index.npz", allow_pickle=False) as data:
        urls = data["urls"].tolist()
    sections = SectionIndex(directory / "sections.npz", urls)
    desc = {u.rstrip("/"): (u, s) for u, s, *_ in json.loads((directory / "purpose.json").read_text())}
    encoder = Encoder(directory, 6)
    with (
        closing(sqlite3.connect((root / "katala.db").resolve().as_uri() + "?mode=ro", uri=True)) as db,
        source.open() as rows,
    ):
        for line in rows:
            x, hits = json.loads(line)
            gold = {u.split("#")[0].rstrip("/") for u in x["gold"]}
            pos = next((u for u in sorted(gold) if u in desc), None)
            neg = next((u for h in hits if (u := h["url"].split("#")[0].rstrip("/")) not in gold and u in desc), None)
            if not pos or not neg:
                continue
            vec = encoder.encode(["query: " + x["query"]])[0]
            pair = [x["query"]]
            for key in (pos, neg):
                url, text = desc[key]
                span = sections.locate(url, vec)
                part = ""
                if span:
                    lo, hi = span
                    body = db.execute(
                        "SELECT substr(content,?,?) FROM pages WHERE url=?", (lo + 1, min(180, hi - lo), url)
                    ).fetchone()[0]
                    part = " ".join(body.split())
                pair.append(passage(text, part))
            yield pair


if __name__ == "__main__":
    for pair in prepare(*map(Path, sys.argv[1:])):
        print(json.dumps(pair, ensure_ascii=False))
