"""Supervised linear query adapter over frozen multilingual E5-small embeddings."""

import json
from bisect import bisect_left
from pathlib import Path

from .japanese import PRODUCTS, profile


def fit(labels: Path, directory: Path) -> None:
    import numpy as np

    from .dense import Encoder

    with np.load(directory / "index.npz", allow_pickle=False) as data:
        urls = data["urls"].tolist()
        matrix = data["vectors"]
    positions = {u.rstrip("/"): i for i, u in enumerate(urls)}
    model = Encoder(directory, 5)
    rows = json.loads(labels.read_text(encoding="utf-8"))
    queries = np.vstack(
        [model.encode(["query: " + r["query"] for r in rows[i : i + 32]]) for i in range(0, len(rows), 32)]
    )
    examples = []
    for query, row in zip(queries, rows, strict=True):
        key = profile(row["query"])[0]
        if not key:
            continue
        prefix = "https://" + PRODUCTS[key]
        lo, hi = bisect_left(urls, prefix), bisect_left(urls, prefix[:-1] + "0")
        gold = {positions.get(u.split("#")[0].rstrip("/"), -1) for u in row["gold"]}
        positive = [i for i in sorted(gold) if lo <= i < hi]
        if not positive:
            continue
        # Mine within product and exclude all accepted locales from the negatives.
        order = (matrix[lo:hi] @ query).argsort()[::-1] + lo
        negatives = [i for i in order[:40] if i not in gold][:16]
        if len(negatives) == 16:
            examples.append((query, matrix[positive].mean(axis=0), matrix[negatives]))
    if not examples:
        raise ValueError("No usable query-document pairs")
    q, positive_docs, negative_docs = map(np.stack, zip(*examples, strict=True))
    delta = positive_docs[:, None, :] - negative_docs
    # Pairwise logistic loss with L2 shrinkage towards identity.
    residual = np.zeros((384, 384), np.float32)
    for _ in range(30):
        margins = np.einsum("nd,nkd->nk", q + q @ residual, delta)
        errors = 1 / (1 + np.exp(np.clip((margins - 0.04) * 40, -40, 40)))
        gradient = q.T @ np.einsum("nk,nkd->nd", errors, delta) / errors.size
        residual += 4 * gradient - 0.04 * residual
    np.save(directory / "adapter.npy", residual, allow_pickle=False)
    print(len(q), errors.size, float(np.linalg.norm(residual)))


def load(directory: Path):
    import numpy as np

    weights = np.load(directory / "adapter.npy", allow_pickle=False)
    if weights.shape != (384, 384) or weights.dtype != np.float32 or not np.isfinite(weights).all():
        raise ValueError("Invalid query adapter")
    return weights


def adapt(vector, weights):
    import numpy as np

    adjusted = vector + vector @ weights
    return adjusted / max(float(np.linalg.norm(adjusted)), 1e-8)


if __name__ == "__main__":
    import sys

    fit(Path(sys.argv[1]), Path(sys.argv[2]))
