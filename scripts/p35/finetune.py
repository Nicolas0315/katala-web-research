"""Fit a local screening model using only the existing out-of-fold training groups."""

import mlx.core as mx
import numpy as np
from compact_cross import CompactReranker, cast, description, fingerprint
from indexing import checksum
from learning import labels
from mlx import optimizers
from mlx.utils import tree_flatten


def fit_screen(path, root, rows, requests, groups, golds, hints):
    model = CompactReranker(path)
    encodings = {}
    for g in groups:
        for j in g.ids[:8]:
            if j not in encodings:
                encodings[j] = model.tokens(description(rows[j]))
    tokens = model.batch([r.query for r in requests], [[encodings[j] for j in g.ids[:8]] for g in groups], 128)
    tokens = tokens.reshape(len(groups), 8, -1)
    targets = np.stack(labels(groups, golds))[:, :8].astype(bool)
    previous = np.stack([g.x[:8, -5] for g in groups]) + hints
    # Sample one positive, the two highest misses and two other hard negatives.
    valid = np.where(targets.any(axis=1) & ((~targets).sum(axis=1) >= 4))[0]
    batch = 12
    if len(valid) < batch:
        raise ValueError("Insufficient training groups with hard negatives")
    rng = np.random.default_rng(722)
    optimizer = optimizers.AdamW(learning_rate=1e-5, weight_decay=0.01)
    params = cast(model.trainable(), mx.float32)

    def loss(weights, inputs, prior):
        logits = model.encode(inputs, model.replace(weights)).reshape(-1, 5)
        return -mx.mean(mx.log(mx.softmax(logits * 0.7 + prior * 0.5, axis=-1)[:, 0] + 1e-7))

    step = mx.value_and_grad(loss)
    for _ in range(2):
        indices = valid.copy()
        rng.shuffle(indices)
        for start in range(0, len(indices) - batch + 1, batch):
            ii = indices[start : start + batch]
            selected = []
            for i in ii:
                pos = np.where(targets[i])[0]
                neg = np.where(~targets[i])[0]
                sampled = neg[:2].tolist() + rng.choice(neg[2:], 2, replace=False).tolist()
                selected.append([rng.choice(pos)] + sampled)
            ix = (ii[:, None], np.asarray(selected))
            word_ids = mx.array(tokens[ix].reshape(batch * 5, -1))
            value, grad = step(params, word_ids, mx.array(previous[ix], dtype=mx.float32))
            grad, _ = optimizers.clip_grad_norm(grad, 1.0)
            params = optimizer.apply_gradients(grad, params)
            mx.eval(params, optimizer.state, value)
            if not np.isfinite(float(value)):
                raise ValueError("Nonfinite training loss")
    output = root / "screen.safetensors"
    mx.save_safetensors(str(output), dict(tree_flatten(params)))
    return dict(weights=checksum(output), base=fingerprint(path))
