"""Reserve neglected retrieval routes and learn a shortlist from the CPU pool."""

import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from .models import SearchResult
from .rank_delta import features
from .section_terms import generation

RUST = (
    ("fs", "ファイル|フォルダ|ディレクトリ|シンボリックリンク"),
    ("io", "読み書き|入力|出力|バッファ|ストリーム"),
    ("sync", "共有|排他|同期|ロック"),
    ("thread", "スレッド"),
    ("net", "通信|接続|ソケット|アドレス"),
    ("process", "子プロセス|外部プログラム|終了コード"),
    ("env", "環境変数|作業ディレクトリ|起動引数"),
    ("iter", "反復|イテレータ|順に"),
    ("time", "時刻|経過時間|期間"),
    ("ptr", "ポインタ|メモリ領域"),
    ("str", "文字列|文字境界"),
    ("path", "パス|拡張子"),
    ("trait.", "実装|振る舞い|独自の型|型に|特性"),
    ("struct.", "保持|格納|管理|構造体"),
    ("macro.", "コンパイル時|マクロ"),
    ("enum.", "列挙|種別|種類"),
    ("fn.", "取得|生成|読み取|変換|削除|書き込"),
)


def hints(q: str) -> list[str]:
    return [k if k.endswith(".") else f"/{k}/" for k, p in RUST if re.search(p, q)] if "rust" in q.lower() else []


def reserve(ordered: list[SearchResult], pool: list[SearchResult], keys: list[str]) -> None:
    used = {h.url for h in pool}
    slots = [
        i for i in range(len(pool) - 1, 39, -1) if not protected(pool[i]) and not pool[i].metadata.get("phrase_score")
    ][:6]

    def priority(h: SearchResult) -> float:
        ranks = h.metadata["engine_ranks"]
        return sum(1 / (1 + r) for r in ranks.values() if r > 0) + (0.18 if any(k in h.url for k in keys) else 0)

    for h in sorted((x for x in ordered if x.url not in used), key=priority, reverse=True):
        if not slots or priority(h) < 0.14:
            break
        if h.url not in used:
            pool[slots.pop(0)] = h
            used.add(h.url)


def protected(h: SearchResult) -> bool:
    m = h.metadata
    return bool(m.get("operation_target") or m.get("route_target") or "target" in m["engine_ranks"])


def vector(keys: list[str], url: str, score: float, m: dict[str, Any], rank: int) -> list[float]:
    return [
        *features(m),
        score,
        1 / rank,
        1 / math.sqrt(m["cpu_rank"]),
        float(rank <= 5),
        *(
            float(m.get(k) or 0)
            for k in (
                "section_cosine",
                "ruri",
                "phrase_score",
                "operation_bonus",
                "focus_bonus",
                "gpu_logit",
                "term_score",
                "rrf_score",
                "vector_support",
            )
        ),
        float(sum(k in url for k in keys)),
        float("/os/" in url),
        float("/arch/" in url),
        float("/reference/cli/" in url),
        float("/std/" in url and "/fn." in url),
    ]


WIDTH = len(vector([], "", 0, {"cpu_rank": 1, "engine_ranks": {}}, 1))


@lru_cache(maxsize=2)
def load(path: Path, version: tuple[int, int, int]) -> list[float]:
    w = json.loads(path.read_text())
    if not isinstance(w, list) or len(w) != WIDTH or not all(type(v) in (float, int) and math.isfinite(v) for v in w):
        raise ValueError("Invalid shortlist weights")
    return w


def rerank(q: str, hits: list[SearchResult], root: Path) -> None:
    pool = [h for h in hits[:64] if "cpu_rank" in h.metadata]
    if len(pool) < 6 or pool != hits[: len(pool)] or any(protected(h) for h in pool):
        return
    path = root / "selection33.json"
    weights = load(path, generation(path))
    keys = hints(q)
    scores = [h.score for h in pool]
    values = [
        sum(a * b for a, b in zip(weights, vector(keys, h.url, h.score, h.metadata, i), strict=True))
        for i, h in enumerate(pool, 1)
    ]
    order = sorted(range(len(pool)), key=lambda i: -values[i])
    for i, j in enumerate(order):
        h = pool[j]
        h.metadata["selection33"] = values[j]
        h.rank = i + 1
        h.score = scores[i]
        hits[i] = h
