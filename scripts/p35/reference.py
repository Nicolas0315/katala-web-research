"""Identify repeated pages and extract API receiver information from the official archive."""

import re
import sqlite3
from contextlib import closing
from urllib.parse import urljoin

from evidence import clean, web_description

NUMPY = "https://numpy.org/doc/stable/reference/generated/numpy."
WEB = "https://developer.mozilla.org/ja/docs/Web/API/"
EQUIVALENTS = (("ma.masked_array.", "ma.MaskedArray."), ("char.", "strings."), ("lib.scimath.", "emath."))


def equivalents(items):
    """Only collapse alias spellings when the remaining full text is byte-for-byte identical."""
    aliases = {}
    for u, body in items.items():
        if not u.startswith(NUMPY) or not body:
            continue
        for old, new in EQUIVALENTS:
            if u.startswith(NUMPY + old):
                other = NUMPY + new + u[len(NUMPY + old) :]
                if other in items and old in body and body.replace(old, new) == items[other]:
                    aliases[u] = other
    return aliases


def redirects(articles):
    """Rustdoc moved items can leave a one-line stub. Resolve one local hop only."""
    prefix = "https://doc.rust-lang.org/std/"
    aliases = {}
    for url, body in articles.items():
        if not url.startswith(prefix) or not body.startswith("Redirecting to "):
            continue
        stub = re.fullmatch(r"Redirecting to ([A-Za-z0-9_./-]+[.]html)[.]{3}", body.strip())
        if stub:
            target = urljoin(url, stub[1])
            if (
                target.startswith(prefix)
                and articles.get(target)
                and not articles[target].startswith("Redirecting to ")
            ):
                aliases[url] = target
    return aliases


def representatives(ids, aliases):
    """Defer redundant spellings, preserving a full permutation for diagnostics."""
    group = set(ids)
    primary = []
    rest = []
    seen = set()
    for j in ids:
        replacement = aliases.get(j)
        preferred = replacement if replacement in group else j
        if preferred not in seen:
            primary.append(preferred)
            seen.add(preferred)
        if preferred != j:
            rest.append(j)
    return primary + rest


def unstable(body):
    header = re.split("Expand description|§", body[:1600], maxsplit=1)[0]
    return "nightly-only experimental API" in header


def receiver(url, rows):
    if not url.startswith(WEB) or url[len(WEB) :].count("/") != 1:
        return ""
    parent = rows.get(url.rsplit("/", 1)[0])
    if not parent:
        return ""
    return web_description(clean(parent["summary"])).split("##", 1)[0].strip()[:152]


def edition(query, rows, flags, *, expanded=False):
    """Softly prefer stable definitions unless the user requests experimental APIs."""
    if re.search("実験|試験|開発版|不安定|ナイトリー|nightly|汚染|ポイズン|poison", query, re.I):
        return [0.0] * len(rows)
    names = {r["url"].rsplit("/", 1)[-1] for r, test in zip(rows, flags, strict=True) if not test}
    same_name = -2.6 if expanded else -1.1
    return [
        (same_name if r["url"].rsplit("/", 1)[-1] in names else -0.32) if test else 0.0
        for r, test in zip(rows, flags, strict=True)
    ]


class Sources:
    def __init__(self, archive, rows, *, resolve_moved=False):
        self.expanded = resolve_moved
        ids = {row["url"]: i for i, row in enumerate(rows)}
        with closing(sqlite3.connect(archive.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            articles = dict(db.execute("SELECT url, content FROM pages WHERE url LIKE ?", (NUMPY + "%",)))
            self.aliases = {
                ids[alias]: ids[other]
                for alias, other in equivalents(articles).items()
                if alias in ids and other in ids
            }
            rust = db.execute(
                "SELECT url, substr(content,1,1600) FROM pages WHERE url LIKE 'https://doc.rust-lang.org/std/%'"
            )
            articles = dict(rust)
            self.experimental = {ids[url] for url, text in articles.items() if url in ids and unstable(text)}
            if resolve_moved:
                self.aliases.update(
                    {
                        ids[u]: ids[destination]
                        for u, destination in redirects(articles).items()
                        if u in ids and destination in ids
                    }
                )

    def prefer(self, query, ids, rows):
        return edition(query, rows, [j in self.experimental for j in ids], expanded=self.expanded)

    def diversify(self, group, scores, count):
        from ranking import Candidates, best, relative

        if not any(j in self.aliases for j in group.ids):
            return group.select(scores, count)
        import numpy as np

        ids = group.ids[best(scores, len(scores))]
        pos = {j: i for i, j in enumerate(group.ids)}
        for j in ids:
            other = self.aliases.get(j)
            if other in pos:
                scores[pos[other]] = max(scores[pos[other]], scores[pos[j]])
        take = [pos[j] for j in representatives(ids, self.aliases)[:count]]
        return Candidates(group.ids[take], np.column_stack((group.x[take], relative(scores[take]))).astype(np.float32))
