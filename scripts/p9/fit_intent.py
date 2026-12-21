"""Fit on prior judged lists only. Mine missed positives and confusing actions."""

import json
import sys
from pathlib import Path

import numpy as np

from katala_web_research import intent_rank as ir
from katala_web_research.models import SearchResult
from katala_web_research.shortlist import WEIGHTS


def fit(rows, directory):
    docs = ir.descriptions(directory)
    pairs = []
    deep = used = conflicts = 0
    for q, hits in rows:
        gold = {u.split("#")[0].rstrip("/") for u in q["gold"]}
        intent = ir.split(ir.expand(q["query"]))
        ranked = []
        for h in hits:
            m = h["metadata"]
            m.setdefault("pool_input_score", h["score"])
            hit = SearchResult(url=h["url"], title=h["title"], metadata=m)
            x = ir.vector(intent, hit, docs.get(hit.url, ""))
            base = 0.5 * (m["pool_input_score"] + min(24, 1.4 * m["concept"])) + 2.5 * np.dot(
                WEIGHTS, x[: len(WEIGHTS)]
            )
            ranked.append((base, hit.url.rstrip("/") in gold, np.array(x)))
        ranked.sort(key=lambda r: -r[0])
        pos = next((i for i, (_, ok, _) in enumerate(ranked) if ok), None)
        if pos is None:
            continue
        used += 1
        deep += int(pos >= 8)
        for j, (_, ok, x) in enumerate(ranked):
            if ok:
                continue
            confusing = x[15] > 0 and x[18] > 0
            if j >= 8 and not confusing:
                continue
            conflicts += int(confusing)
            pairs.extend([ranked[pos][2] - x] * (1 + int(pos >= 8) + int(confusing)))
    print(used, deep, conflicts, len(pairs), file=sys.stderr)
    x = np.array(pairs)
    w = np.zeros(x.shape[1])
    for _ in range(16):
        p = 1 / (1 + np.exp(np.clip(x @ w, -40, 40)))
        w += np.linalg.solve((x.T * (p * (1 - p))) @ x + 16 * np.eye(len(w)), x.T @ p - 16 * w)
    # Keep positive matches monotone and conflicts non-positive.
    w[[15, 16, 17, 19, 20, 21, 22]] = np.maximum(w[[15, 16, 17, 19, 20, 21, 22]], 0)
    w[[18, 24]] = np.minimum(w[[18, 24]], 0)
    return w.round(6).tolist()


if __name__ == "__main__":
    print(json.dumps(fit(map(json.loads, sys.stdin), Path(sys.argv[1]))))
