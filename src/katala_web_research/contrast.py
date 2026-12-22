"""Learned pairwise preference with separate object, operation and constraint evidence."""

import math
import re
from functools import lru_cache
from urllib.parse import unquote

from . import focused
from .models import SearchResult
from .section_terms import TERMS

CONDITIONS = """
without せず しない なし without
only だけ のみ only
all すべて 全て 全体 all
first 先頭 最初 first
last 末尾 最後 last
before 事前 前に before
after 後に 完了後 after
async 非同期 async
sync 同期的 synchronous
reverse 逆順 逆に 反転 reverse
ascending 昇順 ascending
descending 降順 descending
horizontal 横方向 水平 horizontal
vertical 縦方向 垂直 vertical
local ローカル 手元 local
remote リモート 遠隔 remote
upper 上限 最大 maximum
lower 下限 最小 minimum
multiple 複数 まとめて multiple
single 一つ 単一 single
axis 軸 axis
rows 行方向 rows
column 列方向 column
integer 整数 integer
float 浮動小数 float
complex 複素 complex
real 実数 real
negative 負の negative
positive 正の positive
automatic 自動 automatic
recursive 再帰 recursive
"""
RULES = [r.split() for r in CONDITIONS.strip().splitlines()]
OPPOSITES = [
    ("first", "last"),
    ("before", "after"),
    ("async", "sync"),
    ("ascending", "descending"),
    ("horizontal", "vertical"),
    ("local", "remote"),
    ("upper", "lower"),
    ("single", "multiple"),
    ("real", "complex"),
    ("positive", "negative"),
]
ROUTES = ("semantic", "ruri", "definition", "chunks", "concept", "sparse", "cli", "rustxng", "identifier", "archive")


def constraints(s: str) -> set[str]:
    words = set(re.findall("[a-z]+", s.lower()))
    return {k for k, *vals in RULES if k in words or any((v in words if v.isascii() else v in s) for v in vals)}


def grams(text: str) -> set[str]:
    return {w[i : i + 2] for w in re.findall("[一-龥ァ-ヶー]{2,}", text) for i in range(len(w) - 1)}


def query_features(q: str) -> tuple[set[str], ...]:
    obj, act = focused.parse(q)
    terms = {w for key, *values in TERMS if key in q for w in values}
    return obj, act, constraints(q), grams(q), terms


@lru_cache(maxsize=32768)
def document(url: str, title: str, desc: str) -> tuple[set[str], ...]:
    slug = unquote(url.rstrip("/").rsplit("/", 1)[-1]).removesuffix(".html")
    label = re.sub("([a-z])([A-Z])", r"\1 \2", slug) + " " + title[:64]
    body = label + " " + desc[:260]
    words = set(re.findall("[a-z]+", body.lower()))
    words.update(w[:-1] for w in list(words) if w.endswith("s"))
    return focused.labels(url, label), constraints(body), grams(label), grams(body), words


def features(q: tuple[set[str], ...], h: SearchResult, desc: str) -> list[float]:
    obj, act, limits, jp, terms = q
    labels, cond, title, body, words = document(h.url, h.title, desc)
    m = h.metadata
    ranks = m["engine_ranks"]
    target = len(obj & labels) / max(1, len(obj))
    verb = len(act & labels) / max(1, len(act))
    match = len(limits & cond) / max(1, len(limits))
    conflict = any(
        (a in limits and b in cond and a not in cond) or (b in limits and a in cond and b not in cond)
        for a, b in OPPOSITES
    )
    return [
        h.score / 15,
        m.get("object_match", 0),
        m.get("action_match", 0),
        m.get("action_conflict", 0),
        target,
        verb,
        target * verb,
        match,
        float(conflict),
        target * match,
        len(jp & title) / max(1, len(jp)),
        len(jp & body) / max(1, len(jp)),
        len(terms & labels) / max(1, len(terms)),
        len(terms & words) / max(1, len(terms)),
        m.get("scope", 0),
        m.get("concept", 0) / 20,
        m.get("pairwise_score", 0) / 10,
        m.get("intent_score", 0) / 4,
        m.get("cli_score", 0),
        len(ranks) / 6,
        *[1 / math.sqrt(ranks[k]) if k in ranks else 0.0 for k in ROUTES],
    ]


WEIGHTS: list[float] = [
    0.856074,
    1.040939,
    0.405566,
    0.26749,
    0.014115,
    0.390079,
    0.567235,
    0.142294,
    -0.412079,
    -0.113523,
    -0.843073,
    -0.551217,
    -0.518086,
    0.951181,
    0.972533,
    0.039876,
    0.238922,
    1.430386,
    -0.291363,
    1.750709,
    0.477753,
    1.400119,
    -0.394279,
    -0.316713,
    0.489855,
    0.321396,
    -0.268321,
    0.067167,
    -0.330958,
    -0.223001,
]


