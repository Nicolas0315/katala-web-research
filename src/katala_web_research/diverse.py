"""Scope-aware retrieval, balanced reranker input and conservative top-five rescoring."""

import math
import re
from functools import lru_cache
from urllib.parse import unquote

from .models import SearchResult

MODES = {
    "list21",
    "meaning20",
    "tasks19",
    "hybrid18",
    "preference",
    "recall",
    "goals",
    "focused",
    "diverse",
    "noscope",
    "contiguous",
    "nohead",
}
SCOPES = (
    (r"windows|win32|msvcrt|winreg", r"windows|ウィンドウズ|win32"),
    (r"macos|darwin|osx", r"macos|mac|マック"),
    (r"linux", r"linux|リナックス"),
    (r"android", r"android|アンドロイド"),
    (r"experimental|unstable", r"実験|不安定|試験|experimental"),
    (r"legacy|deprecated|obsolete", r"旧|廃止|非推奨|互換|legacy"),
    (r"maskedarray|masked_array|numpy\.ma\.", r"マスク|欠損|masked"),
    (r"numpy\.(?:char\.|chararray|strings\.)", r"文字|テキスト|char|string"),
    (r"numpy\.(?:recarray|record|rec\.)", r"構造化|レコード|record"),
    (r"numpy\.memmap", r"ファイル|メモリ|memmap"),
    (r"numpy\.matrix\.", r"行列|matrix"),
    (r"typedarray|uint\d+array|int\d+array", r"型付き|バイト|ビット|整数|typedarray"),
    (r"webworker|serviceworker", r"ワーカー|worker"),
)


@lru_cache(maxsize=32768)
def restrictions(url: str, title: str) -> tuple[int, ...]:
    path = unquote(url).casefold()
    label = path + " " + title.casefold().split(" — ")[0][:65]
    return tuple(i for i, (pattern, _) in enumerate(SCOPES) if re.search(pattern, label))


def scope(query: str, h: SearchResult) -> int:
    rules = restrictions(h.url, h.title)
    if not rules:
        return 0
    return 1 if all(re.search(SCOPES[i][1], query, re.I) for i in rules) else -1


def family(url: str) -> str:
    path = url.rstrip("/").removesuffix(".html").lower()
    if "/generated/numpy." in path:
        return path.rsplit(".", 1)[1]
    return path.rsplit("/", 1)[-1]


def choose(pool: list[SearchResult], size: int) -> list[SearchResult]:
    """Keep three leaders, then take complementary sources from the top 32."""
    candidates = pool[:32]
    chosen = candidates[: min(3, size)]
    covered: set[str] = set()
    labels = set()

    def note(h: SearchResult) -> None:
        labels.add(family(h.url))
        covered.update(k for k, v in h.metadata.get("engine_ranks", {}).items() if v <= 2)

    for h in chosen:
        note(h)
    remaining = candidates[len(chosen) :]
    while remaining and len(chosen) < size:

        def utility(h: SearchResult) -> float:
            ranks = h.metadata.get("engine_ranks", {})
            fresh = sum(1 / math.sqrt(r) for k, r in ranks.items() if k not in covered and r <= 3)
            return (
                3 * min(1.5, fresh)
                + 2 / math.sqrt(h.rank)
                - 2 * (family(h.url) in labels)
                - 1.5 * (h.metadata.get("scope") == -1)
            )

        best = max(remaining, key=utility)
        remaining.remove(best)
        chosen.append(best)
        note(best)
    return chosen


def signal(h: SearchResult) -> list[float]:
    m = h.metadata
    ranks = m.get("engine_ranks", {})
    return [
        m.get("object_match", 0),
        m.get("action_match", 0),
        m.get("action_conflict", 0),
        min(2, m.get("concept", 0) / 10),
        min(2, m.get("intent_score", 0) / 3),
        m.get("cli_score", 0),
        m.get("pairwise_score", 0) / 6,
        math.tanh((m.get("gpu_logit") or 0) / 4),
        *[
            1 / math.sqrt(ranks[k]) if k in ranks else 0
            for k in ("concept", "ruri", "semantic", "sparse", "rustxng", "archive")
        ],
    ]


WEIGHTS: list[float] = [
    0.299736,
    0.037478,
    0.0,
    0.407391,
    0.48052,
    0.055493,
    0.661832,
    0.27589,
    0.361672,
    0.857543,
    0.34853,
    0.128991,
    0.447687,
    -0.245256,
]


def promote(hits: list[SearchResult]) -> None:
    top = [h for h in hits[:5] if "cpu_rank" in h.metadata]
    if len(top) < 2 or any(a is not b for a, b in zip(top, hits)):
        return
    for h in top:
        score = sum(a * b for a, b in zip(signal(h), WEIGHTS, strict=True))
        h.metadata["head_adjustment"] = max(-1.5, min(1.5, score))
    # Only change the order within the shortlist, preserving its score range.
    scores = [h.score for h in top]
    top.sort(key=lambda h: -(h.score + h.metadata["head_adjustment"]))
    for h, s in zip(top, scores, strict=True):
        h.score = s
    hits[: len(top)] = top
    for i, h in enumerate(hits, 1):
        h.rank = i


def contenders(pool: list[SearchResult], limit: int) -> list[SearchResult]:
    """Protect three leaders, then give dissenting evidence a reranking chance."""
    chosen = pool[: min(limit, 3)]
    covered = set()

    def leaders(h: SearchResult) -> set[str]:
        return {k for k, r in h.metadata.get("engine_ranks", {}).items() if r <= 3}

    for h in chosen:
        covered.update(leaders(h))
    rest = pool[len(chosen) : 24]
    while rest and len(chosen) < limit:

        def utility(h: SearchResult) -> float:
            return h.score + 3 * len(leaders(h) - covered) - 2 * h.metadata.get("constraint_conflict", 0)

        best = max(rest, key=utility)
        rest.remove(best)
        chosen.append(best)
        covered.update(leaders(best))
    return chosen
