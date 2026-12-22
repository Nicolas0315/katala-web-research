"""Match Japanese object phrases separately from actions and constraints."""

import math
import re
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from . import title_index
from .archive import Archive
from .models import SearchResult
from .section_terms import generation

ACTIONS = (
    ("取得|読み取|知りたい|確認|調べ", "取得|返し|返す|示す|表す|読み取|読み取り"),
    ("設定|変更|指定", "設定|変更|指定|書き込"),
    ("削除|除去|消去", "削除|除去|消去|取り除"),
    ("作成|生成|新規", "作成|生成|新しい"),
    ("発生|通知|検出|監視|イベント", "発生|通知|検出|イベント|発行"),
)
LIMITS = ("最大", "最小", "先頭", "末尾", "開始", "終了", "水平", "垂直", "読み取り専用")
ROOT = "https://developer.mozilla.org/ja/docs/Web/"


def grams(text: str) -> set[str]:
    return {
        word[i : i + n]
        for word in re.findall("[一-鿿ァ-ヶー々]{2,}", text)
        for n in (2, 3)
        for i in range(len(word) - n + 1)
    }


def evidence(query: str, body: str) -> int:
    actions = [pattern for q, pattern in ACTIONS if re.search(q, query)]
    action = int(any(re.search(p, body) for p in actions))
    constraint = sum(1 if t in body else -1 for t in LIMITS if t in query)
    if re.search("設定|変更", query) and "読み取り専用" in body and "読み取り専用" not in query:
        constraint -= 2
    return action + 2 * constraint


@lru_cache(maxsize=1)
def build(path: Path, version: tuple[int, int, int]) -> tuple[list[tuple[str, str, str]], dict[str, list[int]]]:
    docs: list[tuple[str, str, str]] = []
    index: dict[str, list[int]] = defaultdict(list)
    with closing(Archive(path, read_only=True)) as db:
        for url, title, body in db.conn.execute(
            "SELECT url,title,substr(content,1,1050) FROM pages WHERE url>=? AND url<? ORDER BY url LIMIT 15000",
            (ROOT, ROOT[:-1] + "0"),
        ):
            body = body.split("フィードバック")[-1]
            for word in grams(body):
                index[word].append(len(docs))
            docs.append((url, title, body))
    return docs, dict(index)


def lookup(path: Path, text: str) -> list[SearchResult]:
    if title_index._pending(path):
        return []
    version = generation(path)
    docs, index = build(path, version)
    if version != generation(path) or title_index._pending(path):
        return []
    scores: dict[int, float] = defaultdict(float)
    for word in sorted(grams(text)):
        ids = index.get(word, [])
        if not ids or len(ids) > 350:
            continue
        weight = math.log((1 + len(docs)) / len(ids)) * (len(word) - 1)
        for i in ids:
            scores[i] += weight
    ranked = []
    for i in sorted(scores, key=lambda j: -scores[j])[:32]:
        u, t, b = docs[i]
        score = scores[i] + 3 * evidence(text, b)
        if score >= 6:
            ranked.append((score, u, t))
    return [
        SearchResult(url=u, title=t, source="purpose31", rank=i, metadata={"phrase_score": s})
        for i, (s, u, t) in enumerate(sorted(ranked, key=lambda x: (-x[0], x[1]))[:16], 1)
    ]


def reserve(ordered: list[SearchResult], pool: list[SearchResult]) -> None:
    used = {h.url for h in pool}
    slots = [i for i in range(len(pool) - 1, 15, -1) if "target" not in pool[i].metadata["engine_ranks"]][:4]
    for h in sorted(ordered, key=lambda h: -h.metadata.get("phrase_score", 0)):
        if not slots or not h.metadata.get("phrase_score"):
            break
        if h.url not in used:
            pool[slots.pop(0)] = h
            used.add(h.url)
