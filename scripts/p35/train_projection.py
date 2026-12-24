"""Fit a residual ridge projection on historical Japanese goals and frozen page embeddings."""

import json
import sys
from pathlib import Path

import numpy as np
from encoding import Encoder


def fit(x, y):
    if x.shape != y.shape or x.ndim != 2 or not len(x):
        raise ValueError("Expected paired embedding matrices")
    # Fit the full correction. Inference deliberately blends only 35% to retain generalization.
    gram = x.T @ x
    return np.linalg.solve(gram + 0.35 * np.eye(len(gram)), x.T @ (y - x)).astype("<f4")


def train(labels, index, model, out):
    with np.load(index, allow_pickle=False) as data:
        vectors = data["vectors"]
        pages = {}
        for i, u in enumerate(data["urls"].tolist()):
            pages.setdefault(u, []).append(i)
    labels_by_pair = {
        (r["query"], first): r
        for r in json.loads(labels.read_text())
        if (first := next((u for u in r["gold"] if u in pages), None)) is not None
    }
    pairs = list(labels_by_pair)
    if not pairs:
        raise ValueError("No indexed training pairs")
    encoder = Encoder(model)
    encoder.prepare_queries()
    queries = [q for q, _ in pairs]
    x = np.vstack([encoder.queries(queries[i : i + 4]) for i in range(0, len(queries), 4)])
    targets = []
    used = 0
    for q, pair in zip(x, pairs, strict=True):
        r = labels_by_pair[pair]
        scores = vectors @ q
        positives = [i for u in r["gold"] for i in pages.get(u, ())]
        pos = max(positives, key=scores.__getitem__)
        scores[positives] = -np.inf
        neg = int(scores.argmax())
        if not np.isfinite(scores[neg]):
            raise ValueError("No distinct negative page")
        wrong = r.get("wrong")
        if isinstance(wrong, str) and wrong in pages and wrong not in r["gold"]:
            neg = max(pages[wrong], key=scores.__getitem__)
            used += 1
        direction = vectors[pos] - vectors[neg]
        # Hinge on the cosine margin, with a bounded step for near-duplicate passages.
        step = np.clip((0.12 - q @ direction) / (direction @ direction + 1e-6), 0, 0.8)
        targets.append(q + step * direction)
    print("observed wrong leaders", used)
    y = np.stack(targets)
    w = fit(x, y)
    if w.shape != (1024, 1024) or not np.isfinite(w).all():
        raise ValueError("Unexpected projection")
    with out.open("xb") as f:
        f.write(w.tobytes())
    print("pairs", len(x), "pages", len(set(u for _, u in pairs)))


if __name__ == "__main__":
    train(*map(Path, sys.argv[1:]))
