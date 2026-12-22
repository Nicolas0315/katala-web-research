"""Select a leader from a fixed five with a domain-regularized linear model."""

import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from .models import SearchResult
from .rank_delta import features
from .section_terms import generation


def domain(url: str) -> str:
    return url.split("/")[2] if url.startswith("https://") else ""


def vector(q: str, url: str, score: float, m: dict[str, Any]) -> list[float]:
    leaf = url.rstrip("/").rsplit("/", 1)[-1]
    numpy = domain(url) == "numpy.org"
    rust = domain(url) == "doc.rust-lang.org"
    docker = domain(url) == "docs.docker.com"
    return [
        *features(m),
        score,
        float(m.get("pre_mart_score", score)),
        float(m.get("mart_score", 0)),
        float(m.get("gpu_logit") or 0),
        float(m.get("phrase_score", 0)) / 10,
        float(m.get("focus_bonus", 0)),
        float(m.get("operation_bonus", 0)),
        1 / max(1, m.get("cpu_rank", 1)),
        float(numpy and leaf.count(".") == 2),
        float(numpy and (".ma." in leaf) == bool(re.search("欠損|マスク|欠測", q))),
        float(numpy and (".matrix." in leaf) == ("行列" in q)),
        float(rust and leaf.startswith("fn.")),
        float(rust and leaf.startswith("trait.") == bool(re.search("特性|実装|型を定義", q))),
        float(rust and "/os/" in url),
        float(docker and "/reference/cli/" in url),
        float(docker and "/desktop/" in url and "デスクトップ" in q),
        float(leaf.endswith("_event") and bool(re.search("イベント|検出|通知", q))),
    ]


WIDTH = len(vector("", "", 0, {"engine_ranks": {}}))


@lru_cache(maxsize=2)
def load(path: Path, version: tuple[int, int, int]) -> dict[str, list[float]]:
    model = json.loads(path.read_text())
    if (
        not isinstance(model, dict)
        or "*" not in model
        or not all(
            isinstance(w, list) and len(w) == WIDTH + 1 and all(type(v) in (float, int) and math.isfinite(v) for v in w)
            for w in model.values()
        )
    ):
        raise ValueError("Invalid leader model")
    return model


def select(q: str, hits: list[SearchResult], model: dict[str, list[float]]) -> None:
    top = hits[:5]
    if len(top) < 2 or any(
        "mart_score" not in h.metadata or h.metadata.get("route_target") or h.metadata.get("operation_target")
        for h in top
    ):
        return
    host = domain(top[0].url)
    if not host or any(domain(h.url) != host for h in top):
        return
    weights = model.get(host, model["*"])
    values = [sum(a * b for a, b in zip(weights[:-1], vector(q, h.url, h.score, h.metadata), strict=True)) for h in top]
    best = max(range(len(top)), key=values.__getitem__)
    for h, v in zip(top, values, strict=True):
        h.metadata["leader_score"] = v
    if best and values[best] - values[0] > weights[-1]:
        scores = [h.score for h in top]
        top.insert(0, top.pop(best))
        for i, (h, s) in enumerate(zip(top, scores, strict=True), 1):
            h.rank = i
            h.score = s
        hits[: len(top)] = top


def rerank(q: str, hits: list[SearchResult], root: Path) -> None:
    path = root / "leader32.json"
    select(q, hits, load(path, generation(path)))
