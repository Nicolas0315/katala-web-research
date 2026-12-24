"""Bounded per-product retrieval and staged ranking. No query or result cache."""

import json
from dataclasses import dataclass
from urllib.parse import urlsplit

import numpy as np
from indexing import HOSTS, VIEWS, checksum, lines
from signals import Attributes, Overlap, grams


def best(values, count):
    # Stable independent of batch composition, including ties at the cut.
    return np.argsort(-values, kind="stable")[:count]


def proposals(values, count):
    """Unordered top set for a later sorted union. Preserve first occurrence at the boundary."""
    if len(values) <= count:
        return np.arange(len(values))
    cutoff = np.partition(values, -count)[-count]
    high = np.flatnonzero(values > cutoff)
    return np.concatenate((high, np.flatnonzero(values == cutoff)[: count - len(high)]))


def relative(values):
    """Features relative to this request, without mixing unrelated score scales."""
    order = best(values, len(values))
    ranks = np.empty(len(order), np.float32)
    ranked = values[order]
    # Equal values carry equal evidence. Never use URL order as a lexical signal.
    ranks[order] = np.maximum.accumulate(np.where(np.r_[True, ranked[1:] != ranked[:-1]], 1 + np.arange(len(order)), 0))
    hi = values[order[0]]
    return np.column_stack((values, values - hi, 1 / ranks, 1 / np.sqrt(ranks), np.log(ranks)))


def channel(scores):
    if np.max(scores) <= 0:
        return np.zeros((len(scores), 5), np.float32)
    features = relative(scores)
    features[scores <= 0, 2:] = 0
    return features


@dataclass
class Request:
    query: str
    host: str


@dataclass
class Candidates:
    ids: np.ndarray
    x: np.ndarray

    def select(self, scores, count):
        if len(self.ids) != len(scores) or not np.isfinite(scores).all():
            raise ValueError("Invalid scores")
        if count == 64 and len(self.ids) > count:
            # Keep the leading source, generated and combined passages even when
            # the fitted ranker prefers a different family of pages.
            protected = (self.x[:, [2, 7, 12]] >= 1 / 10).any(axis=1)
            full = best(scores, len(scores))
            keep = full[protected[full]][:count]
            keep = np.r_[keep, full[~protected[full]][: count - len(keep)]]
            order = keep[best(scores[keep], count)]
        else:
            order = best(scores, count)
        return Candidates(self.ids[order], np.column_stack([self.x[order], relative(scores[order])]).astype(np.float32))


class Shard:
    def __init__(self, host, rows, vectors, indices):
        self.indices = indices
        from coverage_rules import targets
        from operation_keys import symbols

        self.targets = targets(rows, host)
        self.symbols = symbols(rows, host)
        self.branches = {}
        if host == "docs.docker.com":
            from purpose_paths import BRANCHES

            for i, row in enumerate(rows):
                for branch in set(row["url"].split("/")) & BRANCHES.keys():
                    self.branches.setdefault(branch, []).append(i)
        self.vectors = vectors
        self.goals = Overlap([" ".join(row["intents"]) for row in rows])
        self.source = Overlap([row["title"] + " " + row["summary"][:300] for row in rows])
        self.attributes = Attributes(host, rows)

    def retrieve(self, request, embedding):
        return self.from_scores(request, [m @ embedding for m in self.vectors])

    def from_scores(self, request, scores, extra=(), *, lexical=None):
        words = grams(request.query)
        sparse = [self.goals.scores(words), self.source.scores(words)]
        # Do not fill sparse lists with arbitrary zero-score pages.
        wider = request.host in ("docs.kernel.org", "doc.rust-lang.org")
        parts = [proposals(s, 192 if wider else 128) for s in scores]
        if lexical is not None:
            weights = lexical[self.indices]
            high = proposals(weights, 24)
            parts.append(high[weights[high] > 0])
        for s in (*sparse, *extra):
            high = proposals(s, 80 if wider else 48)
            parts.append(high[s[high] > 0])
        if extra:
            from operation_keys import key

            if request.host == "docs.docker.com":
                from purpose_paths import docker_family

                family = self.branches.get(docker_family(request.query))
                if family:
                    parts.append(np.asarray(family, dtype=np.int32))
            from coverage_rules import action

            target = action(request.query)
            if target and target[0] == request.host and target[1] in self.targets:
                parts.append(np.asarray(self.targets[target[1]], dtype=np.int32))
            exact = self.symbols.get(key(request.query, request.host))
            if exact:
                parts.append(np.asarray(exact, dtype=np.int32))
        ids = np.unique(np.concatenate(parts))
        block = np.column_stack([channel(s[ids]) for s in scores + sparse])
        dense = block[:, 2 : 5 * len(scores) : 5]
        agreement = np.column_stack((dense.mean(1), dense.max(1), dense.min(1), block[:, 2::5].mean(1)))
        x = np.column_stack((block, agreement, self.attributes.match(request.query, ids))).astype(np.float32)
        return Candidates(self.indices[ids], x)


class Index:
    def __init__(self, rows, vectors):
        self.rows = rows
        self.urls = [r["url"] for r in rows]
        if len(set(self.urls)) != len(rows) or not rows or not vectors:
            raise ValueError("Empty or duplicate index")
        if any(
            m.shape != vectors[0].shape or m.ndim != 2 or m.shape[0] != len(rows) or not np.isfinite(m).all()
            for m in vectors
        ):
            raise ValueError("Inconsistent index")
        self.shards = {}
        hosts = [urlsplit(u).hostname for u in self.urls]
        for host in HOSTS:
            ix = np.array([i for i, h in enumerate(hosts) if h == host], dtype=np.int32)
            if len(ix):
                self.shards[host] = Shard(
                    host, [rows[i] for i in ix], [np.ascontiguousarray(m[ix]) for m in vectors], ix
                )

    @classmethod
    def load(cls, root, name):
        manifest = json.loads((root / "index.json").read_text())
        if manifest["version"] != 1 or manifest["encoder"] != name:
            raise ValueError("Encoder mismatch")
        names = ["rows.jsonl", *[k + ".npy" for k in VIEWS]]
        if any(checksum(root / k) != manifest["files"][k] for k in names):
            raise ValueError("Index digest mismatch")
        rows = lines(root / "rows.jsonl")
        if len(rows) != manifest["count"]:
            raise ValueError("Index row count mismatch")
        return cls(rows, [np.load(root / k, mmap_mode="r", allow_pickle=False) for k in names[1:]])

    def retrieve(self, request, embedding):
        return self.shards[request.host].retrieve(request, embedding)


def predict(model, groups):
    matrix = np.concatenate([g.x for g in groups])
    scores = model.predict(matrix, num_threads=1)
    return np.split(scores, np.cumsum([len(g.ids) for g in groups[:-1]], dtype=np.int64))


def shortlist(model, groups, count):
    return [g.select(s, count) for g, s in zip(groups, predict(model, groups), strict=True)]
