"""Optional target-aware routing and bounded local scoring."""

import re
import unicodedata

from .archive import Archive
from .intent import parse
from .models import SearchResult

GIT = "https://git-scm.com/docs/git-"
DOCKER = "https://docs.docker.com/reference/cli/docker/"
NUMPY = "https://numpy.org/doc/stable/reference/generated/numpy."
CARGO = "https://doc.rust-lang.org/cargo/commands/cargo-"


def deletion(key: str, text: str) -> str:
    q = unicodedata.normalize("NFKC", text).lower()
    if not parse(q).change or re.search("しない|したくない|しな|せず|残し|なく|ずに|禁止|取り除かない|消さない", q):
        return ""
    action = r"(?:削除|消去|取り除|消す|消したい|取り下げ|撤回|アンインストール)"
    file_target = ""
    if key == "git":
        untracked = re.search(
            "追跡していない|追跡されていない|未追跡|追跡外|管理外|管理されていない|未登録|無視された|無視している|untracked|ignored",
            q,
        )
        tracked = re.search("追跡中|追跡済み|追跡している|追跡されている|管理下|管理中|登録済み", q)
        if bool(untracked) != bool(tracked):
            file_target = GIT + ("clean" if untracked else "rm")
    targets = {
        "git": {
            "作業ツリー|ワークツリー|worktree": GIT + "worktree",
            "ブランチ": GIT + "branch",
            "タグ": GIT + "tag",
            "ファイル": file_target,
        },
        "docker": {
            label: DOCKER + kind + "/rm"
            for label, kind in (
                ("コンテナ", "container"),
                ("イメージ", "image"),
                ("ボリューム", "volume"),
                ("ネットワーク", "network"),
                ("サービス", "service"),
            )
        },
        "cargo": {
            "依存関係|依存パッケージ": CARGO + "remove",
            "公開済みのバージョン|公開した版": CARGO + "yank",
            "インストール済みのツール": CARGO + "uninstall",
        },
    }
    matches = [
        url
        for name, url in targets.get(key, {}).items()
        if re.search("(?:" + name + r")(?:を|だけを|の)?(?:安全に|完全に|一括で)?" + action, q)
    ]
    return matches[0] if len(matches) == 1 else ""


def incompatible(url: str, target: str) -> bool:
    if not target:
        return False
    path = url.split("#")[0].rstrip("/").removesuffix(".html")
    if path == target:
        return False
    if target.startswith(GIT):
        return path in {GIT + x for x in ("clean", "rm", "reset", "prune", "filter-branch")}
    if target.startswith(DOCKER):
        return path.startswith(DOCKER) and path.rsplit("/", 1)[-1] in {"rm", "rmi", "prune", "down", "remove"}
    return path in {CARGO + x for x in ("remove", "clean", "yank", "uninstall")}


def numpy_goal(q: str) -> str:
    mask = "マスク" in q
    missing = bool(re.search("欠損|非数|nan|数値でない", q.lower()))
    index = bool(re.search("位置|添字|インデックス|何番", q))
    for pattern, name in (
        ("標準偏差", "std"),
        ("分散", "var"),
        ("中央値", "median"),
        ("平均", "mean"),
        ("対角和|対角.*合計", "trace"),
        ("最大|一番大き", "max"),
        ("最小|一番小さ", "min"),
        ("累積積|累積の積", "cumprod"),
        ("累積和", "cumsum"),
        ("総和|合計", "sum"),
        ("総積|の積を", "prod"),
        ("昇順|並べ替|ソート", "sort"),
        ("重複.*除|重複なく", "unique"),
        ("転置", "transpose"),
        ("欠損.*置き換|非数.*置き換", "nan_to_num"),
        ("条件.*位置", "where"),
    ):
        if not re.search(pattern, q):
            continue
        if index and name in ("min", "max", "sort"):
            name = "arg" + name
        if mask:
            return "ma." + name
        if missing and name in {
            "min",
            "max",
            "argmin",
            "argmax",
            "mean",
            "median",
            "std",
            "var",
            "sum",
            "prod",
            "cumsum",
            "cumprod",
        }:
            return "nan" + name
        return name
    return ""


def direct(db: Archive, key: str, query: str, target: str) -> list[SearchResult]:
    name = numpy_goal(query) if key == "numpy" else ""
    url = NUMPY + name + ".html" if name else target
    if not url:
        return []
    rows = db.conn.execute(
        "SELECT url,title,substr(content,1,400) FROM pages WHERE url IN (?,?,?) ORDER BY url",
        (url, url + "/", url + ".html"),
    )
    return [SearchResult(url=u, title=t, snippet=s, rank=i, source="target") for i, (u, t, s) in enumerate(rows, 1)]


def reserve(hits: list[SearchResult]) -> list[SearchResult]:
    """Keep the leading two candidates per route within the original budget."""
    leaders = [h for h in hits if any(pos <= 2 for pos in h.metadata["engine_ranks"].values())]
    keep = {h.url for h in leaders[:64]}
    for h in hits:
        if len(keep) >= 64:
            break
        keep.add(h.url)
    return [h for h in hits if h.url in keep][:64]


def target_bonus(url: str) -> float:
    return 12.0 if url.startswith(NUMPY) else 24.0