DOMAIN_TERMS = """配列 array
形状 shape
次元 dimension dimensional
上三角 upper triangular
下三角 lower triangular
対角 diagonal
区間 interval
範囲 range
営業日 business day
休日 holiday
日時 datetime
二進 binary
基数 base
表現 representation
表示 print display
共有 share shares
ビット bit bitwise bits
反転 invert reverse
論理 logical
排他的 exclusive xor
累積 cumulative
合計 sum
積 product
分散 variance
標準偏差 standard deviation
標本 sample
多項式 polynomial
係数 coefficients
統計 statistics
等しい equal
比較 compare
要素 element
真偽 boolean
浮動小数 floating float
変換 convert cast
型 type dtype
並べ替 sort
桁 digit precision
指数 exponential exponent
対数 logarithm log
重複 unique duplicate
添字 indices index
複素 complex
絶対 absolute
虚部 imaginary
無限 infinity
小数 decimal
剰余 remainder
逆数 reciprocal
軸 axis axes
ベクトル vector
反復 iterator iteration
引数 argument
借用 borrow borrowing
所有 ownership
寿命 lifetime
列挙 enum enums
パターン pattern patterns
非同期 async futures
予約語 keyword keywords
演算子 operator operators
実装 implementation implement
自動実装 derive derivable
実験的 unstable nightly
開発版 nightly
参照 reference references
例外 error panic
構造体 struct structs
可変 mutable
並行 concurrency
文書 documentation
慣習 convention conventions
最適化 optimization
依存関係 dependencies
検査 check testing
呼び出 call
関数 function functions
パッケージ package packages
標準 standard
文字列 string strings"""
VOCAB = [line.split() for line in DOMAIN_TERMS.splitlines()]


@lru_cache(maxsize=4)
def index(prefix: str, filename: str, version: tuple[int, int, int]) -> dict[str, list[tuple[str, str]]]:
    from pathlib import Path

    from .section_terms import catalog

    result: dict[str, list[tuple[str, str]]] = {}
    for u, title in catalog(Path(filename)):
        if not u.startswith(prefix):
            continue
        leaf = u.rsplit("/", 1)[-1].removesuffix(".html")
        for w in set(re.findall("[a-z]+", (leaf + " " + title.split(" — ")[0][:70]).lower())):
            result.setdefault(w, []).append((u, title))
    return result


def domain(query: str, prefix: str, filename: str) -> list[SearchResult]:
    from collections import defaultdict
    from pathlib import Path

    from .section_terms import generation

    terms = {w for key, *words in VOCAB if key in query for w in words}
    data = index(prefix, filename, generation(Path(filename)))
    scores: dict[tuple[str, str], float] = defaultdict(float)
    for term in sorted(terms):
        matches = data.get(term, [])
        for doc in matches:
            scores[doc] += 1 / math.sqrt(len(matches))
    return [
        SearchResult(url=u, title=t, source="domain", rank=i)
        for i, ((u, t), _) in enumerate(sorted(scores.items(), key=lambda item: -item[1])[:40], 1)
    ]


def apply(query: str, pool: list[SearchResult], docs: dict[str, str], *, specialized: bool = False) -> int:
    from .domain_offsets import OFFSETS
    from .japanese import PRODUCTS, profile

    offsets = OFFSETS.get(PRODUCTS.get(profile(query)[0], "")) if specialized else None
    q = query_features(query)
    for h in pool:
        x = features(q, h, docs.get(h.url, ""))
        preference = sum(a * b for a, b in zip(x, WEIGHTS, strict=True))
        m = h.metadata
        if offsets:
            delta = sum(a * b for a, b in zip(x, offsets, strict=True))
            preference += delta
            m["domain_score"] = round(delta, 5)
        m.update(preference=round(preference, 5), constraint_match=x[7], constraint_conflict=x[8])
        position = m["engine_ranks"].get("domain")
        h.score = 0.3 * h.score + 3.2 * preference + (5 / math.sqrt(position) if position else 0)
    pool.sort(key=lambda h: -h.score)
    if len(pool) < 2:
        return 0
    gap = pool[0].score - pool[1].score
    if specialized:
        return min(len(pool), 4) if gap < 1.1 else 0
    return min(len(pool), 8 if gap < 0.55 else 4 if gap < 1.4 else 0)
