"""Two-stage learned retrieval with a query-grouped softmax final score."""

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import contrast, meaning
from .models import SearchResult
from .section_terms import generation

ROUTES = (
    "semantic",
    "concept",
    "sparse",
    "ruri",
    "tasks",
    "chunks",
    "rustxng",
    "definition",
    "archive",
    "identifier",
    "cli",
    "domain",
)


def coarse(score: float, m: dict[str, Any]) -> list[float]:
    ranks = m["engine_ranks"]
    return [
        score / 20,
        len(ranks) / 6,
        m.get("pairwise_score", 0) / 10,
        m.get("purpose_score", 0) / 5,
        m.get("cli_score", 0),
        m.get("prototype_cosine", 0),
        *[1 / math.sqrt(ranks[k]) if k in ranks else 0.0 for k in ROUTES],
        *[float(k in ranks) for k in ROUTES],
    ]


def fine(
    x: list[float],
    query: tuple[set[str], set[str], set[str], set[str], set[int]],
    url: str,
    title: str,
    desc: str,
    goal: str,
    out: str,
) -> list[float]:
    labels, _, name, body, _ = contrast.document(url, title, desc)
    obj, act, _, jp, _ = query
    ratio = meaning.ratio
    return [
        *x,
        *meaning.features(query, desc, goal, out),
        ratio(obj, labels),
        ratio(act, labels),
        ratio(jp, name),
        ratio(jp, body),
        ratio(obj, labels) * ratio(act, labels),
    ]


@lru_cache(maxsize=2)
def load(
    path: Path, version: tuple[int, int, int], model: tuple[int, int, int]
) -> tuple[dict[str, list[str]], list[float], list[float]]:
    facts = json.loads((path / "screened.json").read_text())
    first, last = json.loads((path / "listwise.json").read_text())
    if len(first) != 30 or len(last) != 48 or not all(math.isfinite(v) for v in first + last):
        raise ValueError("Invalid listwise model")
    return facts, first, last


def dot(x: list[float], w: list[float]) -> float:
    return sum(a * b for a, b in zip(x, w, strict=True))


def rank(text: str, hits: list[SearchResult], prefix: str, path: Path, docs: dict[str, str]) -> int:
    path = path.resolve()
    facts, first, last = load(path, generation(path / "screened.json"), generation(path / "listwise.json"))
    q = meaning.query(text)
    rows = []
    for h in hits:
        if h.url.startswith(prefix):
            x = coarse(h.score, h.metadata)
            rows.append((dot(x, first), h, x))
    rows.sort(key=lambda row: -row[0])
    pool = []
    for i, (value, h, x) in enumerate(rows[:64], 1):
        goal, out = facts.get(h.url, ["", ""])
        features = fine(x, q, h.url, h.title, docs.get(h.url, ""), goal, out)
        result = dot(features, last)
        h.metadata.update(
            pool_rank=i,
            pool_size=min(64, len(rows)),
            selection_score=value,
            listwise_score=result,
            return_match=features[37],
            constraint_conflict=features[36],
        )
        h.score = 3.5 * result
        pool.append(h)
    pool.sort(key=lambda h: -h.score)
    size = min(5, len(pool)) if len(pool) > 1 and pool[0].score - pool[1].score < 1.0 else 0
    hits[:] = pool + [h for h in hits if "pool_rank" not in h.metadata]
    for i, h in enumerate(hits, 1):
        h.rank = i
        if i <= len(pool):
            h.metadata.update(cpu_rank=i, gpu_limit=size, gpu_requested=bool(size))
    return size


def alignment(obj: float, action: float, conflict: float, contradiction: float) -> float:
    """Require joint coverage and penalize explicit counterevidence."""
    return 3.0 * obj * action - 3.5 * conflict - 2.0 * contradiction


