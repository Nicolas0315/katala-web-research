"""Build one contextual vector per article. Use only local, trusted archive data."""

import argparse
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from evidence import clean, compact
from indexing import checksum, context, grounded, lines, web_description
from reference import WEB, receiver

MANUALS = {"docs.kernel.org", "docs.docker.com"}


def family(url):
    host = urlsplit(url).hostname
    if host in MANUALS:
        return host
    if url.startswith(WEB) and url[len(WEB) :].count("/") == 1:
        return "member"
    return None


def source(archive, rows, host):
    table = {r["url"]: r for r in rows}
    with closing(sqlite3.connect(archive.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for r in rows:
            url = r["url"]
            if family(url) != host:
                continue
            title = r["title"]
            if host == "member":
                title = title.replace(" | MDN", "")
                details = web_description(clean(r["summary"]))[:485]
                if url.rsplit("/", 1)[0] in table:
                    details += "\n対象の概要  " + web_description(clean(table[url.rsplit("/", 1)[0]]["summary"]))[:152]
            else:
                text = clean(db.execute("SELECT content FROM pages WHERE url=?", (url,)).fetchone()[0])
                text = re.sub(r"(?:\|[ \-:\|]+|\+[-+]{4,}|={5,}|¶|[#]{2,})", " ", text)
                text = re.sub(r"\.{2} (?:See scripts/|scripts/|[a-z-]+::).*?(?:\.{2}|\b[A-Z])", " ", text)
                details = compact(text)[:1000]
            yield dict(url=url, path=r["path"], title=title, summary=details)


def aligned(rows, shards):
    """Incremental shards may split a host. Together they must cover every selected family once."""
    result = {}
    covered = set()
    for shard in shards:
        groups = {family(r["url"]) for r in shard}
        if len(groups) != 1 or None in groups or len({r["stamp"] for r in shard}) != 1:
            raise ValueError("Invalid profile source")
        covered.update(groups)
        for record in shard:
            url = record["url"]
            if url in result:
                raise ValueError("Duplicate profile")
            result[url] = record["intents"]
    if set(result) != {r["url"] for r in rows if family(r["url"]) in covered}:
        raise ValueError("Incomplete profile coverage")
    return result


def profile_text(row, texts, table, notes):
    host = urlsplit(row["url"]).hostname
    scope = context(row)
    title = row["title"].split(" — ")[0].split(" | MDN")[0]
    summary = web_description(clean(row["summary"]))
    terms = "。".join(texts)
    goals = "。".join(row["intents"])
    detail = "。".join(notes)
    if host == "developer.mozilla.org":
        obj = receiver(row["url"], table)
        return compact(" ".join([detail, goals[:95], obj[:105], title, summary[:193]]))
    if host == "doc.rust-lang.org":
        return compact(" ".join([scope, terms, row.get("method", "")[:144], title, summary[:170]]))
    if host == "numpy.org":
        return compact(" ".join([scope, terms, goals[:70], title, summary[:135]]))
    return compact(" ".join([detail, goals, terms])) or title


def build(root, encoder, paths):
    from encoding import Encoder

    folder = root / "segments"
    spec = json.loads((folder / "segments.json").read_text())
    if (
        spec["index"] != checksum(root / "index.json")
        or json.loads((root / "index.json").read_text())["encoder"] != encoder.name
        or spec["files"]["texts.jsonl"] != checksum(folder / "texts.jsonl")
    ):
        raise ValueError("Mismatched base index")
    rows = lines(root / "rows.jsonl")
    docs = lines(folder / "texts.jsonl")
    table = {r["url"]: r for r in rows}
    if [r["url"] for r in docs] != list(table):
        raise ValueError("Profiles require aligned documents")
    supplements = aligned(rows, [lines(path) for path in paths])
    items = []
    for row, record in zip(rows, docs, strict=True):
        notes = grounded(row, supplements.get(row["url"], []))
        items.append(dict(url=row["url"], text=profile_text(row, record["texts"], table, notes), notes=notes))
    model = Encoder(encoder)
    matrix = np.zeros((len(rows), 1024), np.float16)
    for host in sorted({urlsplit(r["url"]).hostname for r in rows}):
        ix = [i for i, r in enumerate(rows) if urlsplit(r["url"]).hostname == host]
        texts = [items[j]["text"] for j in ix]
        unique = list(dict.fromkeys(texts))
        positions = {t: i for i, t in enumerate(unique)}
        vec = model.batches(unique, 128, 32)
        matrix[ix] = vec[[positions[t] for t in texts]]
        print(host, len(ix), len(unique), flush=True)
    with (folder / "profile.jsonl").open("x") as f:
        for record in items:
            print(json.dumps(record, ensure_ascii=False), file=f)
    with (folder / "profile.npy").open("xb") as f:
        np.save(f, matrix)
    for name in ("profile.jsonl", "profile.npy"):
        spec["files"][name] = checksum(folder / name)
    spec["version"] = 2
    (folder / "segments.json").write_text(json.dumps(spec, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    commands = p.add_subparsers(dest="task", required=True)
    data = commands.add_parser("source")
    data.add_argument("host", choices=sorted(MANUALS | {"member"}))
    data.add_argument("output", type=Path)
    encode = commands.add_parser("vectors")
    encode.add_argument("encoder", type=Path)
    encode.add_argument("files", type=Path, nargs="*")
    args = p.parse_args()
    if args.task == "source":
        with args.output.open("x") as f:
            for item in source(args.root.parent / "katala.db", lines(args.root / "rows.jsonl"), args.host):
                print(json.dumps(item, ensure_ascii=False), file=f)
    else:
        build(args.root, args.encoder, args.files)
