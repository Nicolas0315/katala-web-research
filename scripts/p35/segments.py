"""Build independent evidence from archive passages and individual Japanese operations."""

import argparse
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from evidence import clean, compact
from indexing import checksum, context, grounded, lines, web_description


def excerpts(body):
    from katala_web_research.sections import split

    for lo, hi in split(body, limit=12):
        text = web_description(clean(body[lo:hi][:1400]))
        if len(text) >= 24:
            yield lo, hi, text[:535]


def localized(rows, shards):
    found = {}
    hosts = set()
    for shard in shards:
        families = {urlsplit(row["url"]).hostname for row in shard}
        if len(families) != 1 or len({row["stamp"] for row in shard}) != 1:
            raise ValueError("Mixed or empty localized shard")
        hosts.update(families)
        for record in shard:
            if record["url"] in found:
                raise ValueError("Duplicate localized operation")
            found[record["url"]] = record["intents"]
    if set(found) != {r["url"] for r in rows if urlsplit(r["url"]).hostname in hosts}:
        raise ValueError("Generated operations and archive do not match")
    return [grounded(r, found.get(r["url"], [])) for r in rows]


def collect(archive, rows, extra):
    documents = []
    chunks = []
    offsets = []
    goals = []
    with closing(sqlite3.connect(archive.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for row, translation in zip(rows, extra, strict=True):
            record = db.execute("SELECT content FROM pages WHERE url=?", (row["url"],)).fetchone()
            if record is None:
                raise ValueError("Missing source page")
            title = compact(row["title"].split(" — ")[0].split(" | MDN")[0])[:105]
            label = context(row)
            text = compact(label + " " + title)
            spans = list(excerpts(record[0]))
            if not spans:
                spans = [(0, min(535, len(record[0])), clean(record[0][:535]))]
            unique = {}
            for a, b, value in spans:
                unique.setdefault(text + " " + value, (a, b))
            chunks.extend(unique)
            offsets.extend(unique.values())
            documents.append(len(unique))
            purposes = list(dict.fromkeys(translation + row["intents"]))
            goals.append(purposes or [text])
    return documents, chunks, offsets, goals


def build(archive, root, encoder, output, shards):
    from encoding import Encoder

    if output.exists():
        raise FileExistsError(output)
    spec = json.loads((root / "index.json").read_text())
    if checksum(root / "rows.jsonl") != spec["files"]["rows.jsonl"] or spec["encoder"] != encoder.name:
        raise ValueError("Check row list and encoder")
    rows = lines(root / "rows.jsonl")
    extra = localized(rows, [lines(p) for p in shards])
    counts, chunks, offsets, goals = collect(archive, rows, extra)
    output.mkdir()
    meta = output / "texts.jsonl"
    with meta.open("w") as f:
        for r, t in zip(rows, extra, strict=True):
            print(json.dumps(dict(url=r["url"], texts=t), ensure_ascii=False), file=f)
    print("pages", len(rows), "sections", len(chunks), "purposes", sum(map(len, goals)), flush=True)
    model = Encoder(encoder)
    np.savez(
        output / "structure.npz",
        counts=np.array(counts, np.int32),
        goals=np.array(list(map(len, goals)), np.int32),
        offsets=np.array(offsets, dtype=np.int32),
    )
    for name, items, width in (("purpose", [v for group in goals for v in group], 72), ("body", chunks, 138)):
        unique = list(dict.fromkeys(items))
        lookup = {k: i for i, k in enumerate(unique)}
        vectors = model.batches(unique, width, 32).astype(np.float16)
        np.save(output / (name + ".npy"), vectors[[lookup[q] for q in items]])
        print(name, len(unique), vectors.shape, flush=True)
        del vectors
    manifest = dict(
        version=1,
        index=checksum(root / "index.json"),
        archive=checksum(archive),
        files={p.name: checksum(p) for p in sorted(output.iterdir())},
    )
    (output / "segments.json").write_text(json.dumps(manifest, indent=2) + "\n")


def collapse(scores, starts):
    """Each page has at least one contiguous passage. Reduce inside each request."""
    if (
        scores.ndim != 2
        or starts.ndim != 1
        or not len(starts)
        or starts[0] != 0
        or starts[-1] >= scores.shape[1]
        or np.any(starts[1:] <= starts[:-1])
    ):
        raise ValueError("Invalid passage boundaries")
    return np.maximum.reduceat(scores, starts, axis=1)


class SegmentIndex:
    def __init__(self, root, index, entries=None):
        import mlx.core as mx
        from signals import Overlap

        directory = root / "segments"
        spec = json.loads((directory / "segments.json").read_text())
        names = {"body.npy", "purpose.npy", "structure.npz", "texts.jsonl"}
        if spec["version"] == 2:
            names.update(("profile.npy", "profile.jsonl"))
        if (
            spec["version"] not in (1, 2)
            or spec["index"] != checksum(root / "index.json")
            or set(spec["files"]) != names
            or any(checksum(directory / key) != spec["files"][key] for key in names)
            or spec["archive"] != checksum(root.parent / "katala.db")
        ):
            raise ValueError("Invalid section index")
        count = len(index.rows)
        records = lines(directory / "texts.jsonl")
        if [r["url"] for r in records] != index.urls:
            raise ValueError("Invalid localized text order")
        self.texts = [r["texts"] for r in records]
        self.profile = None
        if spec["version"] == 2:
            profiles = lines(directory / "profile.jsonl")
            if [r["url"] for r in profiles] != index.urls:
                raise ValueError("Invalid profile order")
            self.profile = np.load(directory / "profile.npy", allow_pickle=False)
            self.texts = [r["notes"] + t for r, t in zip(profiles, self.texts, strict=True)]
        if entries is not None:
            if self.profile is None or [r["url"] for r in entries] != index.urls:
                raise ValueError("Expected profiles for each operation view")
            self.texts = [r["notes"] + t for r, t in zip(entries, self.texts, strict=True)]
        self.words = {}
        for host, shard in index.shards.items():
            self.words[host] = Overlap([" ".join(self.texts[i]) for i in shard.indices])
        with np.load(directory / "structure.npz", allow_pickle=False) as archive:
            sizes = [archive["goals"], archive["counts"]]
            offsets = archive["offsets"]
        if any(s.shape != (count,) or s.dtype != np.int32 or np.any(s <= 0) for s in sizes):
            raise ValueError("Invalid passage counts")
        if (
            offsets.shape != (int(sizes[1].sum()), 2)
            or (offsets[:, 0] < 0).any()
            or (offsets[:, 0] > offsets[:, 1]).any()
        ):
            raise ValueError("Invalid source offsets")
        self.width = next(iter(index.shards.values())).vectors[0].shape[1]
        self.starts = []
        self.mx = mx
        arrays = []
        for name, size in zip(("purpose", "body"), sizes, strict=True):
            matrix = np.load(directory / (name + ".npy"), allow_pickle=False)
            if (
                matrix.dtype != np.float16
                or matrix.shape != (int(size.sum()), self.width)
                or not np.isfinite(matrix).all()
            ):
                raise ValueError("Invalid passage matrix")
            arrays.append(matrix)
            self.starts.append(np.cumsum(np.r_[0, size[:-1]]))
        self.n = len(arrays[0])
        self.end = self.n + len(arrays[1])
        if self.profile is not None:
            m = self.profile
            if (
                m.dtype != np.float16
                or m.shape != (count, self.width)
                or not np.isfinite(m).all()
                or (np.linalg.norm(m.astype(np.float32), axis=1) < 0.99).any()
            ):
                raise ValueError("Invalid profile matrix")
            arrays.append(m)
        if entries is not None:
            from operation_views import check

            for key in ("action", "detail"):
                m = np.load(root / "expanded" / (key + ".npy"), allow_pickle=False)
                check(m, count, self.width)
                arrays.append(m)
        self.matrix = mx.array(np.vstack(arrays))
        mx.eval(self.matrix)

    def scan(self, vectors):
        if not 1 <= len(vectors) <= 4:
            raise ValueError("Expected up to four requests")
        # Use a fixed shape even for the final partial batch.
        padded = np.zeros((4, self.width), np.float16)
        padded[: len(vectors)] = vectors
        scores = np.asarray((self.matrix @ self.mx.array(padded).T).T.astype(self.mx.float32))[: len(vectors)]
        a = collapse(scores[:, : self.n], self.starts[0])
        b = collapse(scores[:, self.n : self.end], self.starts[1])
        if self.profile is not None:
            from operation_views import separate

            return list(zip(a, b, *separate(scores[:, self.end :], len(self.profile)), strict=True))
        return list(zip(a, b, strict=True))


if __name__ == "__main__":
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    parser = argparse.ArgumentParser()
    for key in ("archive", "root", "encoder", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--localized", nargs="+", type=Path, default=[])
    args = parser.parse_args()
    build(args.archive, args.root, args.encoder, args.output, args.localized)
