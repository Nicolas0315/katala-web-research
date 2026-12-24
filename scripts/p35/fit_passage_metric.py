"""Fit a diagonal passage metric from earlier goals, never evaluation labels."""

import json
import sys
from pathlib import Path

import numpy as np
from encoding import Encoder


def fit(differences):
    # Pairwise logistic loss with shrinkage toward the original cosine metric.
    d = np.asarray(differences, dtype=np.float32)
    if d.ndim != 2 or not len(d) or not np.isfinite(d).all():
        raise ValueError("No valid contrast pairs")
    weights = np.ones(d.shape[1], np.float32)
    for _ in range(60):
        errors = 1 / (1 + np.exp(np.clip((d @ weights) / 0.05, -30, 30)))
        gradient = (errors @ d) / (len(d) * 0.05)
        weights = np.clip(weights + 8 * (gradient - 0.012 * (weights - 1)), 0.55, 1.45)
    return weights / weights.mean()


def train(labels, index, model, out):
    with np.load(index, allow_pickle=False) as z:
        v = z["vectors"].astype(np.float32)
        urls = z["urls"].tolist()
    pages = {}
    for i, url in enumerate(urls):
        pages.setdefault(url, []).append(i)
    data = [r for r in json.loads(labels.read_text()) if any(u in pages for u in r["gold"])]
    enc = Encoder(model)
    enc.prepare_queries()
    diffs = []
    for start in range(0, len(data), 4):
        batch = data[start : start + 4]
        x = enc.queries([r["query"] for r in batch])
        for r, q, s in zip(batch, x, x @ v.T, strict=True):
            gold = set(r["gold"])
            pos = max((i for u in gold for i in pages.get(u, [])), key=s.__getitem__)
            wrong = set()
            for j in np.argsort(-s, kind="stable"):
                url = urls[j]
                if url in gold or url in wrong:
                    continue
                wrong.add(url)
                diffs.append(q * (v[pos] - v[j]))
                if len(wrong) == 6:
                    break
    weights = fit(diffs)
    with out.open("xb") as f:
        np.save(f, weights, allow_pickle=False)
    print("queries", len(data), "page contrasts", len(diffs), "range", weights.min(), weights.max())


if __name__ == "__main__":
    train(*map(Path, sys.argv[1:]))
