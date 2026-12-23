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
AUTO_PREFIXES = tuple(sorted({"https://" + PRODUCTS[k] for k in SUPPORTED}))
LOCAL_BONUS = 0.3
MAX_RESPONSE = 256 * 1024


# Also accept goals written as dictionary forms and compact Japanese action nouns.
# Topic confidence is evaluated separately by the local worker.
_GOAL_END = re.compile(
    r"(?:する|を[^。！？?!]{1,36}(?<!で|ま)[うくぐすつぶむる]"
    r"|を(?:[^。！？?!]{1,28}(?:に|へ|で|から|して|めて|だけ|ずに|ごとに))?(?:[一-龥々]{2,5}|[ァ-ヶー]{3,})"
    r"|[をのにで][^。！？?!]{0,28}(?:確認|設定|表示|取得|追加|作成|更新|保存|削除|変更|計算|変換|出力"
    r"|検出|検証|判定|監視|実行|検索|一覧|比較|移動|分割|集計|抽出|読み込み|書き込み|並べ替え"
    r"|生成|登録|管理|参照|接続|解除|開始|終了|追跡|把握|利用|列挙|通知|区別|計測|制限|解放|破棄"
    r"|アクセス|テスト|ダウンロード|アップロード|[一-龥]{2,4}化))"
    r"[。？！?! ]*\Z"
)


def unnamed(query: str) -> bool:
    """Restrict implicit routing to Japanese operation requests without identifiers."""
    return (
        7 <= len(query) <= 500
        and bool(re.search("[ぁ-ん]", query))
        and bool(
            re.search(
                "たい|ほしい|欲しい|方法|手順|やり方|できる|ますか|でしょうか|には|教えて|するとき|する時|られる|可能"
                "|調べる|取得する|ください|どうすれば|良いですか|よいですか",
                query,
            )
            or _GOAL_END.search(query)
        )
        and not identifiers(query)
        and not re.search(r"[A-Za-zａ-ｚＡ-Ｚ/\\\x00-\x1f]", query)
    )


class Abstained(Exception):
    """No supported documentation family had sufficient evidence."""


def eligible(key: str, query: str) -> bool:
    if key not in SUPPORTED or not re.search("[ぁ-ん]", query):
        return False
    # The existing engine handles identifiers, CLI selectors and mixed-product questions.
    return all(token.lower() in {key, "js" if key == "mdn" else key} for token in identifiers(query))


def exchange(endpoint: str, key: str, query: str, *, audit: bool = False) -> dict:
    payload = {
        "host": "auto" if not key else urlsplit("https://" + PRODUCTS[key]).hostname,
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
    if not key and data == {"hits": [], "abstained": True}:
        raise Abstained
    if not isinstance(data, dict) or not isinstance(data.get("hits"), list) or not 1 <= len(data["hits"]) <= 16:
        raise ValueError("Invalid intent response")
    return data


def competitive(data: dict) -> bool:
    """Only a neighbouring gap at most as large as the maximum bonus can change the sort."""
    hits = data["hits"]
    if any(not isinstance(hit, dict) for hit in hits):
        raise ValueError("Invalid intent hit")
    return any(float(a["score"]) - float(b["score"]) <= LOCAL_BONUS for a, b in zip(hits, hits[1:]))


def resolve(
    archive: Path,
    key: str,
    query: str,
    data: dict,
    local: list[SearchResult] | None = None,
    *,
    source: str = "intent35",
) -> list[SearchResult]:
    if data.get("mode", "intent35") != source or (not key and source != "intent36"):
        raise ValueError("Unexpected intent worker version")
    prefix = ("https://" + PRODUCTS[key],) if key else AUTO_PREFIXES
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
            ranks = {source: rank}
            if url in corroborated:
                ranks["rustxng"] = corroborated[url]
            hits.append(
                SearchResult(
                    url=url,
                    title=row[0],
                    snippet=row[1],
                    source=source,
                    rank=rank,
                    score=score + (LOCAL_BONUS / ranks["rustxng"] if "rustxng" in ranks else 0.0),
                    metadata={
                        "engine_ranks": ranks,
                        "intent_score": score,
                        "gpu_logit": logit,
                    },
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
