"""Fit a residual ridge projection on historical Japanese goals and frozen page embeddings."""

import json
import sys
from pathlib import Path

import numpy as np
from encoding import Encoder


def fit(x, y):
    if x.shape != y.shape or x.ndim != 2 or not len(x):
        raise ValueError("Expected paired embedding matrices")
    # Fit the full correction. Inference deliberately blends only 35% to retain generalization.
    gram = x.T @ x
    return np.linalg.solve(gram + 0.35 * np.eye(len(gram)), x.T @ (y - x)).astype("<f4")


def contrastive_target(query, passages, positive_count):
    """Pull a goal toward its best matching paragraphs against distinct wrong pages."""
    if not 0 < positive_count < len(passages):
        raise ValueError("Need both positive and negative passages")
    logits = (passages @ query) / 0.055

    def probabilities(values):
        mass = np.exp(values - values.max())
        return mass / mass.sum()

    # Gradient of log probability of the set of relevant passages.
    positive = probabilities(logits[:positive_count]) @ passages[:positive_count]
    background = probabilities(logits) @ passages
    return query + 0.65 * (positive - background)


def train(labels, index, model, out):
    with np.load(index, allow_pickle=False) as data:
        vectors = data["vectors"]
        page_urls = data["urls"].tolist()
        pages = {}
        for i, u in enumerate(data["urls"].tolist()):
            pages.setdefault(u, []).append(i)
    labels_by_pair = {
        (r["query"], first): r
        for r in json.loads(labels.read_text())
        if (first := next((u for u in r["gold"] if u in pages), None)) is not None
    }
    pairs = list(labels_by_pair)
    if not pairs:
        raise ValueError("No indexed training pairs")
    encoder = Encoder(model)
    encoder.prepare_queries()
    queries = [q for q, _ in pairs]
    x = np.vstack([encoder.queries(queries[i : i + 4]) for i in range(0, len(queries), 4)])
    targets = []
    used = 0
    for q, pair in zip(x, pairs, strict=True):
        r = labels_by_pair[pair]
        scores = vectors @ q
        positives = [i for u in r["gold"] for i in pages.get(u, ())]
        best = sorted(positives, key=scores.__getitem__, reverse=True)[:3]
        negatives = {}
        wrong = r.get("wrong")
        if isinstance(wrong, str) and wrong in pages and wrong not in r["gold"]:
            negatives[wrong] = max(pages[wrong], key=scores.__getitem__)
            used += 1
        relevant = set(r["gold"])
        for k in np.argsort(-scores, kind="stable"):
            url = page_urls[k]
            if url not in relevant:
                negatives.setdefault(url, k)
            if len(negatives) >= 12:
                break
        targets.append(contrastive_target(q, vectors[best + list(negatives.values())], len(best)))
    print("observed wrong leaders", used)
    y = np.stack(targets)
    w = fit(x, y)
    if w.shape != (1024, 1024) or not np.isfinite(w).all():
        raise ValueError("Unexpected projection")
    with out.open("xb") as f:
        f.write(w.tobytes())
    print("pairs", len(x), "pages", len(set(u for _, u in pairs)))


if __name__ == "__main__":
    train(*map(Path, sys.argv[1:]))
