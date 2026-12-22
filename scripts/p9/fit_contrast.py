"""Fit L2-regularized logistic preferences on previous CPU pools."""

import json
import sys
from pathlib import Path

import numpy as np

from katala_web_research.contrast import features, query_features
from katala_web_research.models import SearchResult


def norm(url):
    return url.split("#")[0].rstrip("/")


def fit(rows, docs):
    pairs = []
    count = 0
    for q, results in rows:
        gold = {norm(u) for u in q["gold"]}
        hits = [SearchResult(**r) for r in results]
        pos = [h for h in hits if norm(h.url) in gold]
        if not pos:
            continue
        neg = [h for h in hits if norm(h.url) not in gold]
        if not neg:
            continue
        query = query_features(q["query"])

        def vector(h, query=query):
            return np.asarray(features(query, h, docs.get(h.url, "")))

        x = vector(pos[0])
        for h in neg[:12] + neg[12::8]:
            pairs.append(x - vector(h))
        count += 1
    if not pairs:
        raise ValueError("No labeled candidate pairs")
    data = np.array(pairs)
    weights = np.zeros(data.shape[1])
    for _ in range(18):
        p = 1 / (1 + np.exp(np.clip(data @ weights, -40, 40)))
        weights += np.linalg.solve((data.T * (p * (1 - p))) @ data + 9 * np.eye(len(weights)), data.T @ p - 9 * weights)
    print(count, len(data), file=sys.stderr)
    return weights.round(6).tolist()


if __name__ == "__main__":
    docs = {u: d for u, d, *_ in json.loads(Path(sys.argv[1]).read_text())}
    print(json.dumps(fit(map(json.loads, sys.stdin), docs)))
