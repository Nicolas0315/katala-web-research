"""Score the tail of an existing candidate pool without changing its size."""

import json
import math
from functools import lru_cache
from pathlib import Path

from .models import SearchResult
from .section_terms import generation


@lru_cache(maxsize=2)
def load(file: Path, version: tuple[int, int, int]) -> tuple[int, list[float]]:
    budget, weights = json.loads(file.read_text())
    if (
        type(budget) is not int
        or not 0 <= budget <= 16
        or len(weights) != 33
        or not all(math.isfinite(w) for w in weights)
    ):
        raise ValueError("Invalid rescue model")
    return budget, weights


def select(hits: list[SearchResult], pool: list[SearchResult], root: Path) -> list[SearchResult]:
    from .listwise import coarse, dot

    path = root / "rescue.json"
    budget, w = load(path, generation(path))
    if not budget or len(hits) <= len(pool):
        return pool
    # Never displace an explicit operation reserved by routing.direct.
    targets = {id(h) for h in pool if "target" in h.metadata["engine_ranks"]}
    budget = min(budget, len(pool) - len(targets))
    remaining = len(pool) - budget
    # Preserve original ordering for ties, including the original order used when fitting.
    ids = {id(h) for h in pool}
    selected = [h for h in hits if id(h) in ids]
    kept = sorted(selected, key=lambda h: (id(h) not in targets, -h.metadata["selection_score"]))[:remaining]
    stable = {id(h) for h in kept}
    rest = [h for h in hits if id(h) not in stable]

    def score(h: SearchResult) -> float:
        m = h.metadata
        features = coarse(h.score, m) + [m.get(k, 0) for k in ("purpose_delta", "focus_bonus", "vector_support")]
        return dot(features, w)

    extra = sorted(rest, key=lambda h: -score(h))[:budget]
    for h in extra:
        h.metadata["rescued"] = id(h) not in ids
    chosen = {id(h) for h in extra} | stable
    return [h for h in pool if id(h) in chosen] + [h for h in extra if id(h) not in ids]
