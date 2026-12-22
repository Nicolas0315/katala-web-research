"""Compare goal, constraints and expected return type with official descriptions."""

import json
import math
import re
from functools import lru_cache
from pathlib import Path

from . import contrast, focused
from .models import SearchResult
from .section_terms import generation

TYPES = (
    ("array", "ndarray", "配列", "行列"),
    ("tuple", "組", "タプル"),
    ("boolean", "bool", "真偽", "判定", "かどうか"),
    ("integer", "int", "整数", "件数", "個数"),
    ("float", "double", "小数", "実数"),
    ("string", "str", "文字列", "テキスト"),
    ("iterator", "反復子", "順に"),
    ("list", "一覧", "リスト"),
    ("bytes", "バイト列"),
    ("index", "位置", "添字"),
    ("path", "パス", "保存先"),
    ("file", "ファイル"),
)


def types(text: str) -> set[int]:
    words = set(re.findall("[a-z]+", text.lower()))
    return {i for i, group in enumerate(TYPES) if any((v in words if v.isascii() else v in text) for v in group)}


def query(text: str) -> tuple[set[str], set[str], set[str], set[str], set[int]]:
    objects, actions = focused.parse(text)
    return objects, actions, contrast.constraints(text), contrast.grams(text), types(text)


@lru_cache(maxsize=32768)
def evidence(body: str, goal: str, output: str) -> tuple[set[str], set[str], set[str], set[str], set[int], set[str]]:
    objects, actions, limits, jp, _ = query(body + " " + goal)
    return objects, actions, limits, jp, types(output or body), contrast.grams(goal)


def ratio(a: set[str], b: set[str]) -> float:
    return len(a & b) / max(1, len(a))


def features(
    q: tuple[set[str], set[str], set[str], set[str], set[int]], body: str, goal: str, output: str
) -> list[float]:
    objects, actions, limits, jp, returns = q
    obj, act, conds, grams, out, generated = evidence(body[:200], goal, output)
    x = ratio(objects, obj)
    y = ratio(actions, act)
    z = ratio(limits, conds)
    typescore = len(returns & out) / max(1, len(returns))
    conflict = any(
        (a in limits and b in conds and a not in conds) or (b in limits and a in conds and b not in conds)
        for a, b in contrast.OPPOSITES
    )
    return [
        x,
        y,
        z,
        x * y,
        x * z,
        y * z,
        float(conflict),
        typescore,
        x * typescore,
        y * typescore,
        float(bool(returns and output and out and not returns & out)),
        ratio(jp, grams),
        ratio(jp, generated),
    ]


@lru_cache(maxsize=2)
def load(
    root: Path, version: tuple[int, int, int], model: tuple[int, int, int]
) -> tuple[dict[str, list[str]], list[float]]:
    data = json.loads((root / "facts20.json").read_text())
    weights = json.loads((root / "residual20.json").read_text())
    if not isinstance(data, dict) or len(weights) != 13 or not all(math.isfinite(v) for v in weights):
        raise ValueError("Invalid task model")
    return data, weights


def rank(text: str, pool: list[SearchResult], docs: dict[str, str], root: Path) -> int:
    root = root.resolve()
    data, weights = load(root, generation(root / "facts20.json"), generation(root / "residual20.json"))
    q = query(text)
    for h in pool:
        goal, output = data.get(h.url, ["", ""])
        values = features(q, docs.get(h.url, ""), goal, output)
        delta = sum(a * b for a, b in zip(weights, values, strict=True))
        pos = h.metadata["engine_ranks"].get("tasks")
        h.metadata.update(meaning_score=round(delta, 5), return_match=values[7], task_rank=pos)
        h.score += 2.4 * delta + (2.0 / math.sqrt(pos) if pos else 0.0)
    pool.sort(key=lambda h: -h.score)
    return min(len(pool), 5) if len(pool) > 1 and pool[0].score - pool[1].score < 1.0 else 0
