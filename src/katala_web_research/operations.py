"""Disambiguate CLI targets and suppress conflicting destructive manuals on lookups."""

import re
import unicodedata
from urllib.parse import urlsplit

from .intent import parse
from .models import SearchResult

_BLOCKED = {
    "docs.docker.com": {
        "prune",
        "rm",
        "rmi",
        "remove",
        "down",
        "kill",
        "stop",
        "reset",
        "uninstall",
        "disconnect",
        "leave",
    },
    "git-scm.com": {"git-clean", "git-rm", "git-reset", "git-prune", "git-filter-branch"},
    "doc.rust-lang.org": {"cargo-clean", "cargo-uninstall", "cargo-yank", "cargo-remove"},
}


def read_only(query: str) -> bool:
    intent = parse(query)
    return intent.lookup and not intent.change


def docker_target(query: str) -> str:
    intent = parse(query)
    text = unicodedata.normalize("NFKC", query).lower()
    if "docker" not in text or not read_only(query):
        return ""
    q = intent.focus
    compose = "compose" in text or "コンポーズ" in text
    if "プロセス" in q or "process" in q:
        return "compose/top" if compose else "container/top"
    if compose:
        if "イメージ" in q:
            return "compose/images"
        if "プロジェクト" in q:
            return "compose/ls"
        if re.search("使用量|使用率|統計", q):
            return "compose/stats"
        if "ポート" in q:
            return "compose/port"
        if "ログ" in q:
            return "compose/logs"
        if "設定" in q or "構成" in q:
            return "compose/config"
        return "compose/ps" if "サービス" in q or "コンテナ" in q else ""
    if "イメージ" in q and re.search("履歴|レイヤー", q):
        return "image/history"
    if "ネットワーク" in q and "コンテナ" in q and re.search("接続|参加|所属", q):
        return "network/inspect" if q.index("ネットワーク") < q.index("コンテナ") else "container/inspect"
    if "ログ" in q and "コンテナ" in q:
        return "container/logs"
    if "ポート" in q and re.search("割り当|対応|公開|マッピン", q):
        return "container/port"
    if re.search("使用率|使用量|消費|統計", q):
        return "system/df" if re.search("ディスク|容量|ストレージ", q) else "container/stats"
    for label, kind in (
        ("ボリューム", "volume"),
        ("ネットワーク", "network"),
        ("コンテキスト", "context"),
        ("コンテナ", "container"),
        ("イメージ", "image"),
        ("サービス", "service"),
        ("ノード", "node"),
    ):
        if label == intent.target:
            if re.search("詳細|保存先|保存場所|マウント|アドレス|メタデータ|設定値|環境変数|ラベル", q):
                return kind + "/inspect"
            if re.search(r"(?:だけ|のみ|すべて|全て)(?:を|が|は)?(?:探|見つけ|見付け|洗い出|絞り込)", q):
                return kind + "/ls"
            if re.search(
                label + r"\s*(?:の?名前|名|の?id)?(?:を|の|は|が)?\s*(?:一覧|列挙|リスト|名前だけ|すべて表示)", q
            ):
                return kind + "/ls"
    return ""


def apply(query: str, hits: list[SearchResult], *, prefer_cli: bool = True) -> None:
    if not hits or not read_only(query):
        return
    target = docker_target(query) if prefer_cli else ""
    allowed = []
    for h in hits:
        u = urlsplit(h.url)
        path = u.path.rstrip("/")
        leaf = path.split("/")[-1].removesuffix(".html")
        if leaf in _BLOCKED.get(u.hostname or "", set()) and path.startswith(
            ("/reference/cli/docker/", "/docs/git-", "/cargo/commands/")
        ):
            continue
        if target and u.hostname == "docs.docker.com" and path == "/reference/cli/docker/" + target:
            h.score = max(h.score, hits[0].score + 1.5)
            h.metadata["operation_target"] = target
        allowed.append(h)
    learned = any("selection_score" in h.metadata for h in hits)
    hits[:] = sorted(allowed, key=lambda h: (learned and "pool_rank" not in h.metadata, -h.score))
    for i, h in enumerate(hits, 1):
        h.rank = i
