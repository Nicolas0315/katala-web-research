"""Score a shared microbatch, retaining per-question stages for optional diagnostics."""

import json
import os
import re
import sys
import time

import lightgbm as lgb
import numpy as np
from constraints import preferences
from cross_encoder import CrossEncoder
from encoding import Encoder
from indexing import checksum, paired
from ranking import Candidates, Index, best, predict, relative, shortlist

STAGES = ("pool", "short", "first")
WIDTH = 8


def passage_order(scores, winners, window=256):
    values = scores[winners]
    if len(winners) > window:
        edge = np.partition(values, -window)[-window]
        head = winners[values >= edge]
        yield from head[np.argsort(-scores[head], kind="stable")]
        winners = winners[values < edge]
    yield from winners[np.argsort(-scores[winners], kind="stable")]


def need_cross(semantic, mode):
    """Use the auxiliary model only for close page competitors."""
    if mode == "off" or len(semantic) < 2:
        return False
    first, second = list(semantic.values())[:2]
    return mode == "on" or first[0] - second[0] < 0.025


def augment(groups, logits):
    return [
        Candidates(g.ids, np.column_stack((g.x, relative(v))).astype(np.float32))
        for g, v in zip(groups, logits, strict=True)
    ]


def cross_scores(model, requests, groups, documents, limit):
    pairs = [(req.query, documents[j]) for req, g in zip(requests, groups, strict=True) for j in g.ids]
    width = len(groups[0].ids)
    logits, features = model.evaluate(pairs, limit=limit, rows=4 * width)
    return logits.reshape(len(groups), width), features.reshape(len(groups), width, -1)


def adjustments(ids, bonus):
    if not bonus:
        return 0.0
    return np.array([bonus.get(j, 0.0) for j in ids])


def prioritize(requests, groups, rows, bonus=None, *, conditions=None):
    # Apply the same explicit conditions at training and serving. Optional extra scores are used only at inference.
    output = []
    orders = []
    hints = []
    for i, (request, group) in enumerate(zip(requests, groups, strict=True)):
        if len(group.ids) < WIDTH:
            raise ValueError("Too few candidates for intent ranking")
        prefs = (
            conditions[i]
            if conditions is not None
            else np.asarray(preferences(request.query, request.host, [rows[j] for j in group.ids[:WIDTH]]))
        )
        bonus0 = adjustments(group.ids[:WIDTH], bonus[i]) if bonus else 0.0
        order = best(group.x[:WIDTH, -5] + prefs + bonus0, WIDTH)
        take = np.r_[order, WIDTH : len(group.ids)]
        output.append(Candidates(group.ids[take], group.x[take]))
        hints.append(prefs)
        orders.append(order)
    return output, np.stack(orders), np.stack(hints)


def heads(groups, k):
    return [Candidates(g.ids[:k], g.x[:k]) for g in groups]


def screen_shortlist(groups, hints, scores, bonus=None, *, weight=0.3):
    """Reorder only the screened prefix. Realign all evidence with the new order."""
    out, aligned, extra = [], [], []
    for i, (g, bias, value) in enumerate(zip(groups, hints, scores, strict=True)):
        n = len(value)
        if n > len(bias) or len(bias) > len(g.ids) or n < 2 or not np.isfinite(value).all():
            raise ValueError("Invalid screening result")
        bonus0 = adjustments(g.ids[:n], bonus[i]) if bonus else 0.0
        ix = best(g.x[:n, -5] + bias[:n] + weight * value + bonus0, n)
        out.append(Candidates(np.concatenate([g.ids[ix], g.ids[n:]]), np.concatenate([g.x[ix], g.x[n:]])))
        aligned.append(np.concatenate([bias[ix], bias[n:]]))
        extra.append(value[ix])
    return out, np.stack(aligned), np.stack(extra)


