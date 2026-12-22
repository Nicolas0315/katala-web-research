"""Optional local Ruri and GPU reranker. Only resolve URLs in the active archive."""

import json
import math
import os
import socket
import time
from concurrent.futures import Future
from contextlib import closing
from pathlib import Path

from . import dispatch, diverse
from .archive import Archive
from .models import SearchResult
from .sections import SectionQuery


def fetch(endpoint: str, query: str, prefix: str, mode: str | list[list[str]]) -> list:
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(5)
        client.connect(endpoint)
        request: list[object] = [query, prefix, mode]
        if os.getenv("KWR_WORKER_TIMING") == "1":
            request.append(time.monotonic_ns())
        client.sendall(json.dumps(request, ensure_ascii=False).encode() + b"\n")
        with client.makefile("rb") as reader:
            rows = json.loads(
                reader.readline(
                    393216
                    if mode == "purpose34"
                    else 262144
                    if mode == "hybrid22"
                    else 131072
                    if mode in ("tasks19", "meaning20", "list21")
                    else 65536
                )
            )
    if not isinstance(rows, list) or len(rows) > (
        576
        if mode == "purpose34"
        else 384
        if mode == "hybrid22"
        else 192
        if mode in ("tasks19", "meaning20", "list21")
        else 96
        if mode in ("recall", "hybrid18")
        else 32
        if mode == "goals"
        else 16
    ):
        raise ValueError("Invalid local response")
    for url, score, logit in rows:
        if (
            not isinstance(url, str)
            or not url.startswith(prefix)
            or not math.isfinite(score)
            or (logit is not None and not math.isfinite(logit))
        ):
            raise ValueError("Invalid model output")
    return rows


def resolve(archive: Path, rows: list) -> list[SearchResult]:
    hits: list[SearchResult] = []
    with closing(Archive(archive, read_only=True)) as db:
        for url, score, logit in rows:
            page = db.conn.execute("SELECT title,substr(content,1,480) FROM pages WHERE url=?", (url,)).fetchone()
            if page:
                hits.append(
                    SearchResult(
                        url=url,
                        title=page[0],
                        snippet=page[1],
                        source="ruri",
                        rank=len(hits) + 1,
                        metadata={"ruri": score, "gpu_logit": logit},
                    )
                )
    return hits


def boost(hits: list[SearchResult], extra: list[SearchResult]) -> None:
    by_url = {h.url: h for h in extra}
    for h in hits:
        if h.url in by_url:
            source = by_url[h.url]
            h.metadata.update(source.metadata)
            logit = source.metadata["gpu_logit"]
            h.score += 3.0 / math.sqrt(source.rank)
            if logit is not None:
                h.score += min(10, max(0, (logit + 2) * 1.4))
    hits.sort(key=lambda h: -h.score)
    for i, h in enumerate(hits, 1):
        h.rank = i


