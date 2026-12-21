"""Fit query/document similarity weights against same-product near misses."""

import json
import sys
from pathlib import Path

import numpy as np
from embed import encode
from transformers import AutoModel, AutoTokenizer

from katala_web_research.japanese import PRODUCTS, profile


def fit(x):
    w = np.zeros(x.shape[1])
    for _ in range(15):
        p = 1 / (1 + np.exp(np.clip(x @ w, -40, 40)))
        w += np.linalg.solve((x.T * (p * (1 - p))) @ x + 0.4 * np.eye(len(w)), x.T @ p - 0.4 * w)
    return w / np.abs(w).sum()


if __name__ == "__main__":
    model, root, training = map(Path, sys.argv[1:])
    t = AutoTokenizer.from_pretrained(model, local_files_only=True)
    m = AutoModel.from_pretrained(model, local_files_only=True, attn_implementation="eager").eval().half().to("mps")
    qs = json.loads(training.read_text())
    texts = ["検索クエリ: " + q["query"] for q in qs]
    vec = np.vstack([encode(m, t, texts[i : i + 64]) for i in range(0, len(texts), 64)])
    with np.load(root / "neural/docs.npz") as a, np.load(root / "neural/goals.npz") as b:
        assert np.array_equal(a["urls"], b["urls"])
        urls = a["urls"].tolist()
        docs = np.concatenate((a["vectors"][:, None, :], b["vectors"]), axis=1)
    pairs = []
    for q, v in zip(qs, vec, strict=True):
        key = profile(q["query"])[0]
        if not key:
            continue
        prefix = "https://" + PRODUCTS[key]
        ids = [i for i, u in enumerate(urls) if u.startswith(prefix)]
        gold = {u.split("#", 1)[0].rstrip("/") for u in q["gold"]}
        y = np.array([urls[i].split("#", 1)[0].rstrip("/") in gold for i in ids], dtype=bool)
        if not y.any() or y.all():
            continue
        scores = docs[ids] @ v
        negatives = scores[~y]
        hard = negatives[negatives.mean(axis=1).argsort()[-12:]]
        hard = np.vstack((hard, negatives[np.linspace(0, len(negatives) - 1, 12, dtype=int)]))
        pairs.extend(scores[y].mean(axis=0) - hard)
    weights = fit(np.array(pairs))
    print(len(qs), len(pairs), weights)
    np.save(root / "neural/goal_weights.npy", weights.astype("float32"))