def paired_prefix(model, queries, groups, hints, preliminary, native, summaries, *, fast=False, used=None):
    """Keep the multilingual comparison for small margins or a change of leader."""
    from paired_screen import combine

    weights = (0.35, 0.30) if fast else (0.5, 0.4)
    # The old winner can disappear from the multilingual shortlist entirely.
    before = hints
    ordered, hints, native = screen_shortlist(groups, hints, native, preliminary, weight=weights[0])
    n = model.width
    chosen = []
    for i, g in enumerate(ordered):
        run = True
        if fast:
            evidence = preliminary[i] if preliminary else {}
            original = groups[i]
            k = len(native[i])
            prior = original.x[:k, -5] + before[i, :k] + adjustments(original.ids[:k], evidence)
            leader = original.ids[np.argmax(prior)]
            estimate = g.x[:2, -5] + hints[i, :2] + adjustments(g.ids[:2], evidence) + weights[0] * native[i, :2]
            run = bool(leader != g.ids[0] or estimate[0] - estimate[1] < 3.0)
            if os.getenv("KWR_SKIP_MULTILINGUAL") == "1":
                run = False
        if used is not None:
            used.append(run)
        if run:
            chosen.append(i)
    multi = np.zeros((len(groups), n), np.float32)
    if chosen:
        multi[chosen] = model.screen([queries[i] for i in chosen], [ordered[i] for i in chosen], summaries)
    combined, agreed = combine(ordered, hints[:, :n], preliminary, multi, native[:, :n], weights=weights)
    ranked, aligned, scores = screen_shortlist(ordered, hints, combined, preliminary, weight=1.0)
    return ranked, aligned, scores, agreed


