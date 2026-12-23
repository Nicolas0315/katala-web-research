"""Add passage evidence before each cut without changing the downstream feature layout."""

import argparse
import json
from pathlib import Path

import numpy as np
from indexing import checksum
from ranking import Candidates, Index, Request, best, channel
from routing import PREFIX, PRODUCTS, Router
from segments import SegmentIndex
from signals import grams


def augmented(shard, request, scores, passages, overlap, *, lexical=None):
    """Union the new proposals, then rank each signal within the same document set."""
    goals, body, *profiles = passages
    if len(profiles) not in (0, 1, 3):
        raise ValueError("Unrecognized profile channels")
    combined = (sum(scores) + goals + body + sum(profiles)) / (len(scores) + len(passages))
    extra = [goals, body, overlap.scores(grams(request.query)), *profiles, combined]
    group = (
        shard.from_scores(request, scores, extra)
        if lexical is None
        else shard.from_scores(request, scores, extra, lexical=lexical)
    )
    ids = np.searchsorted(shard.indices, group.ids)
    x = np.column_stack([group.x, *[channel(s[ids]) for s in extra]]).astype(np.float32)
    return group, x


def manifest(root, spec):
    return dict(
        version=1,
        training=spec["training"],
        sections=checksum(root / "segments/segments.json"),
        routing=checksum(root / "routing.json"),
        model=checksum(root / "segments/pool.txt"),
    )


def load(root, index, spec, views=None):
    import lightgbm as lgb

    folder = root / "segments"
    if json.loads((folder / "pool.json").read_text()) != manifest(root, spec):
        raise ValueError("Invalid passage model")
    if views is not None:
        return SegmentIndex(root, index, views.entries), views.model
    return SegmentIndex(root, index), lgb.Booster(model_file=str(folder / "pool.txt"))


def train(root, encoder, training):
    spec = json.loads((root / "ranking.json").read_text())
    if spec["training"] != checksum(training) or spec["index"] != checksum(root / "index.json"):
        raise ValueError("Training data or index mismatch")
    index = Index.load(root, encoder.name)
    model = learn(root, index, encoder, spec, json.loads(training.read_text()))
    model.save_model(str(root / "segments/pool.txt"))
    (root / "segments/pool.json").write_text(json.dumps(manifest(root, spec), indent=2) + "\n")


def learn(root, index, encoder, spec, rows, entries=None):
    from encoding import Encoder
    from learning import fit
    from train import examples

    segments = SegmentIndex(root, index, entries)
    router = Router(root, index, spec)
    requests, golds, _ = examples(index, rows)
    model = Encoder(encoder)
    if entries is not None:
        model.prepare_queries()
    else:
        model.prepare_inference()
    groups = []
    for implicit in (True, False):
        for start in range(0, len(requests), 4):
            chunk = requests[start : start + 4]
            named = [Request(PRODUCTS[r.host] + "で" + PREFIX.sub("", r.query), r.host) for r in chunk]
            v = model.queries([PREFIX.sub("", r.query) if implicit else r.query for r in named])
            for r, vec, extra in zip(named, v, segments.scan(v), strict=True):
                shard = index.shards[r.host]
                if implicit:
                    vec = (vec + router.shift(r.host)) / router.shift_norm(r.host, vec)
                scores = [m @ vec for m in shard.vectors]
                g, x = augmented(shard, r, scores, [a[shard.indices] for a in extra], segments.words[r.host])
                # Mine the first 128 disagreements without injecting missing positives.
                cols = [2, 7, 12, *range(2 - 5 * (len(extra) + 2), 0, 5)]
                keep = best(x[:, cols].mean(1), 128)
                groups.append(Candidates(g.ids[keep], x[keep]))
    return fit(groups, list(golds) * 2, "short", rounds=78 if entries is None else 96)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("root", "encoder", "training"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    train(args.root, args.encoder, args.training)
