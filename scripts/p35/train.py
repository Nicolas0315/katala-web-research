"""Train local LambdaMART stages from previously released Japanese search evaluations."""

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from cross_encoder import CrossEncoder
from encoding import Encoder
from indexing import checksum, paired
from learning import canonical, fit, fit_projection, fold, held_out, labels
from pipeline import STAGES, WIDTH, augment, cross_scores, heads, prioritize
from ranking import Index, Request


def examples(index, rows):
    by_url = {canonical(u): i for i, u in enumerate(index.urls)}
    items = []
    queries = set()
    for row in rows:
        query = row["query"].strip()
        if (
            row["kind"] != "intent"
            or row["topic"] not in {"Docker", "NumPy", "Linux", "Rust", "MDN"}
            or canonical(row["gold"][0]) not in by_url
        ):
            continue
        if query in queries:
            raise ValueError("Duplicate training question")
        queries.add(query)
        host = urlsplit(row["gold"][0]).hostname
        gold = {by_url[canonical(u)] for u in row["gold"] if canonical(u) in by_url}
        items.append((Request(query, host), gold, fold(canonical(row["gold"][0]))))
    if not items:
        raise ValueError("No applicable examples")
    return zip(*items, strict=True)


def mine_stages(pools, golds, folds):
    kept = held_out(pools, golds, folds, "pool", 64)
    top = held_out(kept, golds, folds, "short", 16)
    return kept, top


def train(args):
    if args.screen:
        from compact_cross import SCREEN

        if args.k > SCREEN:
            raise ValueError("Final pair count exceeds the number of screened pairs")
    root = args.root
    index = Index.load(root, args.encoder.name)
    requests, golds, folds = examples(index, json.loads(args.training.read_text()))
    encoder = Encoder(args.encoder)
    embeddings = [
        e for i in range(0, len(requests), 4) for e in encoder.queries([r.query for r in requests[i : i + 4]])
    ]
    del encoder
    pools = [index.retrieve(r, e) for r, e in zip(requests, embeddings, strict=True)]
    kept, top = mine_stages(pools, golds, folds)
    groups = heads(top, WIDTH)
    print(
        "mining",
        len(requests),
        [sum(t.any() for t in labels(x, golds)) for x in (pools, kept, top, groups)],
        flush=True,
    )
    model = CrossEncoder(args.cross)
    documents = [paired(row) for row in index.rows]
    outputs = [
        cross_scores(model, requests[i : i + 4], groups[i : i + 4], documents, args.limit)
        for i in range(0, len(groups), 4)
    ]
    logits, hidden = (np.concatenate(arrays) for arrays in zip(*outputs, strict=True))
    ordered, indices, hints = prioritize(requests, groups, index.rows)
    scores = np.stack([g.x[:, -5] for g in groups])
    weights = fit_projection(hidden, logits, scores, hints, np.stack(labels(groups, golds)))
    np.save(root / "projection.npy", weights)
    files = {"projection": checksum(root / "projection.npy")}
    paired_groups = augment(heads(ordered, args.k), np.take_along_axis(logits, indices[:, : args.k], axis=1))
    for stage, data in zip(STAGES, [pools, kept, paired_groups], strict=True):
        fitted = fit(data, golds, stage)
        path = root / (stage + ".txt")
        fitted.save_model(str(path))
        files[stage] = checksum(path)
    spec = dict(
        index=checksum(root / "index.json"),
        models=files,
        training=checksum(args.training),
        count=len(requests),
        k=args.k,
        limit=args.limit,
        cross=args.cross.name,
    )
    if (root / "purposes.npz").is_file():
        from purpose_vectors import Purposes

        Purposes(root, index)
        spec["purposes"] = checksum(root / "purposes.npz")
    if args.screen:
        from finetune import fit_screen

        spec["screen"] = fit_screen(
            args.screen, root, index.rows, requests, ordered, golds, np.take_along_axis(hints, indices, axis=1)
        )
    (root / "ranking.json").write_text(json.dumps(spec, indent=2))


if __name__ == "__main__":
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    p = argparse.ArgumentParser()
    for name in ("root", "encoder", "cross", "training"):
        p.add_argument(name, type=Path)
    p.add_argument("--k", type=int, default=3, choices=range(2, WIDTH + 1))
    p.add_argument("--limit", type=int, default=140, choices=range(96, 257), metavar="TOKENS")
    p.add_argument("--screen", type=Path, help="Optional local mMARCO MiniLM directory")
    train(p.parse_args())
