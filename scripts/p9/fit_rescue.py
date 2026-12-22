"""Fit a selector on pre-selection groups and evaluate on three later cohorts.

Each JSONL row is [generation, id, [[gold, previously_selected, score, features], ...]].
"""

import json
import sys
from pathlib import Path

import numpy as np


def fit(groups):
    pairs = []
    for _, y, selected, score, x in groups:
        p = np.flatnonzero(y)[0]
        neg = np.flatnonzero(selected & ~y)
        if not len(neg):
            continue
        neg = neg[np.argsort(score[neg], kind="stable")[:12]]
        pairs.append((x[p] - x[neg]).repeat(3 if not selected[p] else 1, axis=0))
    a = np.vstack(pairs)
    w = np.zeros(a.shape[1])
    for _ in range(15):
        r = 1 / (1 + np.exp(np.clip(a @ w, -35, 35)))
        w += np.linalg.solve((a.T * (r * (1 - r))) @ a + 30 * np.eye(len(w)), a.T @ r - 30 * w)
    return w


def evaluate(groups, w, budget):
    hits = 0
    for _, y, selected, score, x in groups:
        idx = np.flatnonzero(selected)
        top = idx[np.argsort(-score[idx], kind="stable")[: max(0, len(idx) - budget)]]
        rest = np.ones(len(y), bool)
        rest[top] = False
        candidates = np.flatnonzero(rest)
        extra = candidates[np.argsort(-(x[candidates] @ w), kind="stable")[: len(idx) - len(top)]]
        hits += int(y[top].any() or y[extra].any())
    return hits


def main(dest):
    groups = []
    for line in sys.stdin:
        generation, _, rows = json.loads(line)
        if not rows or not any(r[0] for r in rows):
            continue
        y, sel, s, x = zip(*rows, strict=True)
        groups.append((generation, np.array(y, dtype=bool), np.array(sel, dtype=bool), np.array(s), np.array(x)))
    train = [g for g in groups if g[0] < 22]
    dev = [[g for g in groups if g[0] == n] for n in (22, 23, 24)]
    if len(train) < 300 or any(len(g) < 20 for g in dev):
        raise ValueError("Missing cohorts")
    print("training", len(train), "dropped", sum(not y[sel].any() for _, y, sel, _, _ in train))
    w = fit(train)
    if w.shape != (33,) or not np.isfinite(w).all():
        raise ValueError("Invalid model")
    print("reachable", [len(g) for g in dev])
    scores = []
    for n in (0, 2, 4, 8, 12, 16):
        hits = [evaluate(g, w, n) for g in dev]
        print(n, hits)
        if n == 0:
            baseline = hits
        if min(a - b for a, b in zip(hits, baseline, strict=True)) >= 0:
            scores.append((sum(hits), -n))
    budget = -max(scores)[1]
    print("budget", budget)
    dest.write_text(json.dumps([budget, w.tolist()], allow_nan=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
