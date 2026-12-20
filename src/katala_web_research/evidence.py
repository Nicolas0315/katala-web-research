"""Product-scoped sparse retrieval for unsegmented Japanese and API identifiers."""

import math
import os
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from .archive import Archive
from .japanese import LEXICON, PRODUCTS, profile
from .models import SearchResult

_WORD = re.compile(r"[一-龥々]{2,}|[ァ-ヶー]{2,}|[a-z][a-z0-9_]{2,}")
_SKIP = set(
    "方法 確認 表示 意味 設定 使い 指定 場合 処理 使用 利用 可能 一覧 実行 取得 説明 サンプル コード オブジェクト 文字列 関数 メソッド".split()
)


def tokens(text: str) -> Counter[str]:
    result: Counter[str] = Counter()
    for word in _WORD.findall(unicodedata.normalize("NFKC", text).lower()):
        if word in PRODUCTS or word in _SKIP:
            continue
        if len(word) <= 40:
            result[word] += 1
        if not word.isascii() and len(word) > 2:
            size = 2 if word[0] >= "一" else 3
            if len(word) > size:
                result.update(word[i : i + size] for i in range(len(word) - size + 1))
    return result


def build(archive: Path, directory: Path) -> None:
    import tempfile

    prefixes = sorted(set("https://" + v for v in PRODUCTS.values()), key=len, reverse=True)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        path = Path(tmp) / "terms.sqlite"
        with closing(sqlite3.connect(path)) as out, closing(Archive(archive, read_only=True)) as db:
            out.execute("CREATE TABLE terms(scope, word, postings, PRIMARY KEY(scope,word)) WITHOUT ROWID")
            out.execute("CREATE TABLE docs(id INTEGER PRIMARY KEY, url TEXT)")
            for prefix in prefixes:
                postings: dict[str, list[str]] = defaultdict(list)
                count = 0
                for i, url, title, text in db.conn.execute(
                    "SELECT id,url,title,substr(content,1,16000) FROM pages WHERE url>=? AND url<?",
                    (prefix, prefix[:-1] + "0"),
                ):
                    count += 1
                    out.execute("INSERT OR IGNORE INTO docs VALUES(?,?)", (i, url))
                    headline = tokens(title)
                    lead = tokens(text[:550])
                    body = tokens(text)
                    for word in body.keys() | headline.keys():
                        weight = 1 + min(body[word], 4) + 4 * (word in lead) + 8 * (word in headline)
                        postings[word].append(f"{i}:{weight}")
                out.executemany(
                    "INSERT INTO terms VALUES(?,?,?)",
                    (
                        (prefix, w, " ".join(v))
                        for w, v in sorted(postings.items())
                        if len(v) <= max(12, min(400, count // 3))
                    ),
                )
                out.commit()
        path.replace(directory / "terms.sqlite")


def query_terms(query: str) -> dict[str, float]:
    # Keep literal evidence independent of the first intent predicted by the rules.
    weights = dict.fromkeys(tokens(query), 1.0)
    for ja, en in LEXICON.items():
        if ja in query:
            for word in tokens(en):
                weights.setdefault(word, 0.40)
    if os.getenv("KWR_TRANSLATE") != "0":
        for word in tokens(" ".join(profile(query)[2][:3])):
            weights[word] = max(weights.get(word, 0), 0.65)
    return weights


def find(db: Archive, query: str, directory: Path) -> list[SearchResult]:
    path = directory / "terms.sqlite"
    key = profile(query)[0]
    if not path.is_file() or not key or os.getenv("KWR_TERMS") == "0":
        return []
    prefix = "https://" + PRODUCTS[key]
    scores: Counter[int] = Counter()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        for word, weight in list(query_terms(query).items())[:40]:
            row = conn.execute("SELECT postings FROM terms WHERE scope=? AND word=?", (prefix, word)).fetchone()
            if not row:
                continue
            ids = row[0].split()
            idf = math.log1p(100 / len(ids)) * min(len(word), 5) ** 0.5
            for pair in ids:
                i, strength = pair.split(":")
                scores[int(i)] += weight * idf * math.sqrt(int(strength))
        results: list[SearchResult] = []
        for i, score in scores.most_common(16):
            url = conn.execute("SELECT url FROM docs WHERE id=?", (i,)).fetchone()[0]
            row = db.conn.execute(
                "SELECT title,substr(content,1,480) FROM pages WHERE id=? AND url=?", (i, url)
            ).fetchone()
            if row and url.startswith(prefix):
                results.append(
                    SearchResult(
                        url=url,
                        title=row[0],
                        snippet=row[1],
                        source="sparse",
                        rank=len(results) + 1,
                        metadata={"term_score": round(score, 4)},
                    )
                )
        return results


if __name__ == "__main__":
    import sys

    build(Path(sys.argv[1]), Path(sys.argv[2]))
