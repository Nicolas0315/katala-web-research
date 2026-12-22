"""Score a shared microbatch, retaining per-question stages for optional diagnostics."""

import json

import lightgbm as lgb
import numpy as np
from constraints import preferences
from cross_encoder import CrossEncoder
from encoding import Encoder
from indexing import checksum, paired
from ranking import Candidates, Index, best, predict, relative, shortlist

STAGES = ("pool", "short", "first")
WIDTH = 8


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


def prioritize(requests, groups, rows, bonus=None):
    # Apply the same explicit conditions at training and serving. Optional extra scores are used only at inference.
    output = []
    orders = []
    hints = []
    for i, (request, group) in enumerate(zip(requests, groups, strict=True)):
        if len(group.ids) < WIDTH:
            raise ValueError("Too few candidates for intent ranking")
        prefs = np.asarray(preferences(request.query, request.host, [rows[j] for j in group.ids[:WIDTH]]))
        bonus0 = adjustments(group.ids[:WIDTH], bonus[i]) if bonus else 0.0
        order = best(group.x[:WIDTH, -5] + prefs + bonus0, WIDTH)
        take = np.r_[order, WIDTH : len(group.ids)]
        output.append(Candidates(group.ids[take], group.x[take]))
        hints.append(prefs)
        orders.append(order)
    return output, np.stack(orders), np.stack(hints)


def heads(groups, k):
    return [Candidates(g.ids[:k], g.x[:k]) for g in groups]


def screen_shortlist(groups, hints, scores, bonus=None):
    """Reorder only the screened prefix. Realign all evidence with the new order."""
    out, aligned, extra = [], [], []
    for i, (g, bias, value) in enumerate(zip(groups, hints, scores, strict=True)):
        n = len(value)
        if n > len(bias) or len(bias) > len(g.ids) or n < 2 or not np.isfinite(value).all():
            raise ValueError("Invalid screening result")
        bonus0 = adjustments(g.ids[:n], bonus[i]) if bonus else 0.0
        ix = best(g.x[:n, -5] + bias[:n] + 0.3 * value + bonus0, n)
        out.append(Candidates(np.concatenate([g.ids[ix], g.ids[n:]]), np.concatenate([g.x[ix], g.x[n:]])))
        aligned.append(np.concatenate([bias[ix], bias[n:]]))
        extra.append(value[ix])
    return out, np.stack(aligned), np.stack(extra)


class Pipeline:
    def __init__(self, root, encoder, cross, screen=None):
        self.config = json.loads((root / "ranking.json").read_text())
        spec = self.config
        if spec["index"] != checksum(root / "index.json") or cross.name != spec["cross"]:
            raise ValueError("Ranking configuration mismatch")
        self.index = Index.load(root, encoder.name)
        self.encoder = Encoder(encoder)
        self.cross = CrossEncoder(cross)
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

    def infer(self, requests, audit=None):
        embeddings = self.encoder.queries([r.query for r in requests])
        pools = [self.index.retrieve(r, e) for r, e in zip(requests, embeddings, strict=True)]
        kept = shortlist(self.models["pool"], pools, 64)
        top = shortlist(self.models["short"], kept, 16)
        extra = preliminary = None
        if self.purposes is not None:
            extra = [self.purposes.compare(g.ids[:WIDTH], e) for g, e in zip(top, embeddings, strict=True)]
            preliminary = [self.purposes.preliminary(x) for x in extra]
        ordered, orders, prefs = prioritize(requests, top, self.index.rows, preliminary)
        hints = np.take_along_axis(prefs, orders, axis=1)
        screen_logits = None
        screening = ordered
        if self.screen is not None:
            scores = self.screen.screen([r.query for r in requests], ordered, self.summaries)
            ordered, hints, screen_logits = screen_shortlist(ordered, hints, scores, preliminary)
        groups = heads(ordered, self.k)
        logits, hidden = cross_scores(self.cross, requests, groups, self.documents, self.limit)
        offsets = hidden @ self.weights
        scores = predict(self.models["first"], augment(groups, logits))
        output = []
        urls = self.index.urls
        for i, (group, s, z) in enumerate(zip(ordered, scores, logits, strict=True)):
            value = group.x[: self.k, -5] + 0.25 * s + 0.5 * z + 4 * hints[i, : self.k] + 1.2 * offsets[i]
            if screen_logits is not None:
                value += 0.5 * screen_logits[i, : self.k]
            if extra:
                value += adjustments(group.ids[: self.k], extra[i])
            if not np.isfinite(value).all():
                raise ValueError("Invalid rank")
            order = [*best(value, len(s)), *range(len(s), len(group.ids))]
            hits = [
                dict(
                    url=urls[group.ids[j]],
                    score=float(value[j]) if j < len(s) else float(value.min() - j),
                    logit=float(z[j]) if j < len(s) else None,
                )
                for j in order
            ]
            result = {"hits": hits}
            if audit and audit[i]:
                result["stages"] = {
                    name: [urls[j] for j in rows.ids]
                    for name, rows in (("pool", pools[i]), ("kept", kept[i]), ("top", group), ("raw", top[i]))
                }
                if screen_logits is not None:
                    result["stages"]["screen"] = [urls[j] for j in screening[i].ids[: screen_logits.shape[1]]]
            output.append(result)
        return output
