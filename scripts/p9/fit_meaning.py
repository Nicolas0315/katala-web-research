"""Fit residual preferences over archived historical candidate pools."""

import json
import sys
from pathlib import Path

import numpy as np
from fit_contrast import norm

from katala_web_research.meaning import features, query


def train(root, rows):
    docs = {u: d for u, d, *_ in json.loads((root / "purpose.json").read_text())}
    facts = json.loads((root / "facts20.json").read_text())
    pairs = []
    count = 0
    for case, hits in rows:
        q = query(case["query"])
        gold = set(map(norm, case["gold"]))
        good = [h for h in hits if norm(h["url"]) in gold]
        bad = [h for h in hits if norm(h["url"]) not in gold][:10]
        if not good or not bad:
            continue

        def vector(h, q=q):
            url = h["url"]
            return np.asarray(features(q, docs.get(url, ""), *facts.get(url, ["", ""])))

        pos = vector(good[0])
        for h in bad:
            pairs.append((pos - vector(h), (good[0]["score"] - h["score"]) / 5))
        count += 1
    X = np.array([p for p, _ in pairs])
    base = np.array([b for _, b in pairs])
    w = np.zeros(X.shape[1])
    for _ in range(15):
        p = 1 / (1 + np.exp(np.clip(base + X @ w, -40, 40)))
        w += np.linalg.solve((X.T * (p * (1 - p))) @ X + 18 * np.eye(len(w)), X.T @ p - 18 * w)
    print(count, len(X), w)
    (root / "residual20.json").write_text(json.dumps(w.round(6).tolist(), allow_nan=False))


if __name__ == "__main__":
    train(Path(sys.argv[1]), map(json.loads, sys.stdin))
