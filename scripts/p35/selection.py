"""Optional operation-aware shortlist and per-request final comparison budget."""

from dataclasses import dataclass
from urllib.parse import urlsplit

import numpy as np
from constraints import preferences
from coverage_rules import evidence as path_evidence
from coverage_rules import path_match
from facets import conditions, contrast, evaluate, evidence, manual_signals
from operation_keys import matches
from operation_units import bias as unit_bias
from purpose_paths import path_bonus
from ranking import Candidates, Request, predict
from routing import PRODUCTS, Router
from vocabulary import Vocabulary
from vocabulary import role as api_role


def budget(scores, k, *, agreed=False):
    """Promote a competitive third candidate. Never divide a batch budget between users."""
    if k != 2 or len(scores) < 3:
        return k
    first, second, third = scores[:3]
    if not first >= second >= third:
        raise ValueError("Unsorted screening scores")
    if first - second >= (1.0 if agreed else 1.4):
        return 0
    return 3 if second - third <= 1.0 and first - third <= 3.0 else 2


def final_scores(model, requests, groups, documents, limit):
    sizes = [len(g.ids) for g in groups]
    pairs = [(r.query, documents[j]) for r, g in zip(requests, groups, strict=True) for j in g.ids]
    if not 1 <= len(groups) <= 4 or any(k not in (2, 3) for k in sizes):
        raise ValueError("Invalid final comparison group")
    # On MLX the 12 x 96 shape uses a different reduction than 2..10 x 96.
    # Split large batches rather than make close results depend on neighbouring queries.
    batches = [pairs] if len(pairs) <= 10 else [pairs[:6], pairs[6:]]
    results = [model.evaluate(batch, limit=limit, rows=len(batch) + len(batch) % 2) for batch in batches]
    logits, hidden = (np.concatenate(parts) for parts in zip(*results, strict=True))
    splits = np.cumsum(sizes)[:-1]
    return np.split(logits, splits), np.split(hidden, splits)


@dataclass
class Plan:
    request: Request
    pool: Candidates
    margins: dict
    features: np.ndarray | None = None
    lexical: np.ndarray | None = None


