"""Learn regularized offsets from prior high-scoring mistakes per product."""

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from fit_contrast import norm

from katala_web_research.contrast import WEIGHTS, features, query_features
from katala_web_research.japanese import PRODUCTS, profile
from katala_web_research.models import SearchResult


def train(rows, docs):
    groups = defaultdict(list)
    for q, results in rows:
        name = profile(q["query"])[0]
        if not name:
            continue
        gold = {norm(u) for u in q["gold"]}
        query = query_features(q["query"])
        candidates = [
            (norm(h.url) in gold, np.asarray(features(query, h, docs.get(h.url, ""))))
            for h in map(lambda r: SearchResult(**r), results)
        ]
        pos = [x for ok, x in candidates if ok]
        if not pos:
            continue
        wrong = sorted((x for ok, x in candidates if not ok), key=lambda x: -x @ WEIGHTS)
        groups[PRODUCTS[name]].extend(pos[0] - x for x in wrong[:5])
    result = {}
    for key, rows in sorted(groups.items()):
        if len(rows) < 60:
            continue
        X = np.array(rows)
        delta = np.zeros(len(WEIGHTS))
        for _ in range(12):
            p = 1 / (1 + np.exp(np.clip(X @ (WEIGHTS + delta), -40, 40)))
            delta += np.linalg.solve((X.T * (p * (1 - p))) @ X + 24 * np.eye(len(delta)), X.T @ p - 24 * delta)
        print(key, len(rows), file=sys.stderr)
        result[key] = delta.round(6).tolist()
    return result


if __name__ == "__main__":
    docs = {u: d for u, d, *_ in json.loads(Path(sys.argv[1]).read_text())}
    print(json.dumps(train(map(json.loads, sys.stdin), docs)))
