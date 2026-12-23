"""Extra localized operation and source views for the opt-in dual screener."""

import json
from urllib.parse import urlsplit

import numpy as np
from declarations import TAGS, classify
from evidence import clean, compact
from indexing import HOSTS, checksum, context, grounded, lines, web_description
from paired_screen import description
from reference import receiver
from scope_model import Scopes

MANUALS = HOSTS[:-1]


def aligned(rows, shards):
    """An untranslatable page has an empty list. Omitting the page would hide a partial index."""
    groups = {}
    for shard in shards:
        families = {urlsplit(x["url"]).hostname for x in shard}
        if len(families) != 1 or not families.issubset(MANUALS) or len({x["stamp"] for x in shard}) != 1:
            raise ValueError("Malformed operation shard")
        for x in shard:
            notes = x["intents"]
            if (
                x["url"] in groups
                or not isinstance(notes, list)
                or len(notes) > 2
                or any(not isinstance(q, str) or not 8 <= len(q) <= 90 for q in notes)
            ):
                raise ValueError("Duplicate URL or invalid operation")
            groups[x["url"]] = notes
    if set(groups) != {r["url"] for r in rows if urlsplit(r["url"]).hostname in MANUALS}:
        raise ValueError("Incomplete operation coverage")
    return [grounded(r, groups.get(r["url"], [])) for r in rows]


def views(row, table, notes, kind):
    """The action and the declaration share an identifier. Their text need not be identical."""
    host = urlsplit(row["url"]).hostname
    tag = TAGS.get(kind, "")
    original = row["intents"]
    title = row["title"].split(" — ")[0].split(" | MDN")[0]
    label = context(row)
    body = web_description(clean(row["summary"]))
    if host == "developer.mozilla.org":
        obj = receiver(row["url"], table)
        a = [tag, body[:145], title]
        b = [obj[:90], *original[:1], tag, title, body[:117]]
    elif host in ("numpy.org", "doc.rust-lang.org"):
        a = [tag, label, *notes[:1], title]
        b = [*notes[1:], *original[:1], tag, label, title, body[:190]]
    else:
        a = [*notes[:1], title]
        b = [*notes[1:], *original[:1], label, title, body[:170]]
    return compact(" ".join(a)) or title, compact(" ".join(b)) or title


def screening_text(row, terms, view):
    """Add operation notes to API summaries. Keep long manuals in the ranker's training order."""
    if terms[: len(view["notes"])] != view["notes"]:
        raise ValueError("Operation descriptions out of order")
    if urlsplit(row["url"]).hostname in ("docs.docker.com", "docs.kernel.org"):
        terms = terms[len(view["notes"]) :]
    return description(row, terms)


def records(root, rows, paths):
    table = {r["url"]: r for r in rows}
    kinds = classify(root.parent / "katala.db", rows)
    notes = aligned(rows, [lines(p) for p in paths])
    for row, kind, text in zip(rows, kinds, notes, strict=True):
        a, b = views(row, table, text, kind)
        yield dict(url=row["url"], kind=kind, notes=text, action=a, detail=b)


def check(matrix, count, width):
    if (
        matrix.dtype != np.float16
        or matrix.shape != (count, width)
        or not np.isfinite(matrix).all()
        or not np.allclose(np.linalg.norm(matrix.astype(np.float32), axis=1), 1, atol=1e-3)
    ):
        raise ValueError("Invalid expanded document vectors")


def separate(block, count):
    """Views are stored channel-major to keep each document vector aligned with its row."""
    if not count or block.ndim != 2 or block.shape[1] % count:
        raise ValueError("Unaligned document scores")
    return np.split(block, block.shape[1] // count, axis=1)


def manifest(root):
    folder = root / "expanded"
    return dict(
        version=1,
        index=checksum(root / "index.json"),
        segments=checksum(root / "segments/segments.json"),
        japanese=checksum(root / "japanese/model.json"),
        competitors=checksum(root / "japanese/other.json"),
        files={
            key: checksum(folder / key) for key in ("views.jsonl", "scopes.npz", "action.npy", "detail.npy", "pool.txt")
        },
    )


class Views:
    """Load article-order matrices and verify them before the process accepts queries."""

    def __init__(self, root, index):
        import lightgbm as lgb

        folder = root / "expanded"
        if json.loads((folder / "manifest.json").read_text()) != manifest(root):
            raise ValueError("Expanded index and ranker are incompatible")
        self.entries = lines(folder / "views.jsonl")
        if [r["url"] for r in self.entries] != index.urls:
            raise ValueError("Wrong operation view order")
        self.kinds = [r["kind"] for r in self.entries]
        if any(x and x not in TAGS for x in self.kinds):
            raise ValueError("Wrong declaration kind")
        with np.load(folder / "scopes.npz", allow_pickle=False) as weights:
            self.scopes = Scopes(**weights)
        self.model = lgb.Booster(model_file=str(folder / "pool.txt"))
