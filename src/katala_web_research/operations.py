"""Disambiguate CLI targets and suppress conflicting destructive manuals on lookups."""

import re
import unicodedata
from urllib.parse import urlsplit

from .models import SearchResult

_LOOKUP = re.compile(
    r"一覧|列挙|表示|確認|調べ|見る|見たい|取得|探す|監視|調査|検索|知りたい|リスト|\b(?:show|list|ls|inspect|ps|top)\b",
    re.ASCII,
)
_CHANGE = re.compile(
    r"削除|消去|掃除|消す|取り除|片付|破棄|整理|初期化|消した|クリア|元に戻|アンインストール|取り下げ|撤回|強制|変更した|"
    r"停止(?:したい|する|して(?!い|る)|させ|方法|の方法)|切断|離脱|脱退|リセット|取り消|ネットワークを外|"
    r"\b(?:prune|rm|rmi|clean|reset|down|yank|uninstall|remove|kill|stop|disconnect|leave|filter-branch)\b",
    re.ASCII,
)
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
    text = unicodedata.normalize("NFKC", query).lower()
    text = re.sub(r"(?:削除|消去|変更|停止|切断|離脱|脱退|破棄|整理|初期化)(?:せず|しない|する前に|せぬ)|消さず|消さない", "", text)
    return bool(_LOOKUP.search(text) and not _CHANGE.search(text))


def docker_target(query: str) -> str:
    q = unicodedata.normalize("NFKC", query).lower()
    if "docker" not in q or not read_only(q):
        return ""
    compose = "compose" in q or "コンポーズ" in q
    if "プロセス" in q or "process" in q:
        return "compose/top" if compose else "container/top"
    if compose:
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
        if label in q:
            if re.search("詳細|保存先|保存場所|マウント|アドレス|メタデータ|設定値|環境変数|ラベル", q):
                return kind + "/inspect"
            if re.search(label + r"\s*(?:の名前|名|のid)?(?:を|の|は|が)?\s*(?:一覧|列挙|リスト|名前だけ|すべて表示)", q):
                return kind + "/ls"
    return ""


def apply(query: str, hits: list[SearchResult]) -> None:
    if not hits or not read_only(query):
        return
    target = docker_target(query)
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
    hits[:] = sorted(allowed, key=lambda h: -h.score)
    for i, h in enumerate(hits, 1):
        h.rank = i
