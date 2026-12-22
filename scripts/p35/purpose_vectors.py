"""Create a supplementary local embedding from two descriptions grounded in one source."""

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from encoding import Encoder
from indexing import VIEW_PLANS, checksum, grounded, lines


def localized(rows, shards):
    indices = {row["url"]: i for i, row in enumerate(rows)}
    if len(indices) != len(rows):
        raise ValueError("Duplicate index URL")
    chosen = {}
    for source, generated in shards:
        by_url = {r["url"]: r for r in source}
        answers = {r["url"]: r for r in generated}
        hosts = {urlsplit(url).hostname for url in by_url}
        if len(hosts) != 1 or not hosts.issubset(VIEW_PLANS):
            raise ValueError("Choose one supported product per shard")
        urls = {url for url in indices if urlsplit(url).hostname in hosts}
        if (
            len(by_url) != len(source)
            or len(answers) != len(generated)
            or set(answers) != urls
            or set(by_url) != urls
            or len({a["stamp"] for a in generated}) != 1
        ):
            raise ValueError("Descriptions must cover each source exactly once")
        for u, row in by_url.items():
            idx = indices[u]
            if idx in chosen:
                raise ValueError("Repeated product")
            goals = grounded(row, answers[u]["intents"])
            chosen[idx] = goals[:2] or rows[idx]["intents"][:2]
    return {i: chosen[i] for i in sorted(chosen) if chosen[i]}


def build(root, encoder, shards):
    index = json.loads((root / "index.json").read_text())
    if index["encoder"] != encoder.name or checksum(root / "rows.jsonl") != index["files"]["rows.jsonl"]:
        raise ValueError("Wrong embedding model or document list")
    rows = lines(root / "rows.jsonl")
    goals = localized(rows, shards)
    if not goals:
        raise ValueError("No additional descriptions")
    target = root / "purposes.npz"
    if target.exists():
        raise FileExistsError(target)
    m = Encoder(encoder)
    # Product manuals benefit from retaining the feature name and section lead.
    # Keep the localized purpose separate for kernel terminology and Rust types.
    docs = {r["url"]: r for shard, _ in shards for r in shard}
    pairs = []
    for i, goals0 in goals.items():
        row = docs[rows[i]["url"]]
        desc = "。".join(goals0)
        if urlsplit(row["url"]).hostname == "docs.docker.com":
            text = row["title"] + " " + desc + " " + row["summary"][:165]
            pairs.append((text, text))
        else:
            pairs.append((goals0[0], desc))
    items = list(dict.fromkeys(t for pair in pairs for t in pair))
    vectors = dict(zip(items, m.batches(items, 130, 32), strict=True))
    a = np.stack([vectors[x] for x, _ in pairs])
    b = np.stack([vectors[y] for _, y in pairs])
    np.savez(
        target,
        indices=np.array(list(goals), dtype=np.int32),
        vectors=(a + b) * 0.5,
        origin=np.array(checksum(root / "index.json")),
    )
    print("supplemental vectors", len(goals))


class Purposes:
    def __init__(self, root, index):
        with np.load(root / "purposes.npz", allow_pickle=False) as f:
            ids, v = f["indices"], f["vectors"]
            if (
                str(f["origin"]) != checksum(root / "index.json")
                or ids.ndim != 1
                or ids.dtype != np.int32
                or len(ids) == 0
                or ids[0] < 0
                or ids[-1] >= len(index.rows)
                or np.any(ids[1:] <= ids[:-1])
                or v.shape != (len(ids), next(iter(index.shards.values())).vectors[0].shape[1])
                or v.dtype != np.float32
                or not np.isfinite(v).all()
                or not np.any(v, axis=1).all()
                or (np.linalg.norm(v, axis=1) > 1.001).any()
            ):
                raise ValueError("Invalid purpose vectors")
        self.lookup = {int(j): row for j, row in zip(ids, v, strict=True)}
        self.domains = {i: urlsplit(index.rows[i]["url"]).hostname for i in self.lookup}

    def compare(self, ids, query):
        keys = [j for j in ids if j in self.lookup]
        if not keys:
            return {}
        scores = np.stack([self.lookup[j] for j in keys]) @ query
        # Relative to the group, so a missing description contributes no evidence.
        scale = 16.0 if self.domains[keys[0]] in {"docs.docker.com", "doc.rust-lang.org"} else 24.0
        return dict(zip(keys, scale * (scores - scores.mean()), strict=True))

    def preliminary(self, scores):
        # Similar Rust type names can hide the distinction between the creator
        # and the returned value. Keep both in play until source re-ranking.
        if scores and self.domains[next(iter(scores))] == "doc.rust-lang.org":
            return {k: 0.5 * v for k, v in scores.items()}
        return scores


if __name__ == "__main__":
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("encoder", type=Path)
    p.add_argument("--product", action="append", nargs=2, type=Path, required=True)
    args = p.parse_args()
    build(args.root, args.encoder, [(lines(s), lines(g)) for s, g in args.product])