class Selector:
    def __init__(self, root, index, rank, *, expanded=False):
        self.index = index
        self.hosts = [urlsplit(u).hostname for u in index.urls]
        self.router = Router(root, index, rank)

        self.vocabulary = Vocabulary(index.rows) if expanded else None
        self.views = None
        if expanded:
            from operation_views import Views

            self.views = Views(root, index)
            self.router.scopes = self.views.scopes
        self.detail = None
        self.sources = None
        if (root / "segments").is_dir():
            from passage_rank import load
            from reference import Sources

            self.sources = Sources(root.parent / "katala.db", index.rows, resolve_moved=expanded)

            self.detail, self.fusion = load(root, index, rank, self.views)

        # Scanning the five families once per batch avoids four reads of the whole index.
        import mlx.core as mx

        self.mx = mx
        self.segments = []
        self.offsets = {}
        arrays = []
        start = 0
        for host, shard in index.shards.items():
            shift = self.router.shift(host)
            self.offsets[host] = [m @ shift for m in shard.vectors]
            for m in shard.vectors:
                arrays.append(m)
                self.segments.append((host, slice(start, start + len(m))))
                start += len(m)
        self.matrix = mx.array(np.vstack(arrays))
        mx.eval(self.matrix)

    def plan(self, requests, vectors):
        if not 1 <= len(requests) <= 4 or len(requests) != len(vectors):
            raise ValueError("Invalid request count")
        extra = self.detail.scan(vectors) if self.detail else [None] * len(requests)
        if not any(r.host == "auto" for r in requests):
            return [self.prepare(r, v, passages=e) for r, v, e in zip(requests, vectors, extra, strict=True)]
        block = np.zeros((4, vectors.shape[1]), np.float32)
        block[: len(vectors)] = vectors
        values = np.asarray(self.matrix @ self.mx.array(block).T).T
        plans = []
        for i, (r, v) in enumerate(zip(requests, vectors, strict=True)):
            scores = {host: [] for host in self.index.shards}
            for host, part in self.segments:
                scores[host].append(values[i, part])
            plans.append(self.prepare(r, v, scores, extra[i]))
        return plans

    def prepare(self, request, vector, scores=None, passages=None):
        automatic = request.host == "auto"
        query = request.query
        lexical = self.vocabulary.lookup(query) if self.vocabulary else None
        if automatic:
            routes = self.router.choose(query, vector, scores, passages[0] if self.views else None)
            if lexical is not None:
                routes = self.vocabulary.extend(routes, lexical, self.hosts, query)
            if not routes:
                return None
            if len(routes) == 1:
                query = PRODUCTS[routes[0][0]] + "で" + query
        else:
            routes = [(request.host, 0.0)]
        groups, features = [], []
        for host, _ in routes:
            shard = self.index.shards[host]
            if automatic:
                # Reuse the shared scores. The document projection of each shift is constant.
                norm = self.router.shift_norm(host, vector)
                projected = [(s + d) / norm for s, d in zip(scores[host], self.offsets[host], strict=True)]
            else:
                projected = [m @ vector for m in shard.vectors]
            r = Request(query, host)
            if passages is None:
                groups.append(shard.from_scores(r, projected))
            else:
                from passage_rank import augmented

                local = [s[shard.indices] for s in passages]
                group, x = augmented(shard, r, projected, local, self.detail.words[host], lexical=lexical)
                groups.append(group)
                features.append(x)
        pool = (
            groups[0]
            if len(groups) == 1
            else Candidates(np.concatenate([g.ids for g in groups]), np.vstack([g.x for g in groups]))
        )
        return Plan(
            Request(query, routes[0][0]), pool, dict(routes), np.vstack(features) if features else None, lexical
        )

    def sections(self, plan, ids):
        if len(plan.margins) == 1:
            yield next(iter(plan.margins)), slice(None)
            return
        for host in plan.margins:
            ix = [i for i, j in enumerate(ids) if self.hosts[j] == host]
            if ix:
                yield host, ix

    def retain(self, plans, model):
        """Protect candidates supported by several independent constraints before the 64 cut."""
        pools = [plan.pool for plan in plans]
        out = []
        scores = (
            predict(self.fusion, [Candidates(p.pool.ids, p.features) for p in plans])
            if self.detail
            else predict(model, pools)
        )
        for plan, g, s in zip(plans, pools, scores, strict=True):
            if plan.lexical is not None:
                s += 0.75 * plan.lexical[g.ids]
            if self.views:
                paths = path_evidence(plan.request.query)
                if paths:
                    s += np.asarray([2.0 * path_match(paths, self.index.urls[j]) for j in g.ids])
                for family, positions in self.sections(plan, g.ids):
                    rows = [self.index.rows[j] for j in g.ids[positions]]
                    s[positions] += 3.2 * np.asarray(matches(plan.request.query, family, rows))
            for host in plan.margins:
                if self.views and host == "docs.docker.com":
                    ix = [i for i, j in enumerate(g.ids) if self.hosts[j] == host]
                    s[ix] += path_bonus(plan.request.query, [self.index.rows[g.ids[i]] for i in ix])
                    rules = list(manual_signals(plan.request.query))
                    if rules:
                        ix = [i for i, j in enumerate(g.ids) if self.hosts[j] == host]
                        rows = [self.index.rows[g.ids[i]] for i in ix]
                        s[ix] += 1.6 * np.asarray(evaluate(host, rows, rules))
                    continue
                if host != "doc.rust-lang.org" or len(list(conditions(plan.request.query, host))) < 2:
                    continue
                ix = [i for i, j in enumerate(g.ids) if self.hosts[j] == host]
                rows = [self.index.rows[g.ids[i]] for i in ix]
                bias = np.asarray(evidence(plan.request.query, host, rows))
                s[ix] += 0.85 * np.maximum(bias - 1.35, 0)
            out.append(g.select(s, 64))
        return out

    def reduce(self, plans, kept, model):
        out = []
        for plan, g, s in zip(plans, kept, predict(model, kept), strict=True):
            if self.detail:
                s = 0.4 * s + 0.6 * g.x[:, -5]
            for host, ix in self.sections(plan, g.ids):
                rows = [self.index.rows[j] for j in g.ids[ix]]
                # Distinguish opposite operations before cutting to 16 and again during screening.
                if self.views:
                    bias = 0.7 * np.asarray(contrast(plan.request.query, host, rows))
                    if host == "docs.kernel.org":
                        from role_pair import role

                        bias += 0.8 * np.asarray([role(plan.request.query, row["url"]) for row in rows])
                    if host == "docs.docker.com":
                        bias += path_bonus(plan.request.query, rows)
                    else:
                        bias += 0.9 * np.asarray(matches(plan.request.query, host, rows))
                    bias += np.asarray(unit_bias(plan.request.query, host, rows))
                else:
                    bias = 0.85 * np.asarray(evidence(plan.request.query, host, rows))
                s[ix] += bias - 0.28 * plan.margins[host]
                if self.views:
                    from declarations import match, requested

                    s[ix] += np.asarray(
                        match(requested(plan.request.query, host), [self.views.kinds[j] for j in g.ids[ix]])
                    )
                if self.sources and host == "doc.rust-lang.org":
                    s[ix] += np.asarray(self.sources.prefer(plan.request.query, g.ids[ix], rows))
            if plan.lexical is not None:
                s += 0.75 * plan.lexical[g.ids]
            if self.views:
                paths = path_evidence(plan.request.query)
                if paths:
                    s += np.asarray([2.2 * path_match(paths, self.index.urls[j]) for j in g.ids])
            if self.sources and ("numpy.org" in plan.margins or (self.views and "doc.rust-lang.org" in plan.margins)):
                out.append(self.sources.diversify(g, s, 16))
            else:
                out.append(g.select(s, 16))
        return out

    def hints(self, plan, ids, vector, purposes, *, paired=False):
        hints = np.zeros(len(ids))
        extra, preliminary = {}, {}
        for host, ix in self.sections(plan, ids):
            rows = [self.index.rows[j] for j in ids[ix]]
            q = plan.request.query
            if paired:
                evidence_scores = contrast(q, host, rows)
            else:
                evidence_scores = 0.60 * np.asarray(evidence(q, host, rows))
            hints[ix] = np.asarray(preferences(q, host, rows)) + evidence_scores
            if self.views:
                from declarations import match, requested

                if host == "docs.docker.com":
                    hints[ix] += 0.65 * np.asarray(path_bonus(q, rows))
                hints[ix] += np.asarray(unit_bias(q, host, rows))
                hints[ix] += np.asarray(match(requested(q, host), [self.views.kinds[j] for j in ids[ix]]))
            if self.sources and host == "doc.rust-lang.org":
                hints[ix] += 0.5 * np.asarray(self.sources.prefer(q, ids[ix], rows))
            if purposes is not None and not self.views:
                values = purposes.compare(ids[ix], vector)
                extra.update(values)
                preliminary.update(purposes.preliminary(values))
        if self.views:
            paths = path_evidence(plan.request.query)
            if paths:
                hints += np.asarray([1.5 * path_match(paths, self.index.urls[j]) for j in ids])
            if plan.lexical is not None:
                hints += 0.35 * plan.lexical[ids] + np.asarray([api_role(q, self.index.urls[j]) for j in ids])
            hints *= 1.35
        return hints, extra, preliminary
