"""Compare learned and operation-based scores on one bounded CPU pool."""

import re

from .archive import Archive
from .models import SearchResult

ROUTES = {
    "rust": (
        ("バイト|読み込|読み出", "io/trait.Read"),
        ("書き込|書き出", "io/trait.Write"),
        ("読み取|読み込|行ごと", "io/trait.BufRead"),
        ("反復|繰り返|順に", "iter/trait.Iterator"),
        ("変換", "convert/trait.From"),
        ("比較", "cmp/trait.PartialOrd"),
        ("大きさ|サイズ|アライメント|整列", "mem/fn.align_of"),
    ),
    "linux": (
        ("競合|圧力|停止時間|資源不足", "accounting/psi"),
        ("グループ.*制限|資源.*制限", "admin-guide/cgroup-v2"),
        ("メモリ不足", "mm/oom"),
        ("負荷|使用率", "filesystems/proc"),
    ),
}


def related(db: Archive, key: str, text: str) -> list[SearchResult]:
    root = "https://doc.rust-lang.org/std/" if key == "rust" else "https://docs.kernel.org/"
    results: list[SearchResult] = []
    for pattern, path in ROUTES.get(key, ()):
        if re.search(pattern, text):
            url = root + path + ".html"
            row = db.conn.execute("SELECT title FROM pages WHERE url=?", (url,)).fetchone()
            if row:
                results.append(SearchResult(url=url, title=row[0], source="related", rank=len(results) + 1))
    return results


def reserve(ordered: list[SearchResult], pool: list[SearchResult]) -> list[SearchResult]:
    """Protect direct targets and make room for underrepresented retrieval paths."""
    used = {h.url for h in pool}
    protected = {h.url for h in pool if "target" in h.metadata["engine_ranks"]}
    slots = [i for i in reversed(range(16, len(pool))) if pool[i].url not in protected][:4]
    seen = set()
    for h in ordered:
        if not slots:
            break
        if h.url in used:
            continue
        ranks = h.metadata["engine_ranks"]
        routes = sorted(k for k, r in ranks.items() if r <= 3 and k not in seen)
        if routes:
            seen.add(routes[0])
            used.add(h.url)
            pool[slots.pop(0)] = h
    return pool


def arbitrate(pool: list[SearchResult]) -> None:
    if not pool:
        return
    learned = max(pool, key=lambda h: h.score)
    operation = max(pool, key=lambda h: h.metadata["operation_score"])
    if learned is operation or learned.metadata.get("route_target"):
        return

    def evidence(h: SearchResult) -> float:
        m = h.metadata
        return float(
            m["object_match"] * m["action_match"]
            - m["action_conflict"]
            - m["constraint_conflict"]
            + min(1, m.get("focus_bonus", 0) / 10)
        )

    if evidence(operation) > evidence(learned) + 0.25:
        operation.score = learned.score + 0.9
        operation.metadata["intent_promoted"] = True


def budget(pool: list[SearchResult]) -> int:
    if len(pool) < 2 or pool[0].score - pool[1].score >= 0.85:
        return 0
    for h in pool[5:]:
        if pool[0].score - h.score <= 2 and (h.metadata.get("focus_bonus", 0) >= 7 or h.metadata.get("rescued")):
            return min(10, len(pool))
    return min(5, len(pool))


def guarded(pool: list[SearchResult], prefix: str) -> None:
    """Restrict operation overrides to strong array evidence and near ties."""
    if len(pool) < 2 or prefix != "https://numpy.org/doc/":
        return
    leader, runner = sorted(pool, key=lambda h: -h.score)[:2]
    if leader.metadata.get("route_target") or leader.score - runner.score > 1.5:
        return
    candidate = max(pool, key=lambda h: h.metadata["operation_score"])
    if candidate is not runner or runner.metadata.get("focus_bonus", 0) < 7:
        return
    arbitrate([leader, runner])
