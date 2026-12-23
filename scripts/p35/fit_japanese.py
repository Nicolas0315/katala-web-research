"""Fit a second, Japanese screen on archived intents and hard negatives from the serving shortlist."""

import argparse
import json
import os
from pathlib import Path

import lightgbm as lgb
import mlx.core as mx
import numpy as np
from compact_cross import cast
from encoding import Encoder
from indexing import checksum
from japanese_rank import Japanese, dependencies
from mlx import optimizers
from paired_screen import description
from purpose_vectors import Purposes
from ranking import Index, Request
from routing import PREFIX, PRODUCTS
from selection import Selector
from train import examples

SEED = 35036
BATCH = 16
EPOCHS = 2


def mine(rows, named, encoder, selector, models, purposes):
    original, golds, _ = examples(selector.index, rows)
    requests = [
        Request((PRODUCTS[q.host] + "で" if named else "") + PREFIX.sub("", q.query), q.host if named else "auto")
        for q in original
    ]
    for i in range(0, len(requests), 4):
        batch = requests[i : i + 4]
        v = encoder.queries([q.query for q in batch])
        plans = selector.plan(batch, v)
        valid = [j for j, p in enumerate(plans) if p is not None]
        if not valid:
            continue
        active = [plans[j] for j in valid]
        groups = selector.reduce(active, selector.retain(active, models[0]), models[1])
        for j, plan, g in zip(valid, active, groups, strict=True):
            ids = g.ids[:12]
            positive = np.array([k in golds[i + j] for k in ids])
            if not positive.any() or (~positive).sum() < 5:
                continue
            bias, _, preliminary = selector.hints(plan, g.ids, v[j], purposes)
            prior = g.x[:12, -5] + bias[:12] + np.array([preliminary.get(k, 0.0) for k in ids])
            yield plan.request.query, ids, np.flatnonzero(positive), np.flatnonzero(~positive), prior


def fit(model, data, texts):
    if len(data) < BATCH:
        raise ValueError("Too few candidate groups")
    tokens = {i: model.tokens(texts(i))[:96] for i in np.unique([a[1] for a in data])}
    rng = np.random.default_rng(SEED)
    optimizer = optimizers.AdamW(learning_rate=1.2e-5, weight_decay=0.01)
    params = cast(model.trainable(), mx.float32)

    def objective(updated, b, prior):
        logits = model.forward(b, model.replace(updated)).reshape(-1, 5)
        scores = logits * 0.65 + prior * 0.12
        return (mx.logsumexp(scores, axis=1) - scores[:, 0]).mean()

    grad_fn = mx.value_and_grad(objective)
    for epoch in range(EPOCHS):
        losses = []
        chosen = rng.permutation(len(data))
        for off in range(0, len(chosen) - BATCH + 1, BATCH):
            queries, docs, bias = [], [], []
            for ii in chosen[off : off + BATCH]:
                q, ids, pos, neg, pr = data[ii]
                # One actual match and four competitors, including the two highest false positives.
                ix = [rng.choice(pos), *neg[:2], *rng.choice(neg[2:], 2, replace=False)]
                queries.append(q)
                docs.append([tokens[j] for j in ids[ix]])
                bias.append(np.clip(pr[ix] - pr[ix].max(), -4.0, 0.0))
            b = model.batch(queries, docs)
            val, g = grad_fn(params, mx.array(b), mx.array(np.array(bias), dtype=mx.float32))
            g, _ = optimizers.clip_grad_norm(g, 1.0)
            params = optimizer.apply_gradients(g, params)
            mx.eval(params, optimizer.state, val)
            if not np.isfinite(float(val)):
                raise ValueError("Non-finite training loss")
            losses.append(float(val))
        print("epoch", epoch + 1, "loss", np.mean(losses), flush=True)
    return params


def train(args):
    root = args.root
    rank = json.loads((root / "ranking.json").read_text())
    if rank["training"] != checksum(args.history):
        raise ValueError("Use the same history as the base ranker")
    index = Index.load(root, args.encoder.name)
    selector = Selector(root, index, rank)
    if not selector.detail or selector.detail.profile is None:
        raise ValueError("Build the contextual passages first")
    encoder = Encoder(args.encoder)
    encoder.prepare_queries()
    purposes = Purposes(root, index)
    models = []
    for key in ("pool", "short"):
        path = root / (key + ".txt")
        if checksum(path) != rank["models"][key]:
            raise ValueError("Base ranker mismatch")
        models.append(lgb.Booster(model_file=str(path)))
    data = []
    history = json.loads(args.history.read_text())
    more = json.loads(args.additional.read_text())
    keys = [PREFIX.sub("", row["query"]).strip() for row in history + more]
    if len(set(keys)) != len(keys):
        raise ValueError("Repeated operation")
    for rows, named in ((history, True), (more, False)):
        data.extend(mine(rows, named, encoder, selector, models, purposes))
        print("mined", len(data), "groups", flush=True)
    model = Japanese(args.model)

    def document(j):
        return description(index.rows[j], selector.detail.texts[j])

    params = fit(model, data, document)
    directory = root / "japanese"
    directory.mkdir(exist_ok=False)
    head = directory / "head.safetensors"
    mx.save_safetensors(str(head), params)
    model.load_head(head)
    meta = dict(
        dependencies=dependencies(root, args.model),
        weights=checksum(head),
        history=rank["training"],
        additional=checksum(args.additional),
        examples=len(keys),
        groups=len(data),
        seed=SEED,
        epochs=EPOCHS,
    )
    (directory / "model.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("root", "model", "encoder", "history", "additional"):
        parser.add_argument(k, type=Path)
    train(parser.parse_args())
