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
    pairs = list(
        dict.fromkeys((x["query"], x["gold"][0]) for x in json.loads(labels.read_text()) if x["gold"][0] in pages)
    )
    encoder = Encoder(model)
    encoder.prepare_queries()
    queries = [q for q, _ in pairs]
    x = np.vstack([encoder.queries(queries[i : i + 4]) for i in range(0, len(queries), 4)])
    y = np.stack([v[np.argmax(v @ q)] for q, (_, u) in zip(x, pairs, strict=True) for v in [vectors[pages[u]]]])
    w = fit(x, y)
    if w.shape != (1024, 1024) or not np.isfinite(w).all():
        raise ValueError("Unexpected projection")
    with out.open("xb") as f:
        f.write(w.tobytes())
    print("pairs", len(x), "pages", len(set(u for _, u in pairs)))


if __name__ == "__main__":
    train(*map(Path, sys.argv[1:]))
