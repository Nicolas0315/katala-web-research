"""Fit a bounded hard-negative objective over complete retrieval pools."""

import json
import sys
from pathlib import Path

import numpy as np

from katala_web_research.selection import hints, vector


def norm(url):
    return url.split("#")[0].rstrip("/")


def train(x, y):
    scale = np.maximum(x.std(axis=(0, 1)), 0.01)
    x = x / scale
    w = np.zeros(x.shape[-1])
    for _ in range(35):
        logits = x @ w
        # Focus on the five highest scoring negatives while retaining all positives.
        cutoff = np.partition(np.where(y > 0, -np.inf, logits), -5, axis=1)[:, -5:-4]
        p = np.exp(logits - logits.max(axis=1, keepdims=True))
        p *= np.where((logits >= cutoff) | (y > 0), 1.0, 0.2)
        p /= p.sum(axis=1, keepdims=True)
        centered = (x - (x * p[:, :, None]).sum(axis=1, keepdims=True)).reshape(-1, len(w))
        h = (centered.T * p.ravel()) @ centered + 20 * np.eye(len(w))
        g = ((p - y)[:, :, None] * x).sum(axis=(0, 1)) + 20 * w
        step = np.linalg.solve(h, g)
        w -= step * min(0.45, 1.5 / max(1, np.abs(x @ step).max()))
    return w / scale


def main():
    data = []
    seen = set()
    for line in sys.stdin:
        q, hits = json.loads(line)
        if q["id"] in seen:
            raise ValueError("Duplicate group")
        seen.add(q["id"])
        if len(hits) != 64 or any(m.get("route_target") or m.get("operation_target") for _, _, m in hits):
            continue
        gold = {norm(u) for u in q["gold"]}
        y = np.array([float(norm(u) in gold) for u, _, _ in hits])
        if not y.sum():
            continue
        keys = hints(q["query"])
        data.append((q["id"], [vector(keys, *h, i) for i, h in enumerate(hits, 1)], y / y.sum()))
    if len(data) < 400:
        raise ValueError("Insufficient groups")
    data.sort()
    x = np.asarray([v for _, v, _ in data])
    y = np.asarray([a for _, _, a in data])
    x -= x.mean(axis=1, keepdims=True)
    w = train(x[:-250], y[:-250])
    order = np.argsort(-(x[-250:] @ w), axis=1, kind="stable")

    def metrics(a):
        return [int((a[:, :n].sum(axis=1) > 0).sum()) for n in (1, 5)]

    print(
        json.dumps(
            dict(
                groups=len(seen),
                usable=len(data),
                outside_five=int((y[:, :5].sum(axis=1) == 0).sum()),
                baseline=metrics(y[-250:]),
                validation=metrics(np.take_along_axis(y[-250:], order, axis=1)),
            )
        )
    )
    Path(sys.argv[1]).write_text(json.dumps(train(x, y).tolist()))


if __name__ == "__main__":
    main()
