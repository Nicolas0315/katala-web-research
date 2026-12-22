"""Offline leave-one-route-out at a fixed cutoff before learned reranking."""

from contextlib import contextmanager
from unittest.mock import patch


def variants(engine, groups, titles, expanded, cutoff=64):
    def ranked(lists, headings):
        return [h.url for h in engine.fuse(lists, headings)[:cutoff]]

    yield "all", ranked(groups, titles)
    yield "expanded", ranked([*groups, expanded], titles)
    yield "no_titles", ranked(groups, [])
    for route in (
        "ruri",
        "tasks",
        "rustxng",
        "chunks",
        "concept",
        "semantic",
        "definition",
        "sparse",
        "cli",
        "domain",
        "archive",
        "identifier",
    ):
        yield "no_" + route, ranked([[h for h in group if h.source != route] for group in groups], titles)


@contextmanager
def capture(engine):
    recorded = []
    original = engine.fuse

    def save(groups, titles):
        recorded.append((groups, titles))
        return original(groups, titles)

    with patch.object(engine, "fuse", save):
        yield recorded
