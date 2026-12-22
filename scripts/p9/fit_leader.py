"""Fit a grouped softmax winner on complete top-five sets; validate by later cohorts."""

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from katala_web_research.leader import domain, vector


def fit(x, y, prior, penalty):
    w = prior.copy()
    for _ in range(15):
        logits = x @ w
        p = np.exp(logits - logits.max(axis=1, keepdims=True))
        p /= p.sum(axis=1, keepdims=True)
        mu = (x * p[:, :, None]).sum(axis=1, keepdims=True)
        centered = (x - mu).reshape(-1, len(w))
        h = (centered.T * p.ravel()) @ centered + penalty * np.eye(len(w))
        g = ((p - y)[:, :, None] * x).sum(axis=(0, 1)) + penalty * (w - prior)
        step = np.linalg.solve(h, g)
        w -= step
        if np.linalg.norm(step) < 1e-6:
            break
    return w


def main(out):
    data = []
    seen = set()

    def norm(u):
        return u.split("#")[0].rstrip("/")

    for line in sys.stdin:
        q, hits = json.loads(line)
        if q["id"] in seen:
            raise ValueError("Duplicate id")
        seen.add(q["id"])
        if len(hits) != 5 or any("mart_score" not in m for u, s, m in hits):
            continue
        hosts = {domain(u) for u, s, m in hits}
        if len(hosts) != 1:
            continue
        gold = {norm(u) for u in q["gold"]}
        y = np.array([float(norm(u) in gold) for u, s, m in hits])
        if y.sum() == 0:
            continue
        data.append((q["id"], hosts.pop(), [vector(q["query"], *h) for h in hits], y / y.sum()))
    data.sort(key=lambda row: row[0])
    if len(data) < 400:
        raise ValueError("Too few complete groups")
    x = np.asarray([a for _, _, a, _ in data])
    y = np.asarray([a for *_, a in data])
    host = np.array([a for _, a, *_ in data])
    x -= x.mean(axis=1, keepdims=True)
    scale = np.maximum(x[:-250].std(axis=(0, 1)), 0.1)
    x /= scale
    print(len(seen), len(data), Counter(host.tolist()))

    def train(n):
        global_w = fit(x[:n], y[:n], np.zeros(len(scale)), 15.0)
        weights = {"*": global_w}
        for key, count in Counter(host[:n].tolist()).items():
            if count >= 30:
                ids = np.flatnonzero(host[:n] == key)
                weights[key] = fit(x[ids], y[ids], global_w, 35.0)
        return weights

    dev = train(len(x) - 250)
    values = np.stack([a @ dev.get(k, dev["*"]) for a, k in zip(x[-250:], host[-250:], strict=True)])
    options = []
    for margin in [0.0, 0.1, 0.25, 0.5, 1.0, 2.0, 1000.0]:
        winners = np.where(values.max(axis=1) - values[:, 0] > margin, values.argmax(axis=1), 0)
        correct = int((y[-250:][np.arange(250), winners] > 0).sum())
        print(margin, correct, int((winners > 0).sum()))
        options.append((correct, -int((winners > 0).sum()), -margin))
    margin = -max(options)[2]
    print("margin", margin)
    model = {k: (v / scale).tolist() + [margin] for k, v in train(len(x)).items()}
    out.write_text(json.dumps(model, allow_nan=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