def combine(
    text: str,
    hits: list[SearchResult],
    prefix: str,
    path: Path,
    concepts: list[SearchResult],
    *,
    routed: bool = False,
    precise: bool = False,
    delta25: bool = False,
    focus26: bool = False,
    rescue27: bool = False,
    dispatch28: bool = False,
    consensus29: bool = False,
    guarded30: bool = False,
    mart31: bool = False,
    top5: bool = False,
    selection33: bool = False,
    purpose34: bool = False,
) -> int:
    from . import (
        api_intent,
        consensus,
        focus,
        intent_rank,
        mart,
        purpose_index,
        purpose_rank,
        rank_delta,
        rescue,
        routing,
        shortlist,
    )

    facts, first, _ = load(path, generation(path / "screened.json"), generation(path / "listwise.json"))
    scoped = [h for h in hits if h.url.startswith(prefix)]
    for h in scoped:
        h.metadata["selection_score"] = dot(coarse(h.score, h.metadata), first)
    if precise:
        purpose_rank.refine(text, prefix, scoped, facts)
    # Only the kernel cohort improved both top-1 and top-5 on held-out development data.
    enabled = delta25 and (not focus26 or prefix == "https://docs.kernel.org/")
    weights = rank_delta.weights(path) if enabled else []
    if guarded30 and enabled:
        model = path / "guarded30.json"
        refit = rank_delta.load(model, generation(model))
        weights = [0.35 * a + 0.65 * b for a, b in zip(weights, refit, strict=True)]
    if focus26:
        for h in scoped:
            h.metadata["selection_score"] += 0.6 * h.metadata.get("focus_bonus", 0)
    elif delta25 and prefix == "https://developer.mozilla.org/":
        for h in scoped:
            bonus = api_intent.bonus(text, h.url)
            h.metadata["family_bonus"] = bonus
            h.metadata["selection_score"] += bonus * 0.45
    if dispatch28:
        for h in scoped:
            h.metadata["selection_score"] += 0.6 * h.metadata.get("operation_bonus", 0)
    ordered = sorted(scoped, key=lambda h: -h.metadata["selection_score"])
    if precise:
        extra = sorted(
            (h for h in ordered[56:] if "vector_support" in h.metadata), key=lambda h: -h.metadata["vector_support"]
        )[:8]
        chosen = {v.url for v in extra}
        ordered = extra + [h for h in ordered if h.url not in chosen]
    pool = focus.reserve(ordered) if focus26 else routing.reserve(ordered) if routed else ordered[:64]
    if not pool:
        return 0
    if consensus29 or rescue27 or (dispatch28 and prefix == "https://developer.mozilla.org/"):
        pool = rescue.select(scoped, pool, path)
    if consensus29:
        pool = consensus.reserve(ordered, pool)
    if mart31:
        purpose_index.reserve(ordered, pool)
        tree_path = path / "mart31.json"
        trees = mart.load(tree_path, generation(tree_path))
    if selection33:
        from . import selection

        selection.reserve(ordered, pool, selection.hints(text))
    if purpose34:
        from . import purpose_fusion

        purpose_fusion.reserve(ordered, pool)
    shortlist.select(pool, concepts, prefix, balanced=True)
    intent_rank.rank(text, pool, path, "meaning20")
    for h in pool:
        m = h.metadata
        delta = alignment(m["object_match"], m["action_match"], m["action_conflict"], m["constraint_conflict"])
        if precise:
            delta += m["purpose_delta"]
        if routed:
            m["route_target"] = "target" in m["engine_ranks"]
            if m["route_target"]:
                delta += routing.target_bonus(h.url)
        if rescue27:
            m["rescue27"] = True
        if focus26:
            m["focus26"] = True
            delta += m.get("focus_bonus", 0)
        if consensus29:
            m["operation_score"] = h.score + delta + m.get("focus_bonus", 0)
        if enabled:
            m["learned_delta"] = max(-3.0, min(3.0, dot(rank_delta.features(m), weights)))
            delta += m["learned_delta"] + m.get("family_bonus", 0)
        if dispatch28:
            m["dispatch28"] = True
            delta += m.get("operation_bonus", 0)
        if mart31 and not m.get("route_target"):
            delta += min(8.0, m.get("phrase_score", 0) / 6)
            if not top5:
                m["mart_score"] = mart.predict(trees, rank_delta.features(m))
                delta += 8 * m["mart_score"]
        m["joint_adjustment"] = delta
        h.score += delta
    if guarded30:
        consensus.guarded(pool, prefix)
    elif consensus29:
        consensus.arbitrate(pool)
    pool.sort(key=lambda h: -h.score)
    size = min(10 if dispatch28 else 5, len(pool)) if len(pool) > 1 and pool[0].score - pool[1].score < 0.85 else 0
    if consensus29:
        size = consensus.budget(pool)
    hits[:] = pool + [h for h in hits if "pool_rank" not in h.metadata]
    for i, h in enumerate(hits, 1):
        h.rank = i
        if i <= len(pool):
            h.metadata.update(cpu_rank=i, gpu_limit=size, gpu_requested=bool(size))
    return size