class Pipeline:
    def __init__(self, root, encoder, cross, screen=None, *, adaptive=False, japanese=None):
        self.projection = None
        mode = os.getenv("KWR_PROJECTION", "off")
        if mode != "off":
            from projection import Projection

            try:
                self.projection = Projection(root / "projection.bin", mode)
            except (ImportError, KeyError, OSError, ValueError, RuntimeError):
                print("Section projection disabled; using original embeddings", file=sys.stderr, flush=True)
        self.metric = None
        self.sections = None
        texts = None
        if (root / "sections.npz").is_file():
            with np.load(root / "sections.npz", allow_pickle=False) as data:
                if {"ids", "families"} <= set(data.files):
                    if "passages" in data.files:
                        texts = data["passages"].tolist()
                    self.sections = (
                        data["vectors"],
                        data["urls"].tolist(),
                        data["families"].tolist(),
                        data["ids"].tolist(),
                    )
        if self.sections:
            vectors, urls, families, _ = self.sections
            metric_path = root / "metric.npy"
            if os.getenv("KWR_PASSAGE_METRIC", "1") == "1" and metric_path.is_file():
                weights = np.load(metric_path, allow_pickle=False)
                if (
                    weights.shape != (vectors.shape[1],)
                    or weights.dtype != np.float32
                    or not np.isfinite(weights).all()
                    or not np.all((weights > 0) & (weights < 3))
                ):
                    raise ValueError("Invalid passage metric")
                # Fold the document side of the weighted cosine into the read-only index once.
                scaled = vectors * np.sqrt(weights)
                scaled /= np.maximum(np.linalg.norm(scaled, axis=1, keepdims=True), 1e-8)
                self.sections = (scaled, urls, families, self.sections[3])
                self.metric = np.sqrt(weights)
            self.section_buckets = [
                next(
                    (
                        k
                        for k in (
                            "nomicon",
                            "book",
                            "rustc",
                            "embedded-book",
                            "rustdoc",
                            "cargo",
                            "edition-guide",
                            "style-guide",
                        )
                        if f"/{k}/" in u
                    ),
                    "manual" if f == "lesson" and "/rust-by-example/" not in u else f,
                )
                for u, f in zip(urls, families, strict=True)
            ]
            # Sort only the best passage of each URL. A repeated maximum
            # keeps the first row, just like stable full sorting.
            self.page_index = np.unique(urls, return_inverse=True)[1].reshape(-1)
            self.page_count = len(set(urls))
            self.has_supplement = bool({"cargo", "edition-guide", "style-guide"}.intersection(self.section_buckets))
        self.config = json.loads((root / "ranking.json").read_text())
        spec = self.config
        if spec["index"] != checksum(root / "index.json") or cross.name != spec["cross"]:
            raise ValueError("Ranking configuration mismatch")
        self.index = Index.load(root, encoder.name)
        from role_pair import load

        self.pair_weights = load(root / "roles.json") if adaptive else None
        self.encoder = Encoder(encoder)
        self.cross = CrossEncoder(cross)
        if adaptive:
            self.encoder.prepare_queries()
            self.cross.preserve_conditions = True
        else:
            self.encoder.prepare_inference()
        self.cross.prepare_inference(self.cross.prefix)
        self.documents = [self.cross.document(paired(r)) for r in self.index.rows]
        self.k = spec["k"]
        self.limit = spec["limit"]
        if not 1 < self.k <= WIDTH or not 96 <= self.limit <= 256:
            raise ValueError("Pair budget out of range")
        path = root / "projection.npy"
        if checksum(path) != spec["models"]["projection"]:
            raise ValueError("Projection mismatch")
        self.weights = np.load(path, allow_pickle=False)
        if self.weights.shape != (self.cross.projection.shape[1],) or not np.isfinite(self.weights).all():
            raise ValueError("Bad projection")
        self.purposes = None
        if "purposes" in spec:
            from purpose_vectors import Purposes

            if spec["purposes"] != checksum(root / "purposes.npz"):
                raise ValueError("Wrong local purpose vectors")
            self.purposes = Purposes(root, self.index)
        self.screen = None
        if "screen" in spec:
            from compact_cross import SCREEN, CompactReranker, description, fingerprint

            metadata = spec["screen"]
            head = root / "screen.safetensors"
            if (
                screen is None
                or self.k > SCREEN
                or metadata["base"] != fingerprint(screen)
                or metadata["weights"] != checksum(head)
            ):
                raise ValueError("Screening model mismatch")
            self.screen = CompactReranker(screen)
            self.screen.load_head(head)
            self.summaries = [self.screen.tokens(description(r)) for r in self.index.rows]
        self.models = {}
        for key in STAGES:
            path = root / (key + ".txt")
            if checksum(path) != spec["models"][key]:
                raise ValueError("Ranking model mismatch")
            self.models[key] = lgb.Booster(model_file=str(path))

        self.japanese = None
        self.selector = None
        self.screen_weight = 0.3
        if adaptive:
            from selection import Selector

            if self.screen is None or self.k != 2:
                raise ValueError("Adaptive ranking requires screening and a two-candidate base model")
            self.selector = Selector(
                root, self.index, spec, expanded=japanese is not None and (root / "expanded").exists()
            )
            self.screen.width = WIDTH
            self.screen_weight = 0.4
        if japanese is not None:
            from japanese_rank import load
            from other_scope import load as remaining_pages
            from paired_screen import description as localized

            if self.selector is None or self.selector.detail is None or self.selector.detail.profile is None:
                raise ValueError("Paired screening requires adaptive ranking with passage profiles")
            self.japanese = load(root, japanese)
            self.selector.router.competitors = remaining_pages(root, self.selector.detail.width)
            if self.selector.views:
                from operation_views import screening_text

                self.screen.width = 3
                self.screen.pool_last()
                self.japanese.pool_last()
                self.localized = [
                    self.japanese.tokens(screening_text(row, text, view))[:96]
                    for row, text, view in zip(
                        self.index.rows, self.selector.detail.texts, self.selector.views.entries, strict=True
                    )
                ]
            else:
                self.localized = [
                    self.japanese.tokens(localized(row, text))[:96]
                    for row, text in zip(self.index.rows, self.selector.detail.texts, strict=True)
                ]
                self.screen.width = 4
            self.screen_weight = 1.0

        self.passage_tokens = [self.screen.tokens(t)[:96] for t in texts] if self.screen and texts else None

    def score_passages(self, query, choices):
        """Use a fixed shape so neighboring clients cannot change pair scores."""
        import mlx.core as mx

        if not self.passage_tokens or not choices:
            return {}
        choices = choices[:8]  # Best-first across all manual quotas.
        docs = [self.passage_tokens[j] for j in choices]
        batch = self.screen.batch([query], [docs], 96, capacity=8)
        scores = np.asarray(self.screen.inference(mx.array(batch)))[: len(docs)]
        if not np.isfinite(scores).all():
            return {}
        order = np.argsort(-scores, kind="stable")
        return {choices[j]: rank for rank, j in enumerate(order, 1)}

    def infer(self, requests, audit=None):
        embeddings = self.encoder.queries([r.query for r in requests])
        if self.selector is None:
            return self.rank(requests, embeddings, audit)
        plans = self.selector.plan(requests, embeddings)
        active = [i for i, p in enumerate(plans) if p is not None]
        results = [{"abstained": True, "hits": []} for _ in requests]
        if active:
            live = [plans[i] for i in active]
            ranked = self.rank(
                [p.request for p in live], embeddings[active], [audit[i] for i in active] if audit else None, live
            )
            for i, result in zip(active, ranked, strict=True):
                results[i] = result
            if self.sections is not None:
                vectors, urls, families, ids = self.sections
                from katala_web_research import bilingual_sections, examples, parallel_terms

                selected = [
                    i
                    for i in active
                    if requests[i].host in ("auto", "doc.rust-lang.org")
                    and bilingual_sections.matches(requests[i].query)
                ]
                q = embeddings[selected]
                fused = False
                if self.projection is not None and selected:
                    try:
                        if self.projection.mode == "rust-batch":
                            q = self.projection(q, self.metric)
                            fused = True
                        else:
                            q = self.projection(q)
                    except (OSError, ValueError, RuntimeError):
                        self.projection.close()
                        self.projection = None
                        print("Section projection unavailable; using original embeddings", file=sys.stderr, flush=True)
                if selected and self.metric is not None and not fused:
                    q = q * self.metric
                    q /= np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-8)
                for i, scores in zip(selected, q @ vectors.T, strict=True):
                    semantic = {}
                    counts = {}
                    shortlist = []
                    # Reserve slots for manuals even when examples dominate.
                    limits = {
                        "lesson": 8,
                        "reference": 9,
                        "library": 7,
                        "manual": 2,
                        "cargo": 6,
                        "edition-guide": 2,
                        "style-guide": 2,
                        "nomicon": 8,
                        "book": 4,
                        "rustc": 6,
                        "embedded-book": 5,
                        "rustdoc": 5,
                    }
                    if not self.has_supplement:
                        limits.update(lesson=11, reference=12, library=9, manual=4, cargo=0)
                        limits["edition-guide"] = limits["style-guide"] = 0
                    goal = parallel_terms.positive(requests[i].query)
                    if self.has_supplement:
                        if re.search("入門書|(?:旧版|新版|新しい版)の(?:本|章|書籍)", goal):
                            limits["book"] = 10
                        elif re.search("移行|エディション|旧版から|後方互換", goal):
                            limits["edition-guide"] = 10
                        elif "言語仕様" in goal:
                            limits["reference"] = 14
                    maxima = np.full(self.page_count, -np.inf, dtype=scores.dtype)
                    np.maximum.at(maxima, self.page_index, scores)
                    winners = np.flatnonzero(scores == maxima[self.page_index])
                    # Include all ties at the boundary; only sort the tail if a quota still needs it.
                    for j in passage_order(scores, winners):
                        family = families[j]
                        bucket = self.section_buckets[j]
                        if counts.get(bucket, 0) >= limits[bucket] or urls[j] in semantic:
                            continue
                        counts[bucket] = counts.get(bucket, 0) + 1
                        semantic[urls[j]] = [float(scores[j]), family, ids[j]]
                        if (
                            counts[bucket]
                            <= {
                                "lesson": 2,
                                "manual": 1,
                                "cargo": 1,
                                "edition-guide": 1,
                                "style-guide": 1,
                                "book": 0,
                                "rustc": 1,
                                "embedded-book": 1,
                                "rustdoc": 1,
                                "nomicon": 1,
                                "reference": 3,
                                "library": 1,
                            }[bucket]
                        ):
                            shortlist.append(j)
                        if len(semantic) == 64:
                            break
                    query = goal
                    if need_cross(semantic, os.getenv("KWR_PASSAGE_CROSS", "off")) and (
                        examples.LANGUAGE.search(query)
                        or examples.kind(query)
                        or any("doc.rust-lang.org/" in h["url"] for h in results[i]["hits"][:2])
                    ):
                        start = time.perf_counter()
                        ranks = self.score_passages(query, shortlist)
                        if os.getenv("KWR_TIMINGS") == "1":
                            results[i]["passage_ms"] = (time.perf_counter() - start) * 1000
                            results[i]["passage_pairs"] = len(ranks)
                        for j, rank in ranks.items():
                            semantic[urls[j]].append(rank)
                        if audit and audit[i]:
                            results[i]["section_pairs"] = [urls[j] for j in ranks]
                    results[i]["semantic"] = semantic
        return results

    def rank(self, requests, embeddings, audit, plans=None):
        pools = (
            [p.pool for p in plans]
            if plans
            else [self.index.retrieve(r, e) for r, e in zip(requests, embeddings, strict=True)]
        )
        kept = self.selector.retain(plans, self.models["pool"]) if plans else shortlist(self.models["pool"], pools, 64)
        extra = preliminary = conditions = None
        if plans:
            top = self.selector.reduce(plans, kept, self.models["short"])
            conditions, extra, preliminary = zip(
                *(
                    self.selector.hints(p, g.ids[:WIDTH], e, self.purposes, paired=self.japanese is not None)
                    for p, g, e in zip(plans, top, embeddings, strict=True)
                ),
                strict=True,
            )
        else:
            top = shortlist(self.models["short"], kept, 16)
        if not plans and self.purposes is not None:
            extra = [self.purposes.compare(g.ids[:WIDTH], e) for g, e in zip(top, embeddings, strict=True)]
            preliminary = [self.purposes.preliminary(x) for x in extra]
        ordered, orders, prefs = prioritize(requests, top, self.index.rows, preliminary, conditions=conditions)
        hints = np.take_along_axis(prefs, orders, axis=1)
        screen_logits = agreement = None
        multilingual = []
        screening = ordered
        if self.screen is not None:
            queries = [r.query for r in requests]
            if self.japanese is not None:
                # Keep two runners-up beyond the top five. Bound the Japanese GPU batch.
                width = 7 if self.selector.views is not None and os.getenv("KWR_SKIP_MULTILINGUAL") == "1" else WIDTH
                from paired_screen import confident

                skip = [
                    width == 7
                    and os.getenv("KWR_FORCE_SCREEN") != "1"
                    and confident(g, top[i].ids[0], hints[i], preliminary[i] if preliminary else {}, width)
                    for i, g in enumerate(ordered)
                ]
                active = [i for i, v in enumerate(skip) if not v]
                native = np.zeros((len(ordered), width), np.float32)
                if active:
                    native[active] = self.japanese.screen(
                        [queries[i] for i in active], [ordered[i] for i in active], self.localized, width
                    )
                ordered, hints, screen_logits, agreement = paired_prefix(
                    self.screen,
                    queries,
                    ordered,
                    hints,
                    preliminary,
                    native,
                    self.summaries,
                    fast=self.selector.views is not None,
                    used=multilingual,
                )
            else:
                scores = self.screen.screen(queries, ordered, self.summaries)
                ordered, hints, screen_logits = screen_shortlist(
                    ordered, hints, scores, preliminary, weight=self.screen_weight
                )
        scores, logits, offsets = self.compare(
            requests, top, screening, ordered, hints, screen_logits, preliminary, agreement
        )
        output = []
        urls = self.index.urls
        for i, (group, s, z) in enumerate(zip(ordered, scores, logits, strict=True)):
            if agreement is not None:
                # Retain both screeners' support, including when the final model disagrees.
                n = len(z)
                expanded = self.selector.views is not None
                prior = (
                    group.x[:n, -5]
                    + (hints[i, :n] if expanded else 2 * hints[i, :n])
                    + screen_logits[i, :n]
                    + adjustments(group.ids[:n], preliminary[i])
                )
                if expanded:
                    from paired_screen import finalize

                    value = finalize(prior, z, offsets[i])
                else:
                    value = prior + 0.4 * z + 0.3 * offsets[i]
            else:
                value = group.x[: len(s), -5] + 0.25 * s + 0.5 * z + 4 * hints[i, : len(s)] + 1.2 * offsets[i]
                if screen_logits is not None:
                    value += 0.5 * screen_logits[i, : len(s)]
                if extra:
                    value += adjustments(group.ids[: len(s)], extra[i])
            if not np.isfinite(value).all():
                raise ValueError("Invalid rank")
            order = [*best(value, len(s)), *range(len(s), len(group.ids))]
            floor = float(value.min()) if len(value) else 0.0
            hits = [
                dict(
                    url=urls[group.ids[j]],
                    score=float(value[j]) if j < len(s) else floor - j,
                    logit=float(z[j]) if j < len(s) else None,
                )
                for j in order
            ]
            if plans and self.pair_weights:
                from role_pair import rerank

                pair = [self.index.rows[group.ids[j]] for j in order[:2]]
                rerank(requests[i].query, hits, pair, self.pair_weights)
            result = {"hits": hits}
            if plans:
                result["mode"] = "intent36"
            if audit and audit[i]:
                if plans:
                    result["routes"] = plans[i].margins
                result["stages"] = {
                    name: [urls[j] for j in rows.ids]
                    for name, rows in (("pool", pools[i]), ("kept", kept[i]), ("top", group), ("raw", top[i]))
                }
                if screen_logits is not None:
                    n = width if agreement is not None else screen_logits.shape[1]
                    result["stages"]["screen"] = [urls[j] for j in screening[i].ids[:n]]
                    if agreement is not None:
                        pair = [urls[j] for j in group.ids[: self.screen.width]]
                        result["stages"]["paired"] = pair
                        result["stages"]["native_skipped"] = pair[:1] if skip[i] else []
                        result["stages"]["multilingual"] = pair if multilingual[i] else []
            output.append(result)
        return output

    def compare(self, requests, top, screening, ordered, hints, screen_logits, preliminary, agreement):
        """Run the expensive model only on selected requests and restore batch order."""
        if self.selector is not None:
            from selection import budget, final_scores

            groups = []
            active = []
            for i, g in enumerate(ordered):
                decision = (
                    g.x[:3, -5]
                    + hints[i, :3]
                    + self.screen_weight * screen_logits[i, :3]
                    + adjustments(g.ids[:3], preliminary[i])
                )
                if agreement is None:
                    agreed = top[i].ids[0] == screening[i].ids[0] == g.ids[0]
                    count = budget(decision, self.k, agreed=agreed)
                else:
                    from paired_screen import comparisons

                    count = comparisons(decision, agreement[i], expanded=self.selector.views is not None)
                    if self.selector.views is not None and os.getenv("KWR_ALLOW_THIRD") != "1":
                        # Revisit close seconds even when the two lightweight scores agree.
                        count = min(2, count)
                        if decision[0] - decision[1] < (0.22 if agreement[i] else 0.50):
                            count = 2
                if count:
                    active.append(i)
                    groups.append(Candidates(g.ids[:count], g.x[:count]))
            empty = np.empty(0, np.float32)
            scores, logits, offsets = ([empty] * len(ordered) for _ in range(3))
            if active:
                z, hidden = final_scores(self.cross, [requests[i] for i in active], groups, self.documents, self.limit)
                predicted = predict(self.models["first"], augment(groups, z)) if agreement is None else z
                for i, score, logit, h in zip(active, predicted, z, hidden, strict=True):
                    scores[i], logits[i], offsets[i] = score, logit, h @ self.weights
        else:
            groups = heads(ordered, self.k)
            logits, hidden = cross_scores(self.cross, requests, groups, self.documents, self.limit)
            offsets = hidden @ self.weights
            scores = predict(self.models["first"], augment(groups, logits))
        return scores, logits, offsets
