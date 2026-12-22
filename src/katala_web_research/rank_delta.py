"""Pairwise residual score over a bounded pool of intent candidates."""

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from .section_terms import generation

SIGNALS = (
    "selection_score",
    "preference",
    "meaning_score",
    "object_match",
    "action_match",
    "action_conflict",
    "constraint_match",
    "constraint_conflict",
    "return_match",
    "purpose_delta",
    "intent_score",
    "cli_score",
    "pair_boost",
    "prototype_cosine",
)
ROUTES = ("semantic", "chunks", "concept", "ruri", "tasks", "sparse", "definition", "rustxng", "domain", "cli")


def features(m: dict[str, Any]) -> list[float]:
    ranks = m["engine_ranks"]
    return [
        *(float(m.get(k) or 0) for k in SIGNALS),
        *(1 / math.sqrt(ranks[k]) if k in ranks else 0 for k in ROUTES),
        len(ranks) / 5,
    ]


@lru_cache(maxsize=2)
def load(path: Path, version: tuple[int, int, int]) -> list[float]:
    w = json.loads(path.read_text())
    if len(w) != len(SIGNALS) + len(ROUTES) + 1 or not all(math.isfinite(v) for v in w):
        raise ValueError("Invalid residual weights")
    return w


def weights(root: Path) -> list[float]:
    path = root / "delta25.json"
    return load(path, generation(path))
