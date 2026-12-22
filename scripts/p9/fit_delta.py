"""Read pre-rerank candidate groups as JSONL. Fit a regularized correction against hard negatives."""

import json
import sys
from pathlib import Path

import numpy as np

from katala_web_research.rank_delta import features


def fit(groups):
    rows = []
    offsets = []
    for x, s, y in groups:
        p = int(y.argmax())
        # One top error, then lower-ranked alternatives to preserve good leads.
        j = np.flatnonzero(~y)[:8]
        rows.extend(x[p] - x[j])
        offsets.extend((s[p] - s[j]) / 3)
    a = np.array(rows)
    b = np.array(offsets)
    w = np.zeros(a.shape[1])
    for _ in range(15):
        r = 1 / (1 + np.exp(np.clip(a @ w + b, -35, 35)))
        w += np.linalg.solve((a.T * (r * (1 - r))) @ a + 50 * np.eye(len(w)), a.T @ r - 50 * w)
    return w * 3


def norm(url):
    return url.split("#")[0].rstrip("/")


def main(path):
    groups = []
    for line in sys.stdin:
        q, hits = json.loads(line)
        labels = {norm(u) for u in q["gold"]}
        y = np.array([norm(h[0]) in labels for h in hits], dtype=bool)
        if not y.any() or y.all():
            continue
        groups.append((np.array([features(h[3]) for h in hits]), np.array([h[2] for h in hits]), y))
    if len(groups) < 300:
        raise ValueError("Insufficient groups")
    train, dev = groups[:-200], groups[-200:]
    print("eligible", len(groups), "incorrect leaders", sum(not y[0] for x, s, y in groups))
    w = fit(train)
    scores = []
    for scale in [0.0, 0.25, 0.5, 0.75, 1.0]:
        counts = [
            sum(
                int(y[np.argsort(-(s + np.clip(scale * (x @ w), -3.0, 3.0)), kind="stable")[:k]].any())
                for x, s, y in dev
            )
            for k in (1, 5)
        ]
        print(scale, counts)
        scores.append((sum(counts), -scale))
    scale = -max(scores)[1]
    print("scale", scale)
    path.write_text(json.dumps((scale * fit(groups)).tolist(), allow_nan=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
