"""Fit a regularized pairwise model on previously judged candidate lists."""

import json
import sys

import numpy as np

from katala_web_research.shortlist import features


def fit(rows):
    pairs = []
    for question, hits in rows:
        gold = {url.split("#")[0].rstrip("/") for url in question["gold"]}
        good = []
        bad = []
        for h in hits:
            side = good if h["url"].rstrip("/") in gold else bad
            side.append(features(h["metadata"].get("pool_input_score", h["score"]), h["metadata"]))
        if good and bad:
            pairs.extend(np.asarray(good[0]) - np.asarray(bad[:16]))
    x = np.asarray(pairs)
    w = np.zeros(x.shape[1])
    for _ in range(20):
        p = 1 / (1 + np.exp(np.clip(x @ w, -40, 40)))
        hessian = (x.T * (p * (1 - p))) @ x + 12 * np.eye(len(w))
        w += np.linalg.solve(hessian, x.T @ p - 12 * w)
    return w.round(6).tolist()


if __name__ == "__main__":
    print(json.dumps(fit(map(json.loads, sys.stdin))))
