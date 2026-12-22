"""Pairwise intent scoring on a source-diverse pool, before optional GPU inference."""

import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

from . import contrast, diverse, focused
from .models import SearchResult
from .purpose import LEX
from .shortlist import WEIGHTS, features, terms
from .shortlist import expand as expand_terms

VERBS = set(LEX[1]) | set(
    "export import restore restart pause resume enable disable mount attach detach connect disconnect inspect prune push pull publish install uninstall upgrade redirect compress render download upload repeat rotate reverse".split()
)
ALIASES = {
    "rm": "remove",
    "delete": "remove",
    "ls": "list",
    "display": "show",
    "modify": "change",
    "set": "change",
    "initialize": "create",
    "init": "create",
    "erase": "remove",
    "retrieve": "get",
}
CONFLICTS = (
    {"remove", "create", "add", "list", "show", "inspect"},
    {"enable", "disable"},
    {"start", "stop", "restart"},
    {"export", "import"},
    {"upload", "download"},
    {"attach", "detach"},
    {"install", "uninstall"},
    {"read", "write"},
    {"open", "close"},
    {"push", "pull"},
)
COEFFICIENTS: list[float] = [
    0.277122,
    0.069813,
    0.209363,
    -0.183087,
    0.02733,
    -0.748414,
    0.167452,
    -0.200641,
    0.742908,
    0.007544,
    -0.427085,
    0.280872,
    -0.256252,
    -0.156023,
    0.026385,
    0.790805,
    0.0,
    0.074986,
    -2.146553,
    0.598998,
    0.0,
    0.643482,
    0.0,
    0.332423,
    0.0,
]


def expand(query: str) -> set[str]:
    words = expand_terms(query)
    # Japanese particles can directly follow a command.
    words.update(token for token in re.findall(r"[a-z0-9_]+", query.casefold()) if len(token) == 2 and token in ALIASES)
    return words


def split(words: set[str]) -> tuple[set[str], set[str]]:
    normalized = {ALIASES.get(w, w) for w in words}
    return normalized - VERBS, normalized & VERBS


@lru_cache(maxsize=2)
def descriptions(directory: Path) -> dict[str, str]:
    return {u: d for u, d, *_ in json.loads((directory / "purpose.json").read_text())}


@lru_cache(maxsize=24000)
def document(url: str, title: str, desc: str) -> tuple[set[str], set[str], set[str]]:
    slug = unquote(url.rstrip("/").split("/")[-1]).removesuffix(".html")
    label = terms(slug + " " + title[:75])
    body = terms(desc[:240])
    for key, aliases in LEX[1].items():
        if any(a in desc[:110] for a in aliases):
            body.add(key)
    objects, verbs = split(body | label)
    return objects, verbs, label


def vector(query: tuple[set[str], set[str]], h: SearchResult, desc: str) -> list[float]:
    obj, act = query
    targets, verbs, label = document(h.url, h.title, desc)
    shared = len(obj & targets)
    cover = shared / max(1, len(obj))
    match = len(act & verbs) / max(1, len(act))
    conflict = bool(act and not match and any(g & act and g & verbs for g in CONFLICTS))
    m = h.metadata
    row = features(m["pool_input_score"], m)
    return [
        *row,
        cover,
        match,
        cover * match,
        float(conflict),
        min(4, shared) / 4,
        len(obj & label) / max(1, len(obj)),
        float(bool(act & split(label)[1])),
        min(1, len({s for s in obj & targets if not s.isascii()}) / 3),
        max(0, m.get("ruri", 0) - 0.5) * 4,
        float("redirect" in desc[:80].lower()),
    ]


def route(hits: list[SearchResult]) -> int:
    if len(hits) < 2:
        return 0
    top = hits[:8]
    leaders = [set(k for k, v in h.metadata.get("engine_ranks", {}).items() if v == 1) for h in top]
    dissent = sum(bool(group) for group in leaders[1:])
    gap = top[0].score - top[1].score
    spread = top[0].score - top[-1].score
    if gap >= 3 or (gap >= 1.5 and (dissent < 2 or len(leaders[0]) >= 2)):
        return 0
    if gap < 1.0 and dissent >= 2 and spread < 8:
        return min(len(hits), 12)
    if gap < 1.5 or (dissent >= 3 and gap < 2):
        return min(len(hits), 6)
    return 0


def rank(query: str, hits: list[SearchResult], directory: Path, mode: str) -> int:
    docs = descriptions(directory)
    intent = split(expand(query))
    pair = (
        focused.parse(query)
        if mode in ("focused", "goals", "recall", "preference", "hybrid18", "tasks19", "meaning20")
        else None
    )
    pool = [h for h in hits if "pool_rank" in h.metadata]
    for h in pool:
        x = vector(intent, h, docs.get(h.url, ""))
        if mode == "noactions":
            x[len(WEIGHTS) : len(WEIGHTS) + 8] = [0.0] * 8
        logit = sum(a * b for a, b in zip(x, COEFFICIENTS, strict=True))
        h.metadata.update(object_match=x[15], action_match=x[16], action_conflict=x[18], intent_score=logit)
        h.score = 0.50 * h.score + 2.5 * logit
        if pair is not None:
            h.metadata.update(scope=focused.scope(query, h), pair_boost=focused.boost(pair, h))
            h.score += 2 * h.metadata["scope"] + h.metadata["pair_boost"]
        elif mode in diverse.MODES and mode != "noscope":
            h.metadata["scope"] = diverse.scope(query, h)
            h.score += 3.5 * h.metadata["scope"]
        if mode in ("recall", "preference", "hybrid18", "tasks19", "meaning20"):
            ranks = h.metadata["engine_ranks"]
            pos = ranks.get("chunks")
            if pos:
                # Reduce correlated lexical votes.
                bonus = (4 if "concept" in ranks else 7) / pos**0.5
                h.metadata["section_bonus"] = bonus
                h.score += bonus
        if mode == "goals":
            position = h.metadata.get("engine_ranks", {}).get("goals")
            if position:
                h.score += 6 / position**0.5
    pool.sort(key=lambda h: -h.score)
    hits[:] = pool + [h for h in hits if "pool_rank" not in h.metadata]
    size = route(pool) if mode != "fixed8" else min(8, len(pool))
    if pair is not None and len(pool) > 1:
        size = focused.budget(size, pool[0].score - pool[1].score)
    if mode in ("preference", "hybrid18", "tasks19", "meaning20"):
        size = contrast.apply(query, pool, docs, specialized=mode in ("hybrid18", "tasks19", "meaning20"))
        if mode == "meaning20":
            from . import meaning

            size = meaning.rank(query, pool, docs, directory)
        elif mode == "tasks19":
            for h in pool:
                ranks = h.metadata["engine_ranks"]
                position = ranks.get("tasks")
                if position:
                    h.score += (4.0 if "ruri" not in ranks else 2.0) / position**0.5
                h.metadata["task_rank"] = position
            pool.sort(key=lambda h: -h.score)
            size = min(6, len(pool)) if len(pool) > 1 and pool[0].score - pool[1].score < 1.5 else 0
        hits[: len(pool)] = pool
    for i, h in enumerate(hits, 1):
        h.rank = i
        if i <= len(pool):
            h.metadata.update(cpu_rank=i, gpu_requested=bool(size), gpu_limit=size)
    return size
