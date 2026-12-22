"""Optional, archive-backed Japanese intent search over a local Unix socket."""

import json
import math
import re
import socket
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from . import operations
from .archive import Archive
from .japanese import PRODUCTS, identifiers
from .models import SearchResult

SUPPORTED = {"numpy", "rust", "linux", "docker", "javascript", "mdn", "css", "ブラウザ"}
MAX_RESPONSE = 256 * 1024


def eligible(key: str, query: str) -> bool:
    if key not in SUPPORTED or not re.search("[ぁ-ん]", query):
        return False
    # The existing engine handles identifiers, CLI selectors and mixed-product questions.
    return all(token.lower() in {key, "js" if key == "mdn" else key} for token in identifiers(query))


def exchange(endpoint: str, key: str, query: str, *, audit: bool = False) -> dict:
    prefix = "https://" + PRODUCTS[key]
    payload = {
        "host": urlsplit(prefix).hostname,
        "query": query,
        "audit": audit,
    }
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(2.0)
        connection.connect(endpoint)
        connection.sendall(json.dumps(payload, ensure_ascii=False).encode() + b"\n")
        with connection.makefile("rb") as stream:
            raw = stream.readline(MAX_RESPONSE)
    if not raw.endswith(b"\n"):
        raise ValueError("Truncated intent response")
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("hits"), list) or not 1 <= len(data["hits"]) <= 16:
        raise ValueError("Invalid intent response")
    return data


def resolve(
    archive: Path, key: str, query: str, data: dict, local: list[SearchResult] | None = None
) -> list[SearchResult]:
    prefix = "https://" + PRODUCTS[key]
    hits: list[SearchResult] = []
    corroborated = {hit.url: i for i, hit in enumerate((local or [])[:5], 1)}
    seen = set()
    with closing(Archive(archive, read_only=True)) as db:
        for item in data["hits"]:
            if not isinstance(item, dict):
                raise ValueError("Invalid intent hit")
            url = item["url"]
            score = float(item["score"])
            logit = item.get("logit")
            if (
                not isinstance(url, str)
                or not url.startswith(prefix)
                or url in seen
                or not math.isfinite(score)
                or (logit is not None and not math.isfinite(float(logit)))
            ):
                raise ValueError("Invalid intent page")
            seen.add(url)
            row = db.conn.execute("SELECT title,substr(content,1,480) FROM pages WHERE url=?", (url,)).fetchone()
            if row is None:
                raise ValueError("Index and archive differ")
            rank = len(hits) + 1
            ranks = {"intent35": rank}
            if url in corroborated:
                ranks["rustxng"] = corroborated[url]
            hits.append(
                SearchResult(
                    url=url,
                    title=row[0],
                    snippet=row[1],
                    source="intent35",
                    rank=rank,
                    score=score + (0.3 / ranks["rustxng"] if "rustxng" in ranks else 0.0),
                    metadata={"engine_ranks": ranks, "intent_score": score, "gpu_logit": logit},
                )
            )
    hits.sort(key=lambda h: -h.score)
    for i, h in enumerate(hits, 1):
        h.rank = i
        h.score = 1.0 / i
    # The read-only blocklist still applies to explicit GUI requests.
    gui = key == "docker" and re.search("画面から|画面上|管理画面|画面で|コマンド.*使わず", query)
    operations.apply(query, hits, prefer_cli=not gui)
    if not hits:
        raise ValueError("No applicable intent results")
    return hits[:5]
