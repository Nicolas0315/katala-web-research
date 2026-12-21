"""Fit the first-result correction from previous top-five observations."""

import json
import sys

import numpy as np

from katala_web_research.diverse import signal
from katala_web_research.models import SearchResult


def fit(rows):
    pairs = []
    missed = 0
    for q, hits in rows:
        gold = {u.split("#")[0].rstrip("/") for u in q["gold"]}
        top = [SearchResult(**h) for h in hits[:5]]
        correct = next((h for h in top if h.url.rstrip("/") in gold), None)
        if correct is None:
            continue
        if correct is not top[0]:
            missed += 1
            pairs.append(np.array(signal(correct)) - signal(top[0]))
        else:
            for h in top[1:3]:
                if h.url.rstrip("/") not in gold:
                    pairs.append(np.array(signal(correct)) - signal(h))
    if not missed:
        raise ValueError("No recoverable first-rank errors")
    print(missed, len(pairs), file=sys.stderr)
    x = np.array(pairs)
    w = np.zeros(x.shape[1])
    for _ in range(12):
        p = 1 / (1 + np.exp(np.clip(x @ w, -40, 40)))
        w += np.linalg.solve((x.T * (p * (1 - p))) @ x + 8 * np.eye(len(w)), x.T @ p - 8 * w)
    return w.round(6).tolist()


if __name__ == "__main__":
    print(json.dumps(fit(map(json.loads, sys.stdin))))