def rerank(
    endpoint: str, query: str, prefix: str, hits: list[SearchResult], archive: Path, context: SectionQuery, mode: str
) -> None:
    """Score a shared shortlist. Keep section evidence local to this request."""
    chosen = []
    pairs = []
    offsets = []
    candidates = hits
    if mode in ("tasks19", "meaning20", "list21"):
        pool = [h for h in hits if "cpu_rank" in h.metadata and h.url.startswith(prefix)]
        choose = dispatch.contenders if pool and pool[0].metadata.get("dispatch28") else diverse.contenders
        candidates = choose(pool, pool[0].metadata.get("gpu_limit", 6)) if pool else []
    elif mode in diverse.MODES and mode not in (
        "contiguous",
        "focused",
        "goals",
        "recall",
        "preference",
        "hybrid18",
        "tasks19",
    ):
        pool = [h for h in hits if "cpu_rank" in h.metadata and h.url.startswith(prefix)]
        candidates = diverse.choose(pool, pool[0].metadata.get("gpu_limit", 8)) if pool else []
    with closing(Archive(archive, read_only=True)) as db:
        for hit in candidates:
            if mode not in ("1", "intro") and "pool_rank" not in hit.metadata:
                continue
            if not hit.url.startswith(prefix):
                continue
            lo, length = 0, 0
            if mode != "intro":
                span = context.locate(hit.url)
                if span:
                    lo, end = span
                    length = min(end - lo, 180)
            row = db.conn.execute(
                "SELECT substr(content,?,?) FROM pages WHERE url=?", (lo + 1, length, hit.url)
            ).fetchone()
            if row is None:
                continue
            chosen.append(hit)
            pairs.append([hit.url, " ".join(row[0].split())])
            offsets.append(lo if length else None)
            if len(chosen) >= min(12, hit.metadata.get("gpu_limit", 8)):
                break
    if not chosen:
        return
    before = time.perf_counter()
    if mode == "preference":
        rows = fetch(endpoint, query, prefix, pairs[:4])
        if len(pairs) > 4 and all(isinstance(r[2], (float, int)) for r in rows):
            logits = sorted((r[2] for r in rows), reverse=True)
            if len(logits) > 1 and logits[0] - logits[1] < 1.0:
                rows.extend(fetch(endpoint, query, prefix, pairs[4:]))
            else:
                chosen = chosen[:4]
                offsets = offsets[:4]
    else:
        rows = fetch(endpoint, query, prefix, pairs)
    elapsed = (time.perf_counter() - before) * 1000
    if [row[0] for row in rows] != [h.url for h in chosen] or any(r[2] is None for r in rows):
        raise ValueError("Incomplete fused response")
    for i, (hit, row, start) in enumerate(zip(chosen, rows, offsets, strict=True), 1):
        if mode in ("focused", "goals", "recall", "preference", "hybrid18", "tasks19", "meaning20", "list21"):
            hit.metadata["rerank_rpc_ms"] = round(elapsed, 3)
        hit.metadata.update(gpu_logit=row[2], gpu_input_rank=i, gpu_section_start=start)
        hit.score += (6 if mode in ("preference", "hybrid18", "tasks19", "meaning20", "list21") else 12) / (
            1 + math.exp(-min(30, max(-30, row[2])))
        )
    hits.sort(key=lambda h: ("pool_rank" not in h.metadata, -h.score))
    for rank, hit in enumerate(hits, 1):
        hit.rank = rank


def resolve_pair(archive: Path, rows: list, *, prepared: bool = False) -> tuple[list[SearchResult], list[SearchResult]]:
    """Materialize both rankings from a single read of each distinct URL."""
    if not rows:
        return [], []
    if len(rows) % 2 or len(rows) > 384:
        raise ValueError("Invalid dual ranking")
    urls = list(dict.fromkeys(row[0] for row in rows))
    from .focus import projection

    pages = projection(archive) if prepared else None
    if pages is None:
        with closing(Archive(archive, read_only=True)) as db:
            pages = {
                u: (t, s)
                for u, t, s in db.conn.execute(
                    "SELECT url,title,substr(content,1,480) FROM pages WHERE url IN (SELECT value FROM json_each(?))",
                    (json.dumps(urls),),
                )
            }

    def resolve_group(group: list, source: str, key: str) -> list[SearchResult]:
        hits: list[SearchResult] = []
        for u, score, logit in group:
            if u in pages:
                t, s = pages[u]
                hits.append(
                    SearchResult(
                        url=u,
                        title=t,
                        snippet=s,
                        source=source,
                        rank=len(hits) + 1,
                        metadata={key: score, "gpu_logit": logit} if source == "ruri" else {key: score},
                    )
                )
        return hits

    mid = len(rows) // 2
    return resolve_group(rows[:mid], "ruri", "ruri"), resolve_group(rows[mid:], "tasks", "goal_similarity")


def resolve_pending(
    archive: Path, pending: Future[list], prepared: bool = False
) -> tuple[list[SearchResult], list[SearchResult]]:
    return resolve_pair(archive, pending.result(), prepared=prepared)


def resolve_purpose(
    archive: Path, pending: Future[list], goals: list[SearchResult]
) -> tuple[list[SearchResult], list[SearchResult]]:
    rows = pending.result()
    if len(rows) % 3 or len(rows) > 576:
        raise ValueError("Invalid purpose response")
    n = len(rows) // 3
    primary, secondary = resolve_pair(archive, rows[: 2 * n], prepared=True)
    extra, _ = resolve_pair(archive, rows[2 * n :] * 2, prepared=True)
    for h in extra:
        h.source = "purpose34"
        h.metadata = {"purpose34_similarity": h.metadata["ruri"]}
    goals.extend(extra)
    return primary, secondary
