"""Small numeric trees for bounded, local reranking."""

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from .rank_delta import ROUTES, SIGNALS


def predict(trees: list[Any], features: list[float]) -> float:
    value = 0.0
    for node in trees:
        while isinstance(node, list):
            node = node[2] if features[node[0]] <= node[1] else node[3]
        value += node
    return value


def valid(node: Any, depth: int = 0) -> bool:
    if type(node) in (int, float):
        return math.isfinite(node)
    return (
        depth < 8
        and isinstance(node, list)
        and len(node) == 4
        and type(node[0]) is int
        and 0 <= node[0] < len(SIGNALS) + len(ROUTES) + 1
        and type(node[1]) in (int, float)
        and math.isfinite(node[1])
        and valid(node[2], depth + 1)
        and valid(node[3], depth + 1)
    )


@lru_cache(maxsize=2)
def load(path: Path, version: tuple[int, int, int]) -> list[Any]:
    trees = json.loads(path.read_text())
    if not isinstance(trees, list) or not 1 <= len(trees) <= 128 or not all(valid(t) for t in trees):
        raise ValueError("Invalid ranking trees")
    return trees


def reorder(hits: list[Any], path: Path) -> None:
    """Reorder only the returned five, keeping direct targets and the existing score scale."""
    from .rank_delta import features
    from .section_terms import generation

    top = hits[:5]
    if not top or any(h.metadata.get("route_target") or h.metadata.get("operation_target") for h in top):
        return
    if not all("cpu_rank" in h.metadata for h in top):
        return
    file = path / "mart31.json"
    trees = load(file, generation(file))
    scores = [h.score for h in top]
    for h in top:
        h.metadata["mart_score"] = predict(trees, features(h.metadata))
    top.sort(key=lambda h: -(h.score + 8 * h.metadata["mart_score"]))
    for i, (h, score) in enumerate(zip(top, scores, strict=True), 1):
        h.metadata["pre_mart_score"] = h.score
        h.rank = i
        h.score = score
    hits[:5] = top
