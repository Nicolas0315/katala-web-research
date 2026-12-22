"""Bounded operation-purpose recall with separate shortlist and winner scores."""

from .models import SearchResult
from .selection import protected


def position(h: SearchResult) -> int:
    return int(h.metadata.get("engine_ranks", {}).get("purpose34", 10000))


def reserve(ordered: list[SearchResult], pool: list[SearchResult]) -> None:
    used = {h.url for h in pool}
    slots = [
        i
        for i in range(len(pool) - 1, 31, -1)
        if not protected(pool[i]) and position(pool[i]) > 16 and not pool[i].metadata.get("phrase_score")
    ]
    for h in sorted(ordered, key=position):
        if not slots or position(h) > 16:
            break
        if h.url not in used:
            pool[slots.pop(0)] = h
            used.add(h.url)


def apply(hits: list[SearchResult], weight: float = 0.7, leader: float = 0.3) -> None:
    pool = hits[:64]
    if not pool or any(protected(h) for h in pool[:5]):
        return
    eligible = [i for i, h in enumerate(pool) if "cpu_rank" in h.metadata and not protected(h)]
    if len(eligible) < 5 or eligible[:5] != list(range(5)):
        return

    def score(i: int, w: float) -> float:
        return 1 / (5 + i) + w / (4 + position(pool[i]))

    selected = sorted(eligible, key=lambda i: -score(i, weight))[:5]
    if 0 not in selected:
        selected[-1] = 0
    winner = max(selected, key=lambda i: score(i, leader))
    selected.remove(winner)
    selected.insert(0, winner)
    used = set(selected)
    order = selected + [i for i in eligible if i not in used]
    scores = [h.score for h in pool]
    for i, j in zip(eligible, order, strict=True):
        h = pool[j]
        h.metadata["purpose34_input"] = j + 1
        h.rank = i + 1
        h.score = scores[i]
        hits[i] = h
