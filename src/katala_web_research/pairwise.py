"""Train a pairwise logistic ranker from labelled candidate lists. CPU inference uses stdlib only."""

import json
import math
import os
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

from .japanese import PRODUCTS, profile
from .models import SearchResult

WEIGHTS = Path(__file__).parent / "data" / "pairwise.json"
FAMILIES = ("semantic", "archive", "identifier", "cli", "sparse", "rustxng")
PATHS = (
    "/library/",
    "/tutorial/",
    "/advanced/",
    "/reference/cli/",
    "/reference/",
    "/commands/",
    "/concepts/",
    "/tasks/",
    "/book/ch",
    "/std/",
    "/learn/",
    "/blog/",
    "/web/api/",
    "/guide/",
    "/global_objects/",
    "/generated/",
    "/admin-guide/",
    "/http/",
    "/ja/",
    "/examples/",
)


def features(query: str, hits: list[SearchResult]) -> list[list[float]]:
    key, words, hints = profile(query)
    prefix = "https://" + PRODUCTS[key]
    terms = {w.lower() for w in words if w.lower() not in PRODUCTS}
    implied = [re.sub("[^a-z0-9]", "", w.lower()) for w in hints]
    grams = {s[i : i + 2] for s in re.findall("[ァ-ヶ一-龥ー]{2,}", query) for i in range(len(s) - 1)}
    peak = max((h.metadata.get("term_score", 0) for h in hits), default=0)
    rows = []
    for h in hits:
        m = h.metadata
        ranks = m.get("engine_ranks", {})
        path = unquote(h.url).lower().rstrip("/").removesuffix(".html")
        leaf = path.split("/")[-1].removeprefix("git-").removeprefix("cargo-").removeprefix("numpy.")
        slug = re.sub("[^a-z0-9]", "", re.sub(r"^ch\d+-\d+-", "", leaf))
        title = h.title.lower()
        snippet = h.snippet.lower()
        section = m.get("section_rank", 0)
        rows.append(
            [
                float(h.url.startswith(prefix)),
                min(3, max(-2, h.score / 8)),
                min(len(ranks), 4) / 4,
                float(bool(leaf and leaf in terms)),
                float(bool(slug and slug in implied[:1])),
                float(bool(slug and slug in implied[1:])),
                float(any(len(w) >= 3 and w in slug for w in implied)),
                float(any(len(w) > 2 and w in title for w in terms)),
                float(any(len(w) > 2 and w in snippet for w in terms)),
                sum(w in title for w in grams) / max(1, len(grams)),
                sum(w in snippet for w in grams) / max(1, len(grams)),
                min(1, m.get("heading_score", 0) / 60),
                m.get("term_score", 0) / max(1, peak),
                m.get("cli_score", 0),
                1 / math.sqrt(section) if section else 0,
                float(section == 1),
                float("redirect" in snippet[:150] or "old link" in snippet[:150]),
                float(leaf in {"index", "toc", "summary", "reference", "tutorial", "guide", "intro"}),
                *[float(tag in path) for tag in PATHS],
                *[1 / math.sqrt(ranks[f]) if f in ranks else 0 for f in FAMILIES],
                *[float(ranks.get(f) == 1) for f in FAMILIES],
            ]
        )
    return rows


@lru_cache(maxsize=1)
def weights() -> list[float]:
    data = json.loads(WEIGHTS.read_text(encoding="utf-8"))
    if data["version"] != 1 or not all(math.isfinite(x) for x in data["weights"]):
        raise ValueError("Invalid ranker")
    return data["weights"]


def rank(query: str, hits: list[SearchResult]) -> None:
    if len(hits) < 2 or os.getenv("KWR_PAIRWISE") == "0":
        return
    w = weights()
    decisions = [sum(a * b for a, b in zip(row, w, strict=True)) for row in features(query, hits)]
    for h, score in zip(hits, decisions, strict=True):
        h.metadata["pairwise_score"] = round(score, 4)
        h.score = 0.88 * h.score + 0.32 * score
    hits.sort(key=lambda h: -h.score)
    for i, h in enumerate(hits, 1):
        h.rank = i


def fit(source: Path, target: Path, limit: int = 0, *, mine: bool = False) -> None:
    import numpy as np

    differences = []
    used = 0
    mined = 0
    with source.open(encoding="utf-8") as stream:
        for i, line in enumerate(stream):
            if limit and i >= limit:
                break
            label, rows = json.loads(line)
            gold = {url.split("#")[0].rstrip("/") for url in label["gold"]}
            hits = [SearchResult(**h) for h in rows]
            positive = [j for j, h in enumerate(hits) if h.url.split("#")[0].rstrip("/") in gold]
            negative = [j for j in range(len(hits)) if j not in positive]
            if not positive or not negative:
                continue
            x = np.asarray(features(label["query"], hits))
            # Include hard negatives from the top and deeper distractors.
            for p in positive:
                sampled = negative[:8] + negative[8::8]
                if mine:
                    # Challenge the baseline with near neighbours from the same API family.
                    # Track high scoring errors and semantic neighbours independently.
                    parent = hits[p].url.rstrip("/").rsplit("/", 1)[0]

                    def difficulty(j: int, parent: str = parent) -> float:
                        h = hits[j]
                        ranks = h.metadata.get("engine_ranks", {})
                        sibling = h.url.rstrip("/").rsplit("/", 1)[0] == parent
                        return (
                            3 * sibling
                            + 4 / math.sqrt(ranks.get("semantic", 1000))
                            + 3 / math.sqrt(ranks.get("definition", 1000))
                            + h.score / 6
                        )

                    hard = sorted(negative, key=difficulty, reverse=True)[:5]
                    # One extra observation for mined examples already in the baseline.
                    sampled += hard
                    mined += len(hard)
                differences.extend(x[p] - x[sampled])
            used += 1
    if not differences:
        raise ValueError("No usable labelled pairs")
    x = np.asarray(differences)
    w = np.zeros(x.shape[1])
    for _ in range(20):
        probability = 1 / (1 + np.exp(np.clip(x @ w, -40, 40)))
        gradient = x.T @ probability - 5 * w
        curvature = (x.T * (probability * (1 - probability))) @ x + 5 * np.eye(len(w))
        step = np.linalg.solve(curvature, gradient)
        w += step
        if np.linalg.norm(step) < 1e-7:
            break
    # Do not let locale imbalance in the labels penalize an official source.
    w[0] = max(0.0, w[0])
    w[18 + PATHS.index("/ja/")] = max(0.0, w[18 + PATHS.index("/ja/")])
    target.write_text(
        json.dumps(dict(version=1, queries=used, pairs=len(x), mined=mined, weights=w.round(7).tolist()), indent=2)
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    import sys

    fit(
        Path(sys.argv[1]),
        Path(sys.argv[2]),
        int(sys.argv[3]) if len(sys.argv) > 3 else 0,
        mine="--mine" in sys.argv[4:],
    )
