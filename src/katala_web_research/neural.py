"""Optional local Ruri and GPU reranker. Only resolve URLs in the active archive."""

import json
import math
import socket
from contextlib import closing
from pathlib import Path

from .archive import Archive
from .models import SearchResult


def fetch(endpoint: str, query: str, prefix: str, mode: str) -> list:
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(5)
        client.connect(endpoint)
        client.sendall(json.dumps([query, prefix, mode], ensure_ascii=False).encode() + b"\n")
        with client.makefile("rb") as reader:
            rows = json.loads(reader.readline(65536))
    if not isinstance(rows, list) or len(rows) > 16:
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
