"""Group-wise hard negatives. No artificial insertion of missing positives into the pool."""

import hashlib

import lightgbm as lgb
import numpy as np
from ranking import best, shortlist


def canonical(url):
    return url.split("#", 1)[0].rstrip("/")


def labels(groups, golds):
    return [np.fromiter((j in known for j in g.ids), dtype=np.int32) for g, known in zip(groups, golds, strict=True)]


def mine(group, target, stage):
    if stage == "pool":
        # Keep disagreements between retrieval channels and examples near the 64 cut.
        prior = group.x[:, 2:25:5]
        negatives = np.unique(
            np.concatenate([best(col, 20) for col in prior.T] + [best(prior.mean(1), 80), np.arange(0, len(target), 6)])
        )
    elif stage == "short":
        # Use the actual out-of-fold 64, with the 5/6 boundary in the loss.
        negatives = np.arange(len(target))
    elif stage == "first":
        negatives = np.arange(len(target))
    else:
        raise ValueError(stage)
    selected = np.union1d(negatives, np.flatnonzero(target))
    return group.x[selected], target[selected]


def fit(groups, golds, stage, rounds=None):
    sizes = []
    features = []
    y = []
    for g, target in zip(groups, labels(groups, golds), strict=True):
        if not target.any() or target.all():
            continue
        x, t = mine(g, target, stage)
        sizes.append(len(x))
        features.append(x)
        y.append(t)
    if not sizes:
        raise ValueError("No usable groups")
    truncation, iterations = {"pool": (64, 75), "short": (5, 64), "first": (1, 45)}[stage]
    params = dict(
        objective="lambdarank",
        metric="ndcg",
        learning_rate=0.065,
        lambdarank_truncation_level=truncation,
        num_leaves=13 if stage != "first" else 7,
        min_data_in_leaf=30,
        lambda_l2=2.0,
        feature_fraction=0.82,
        max_bin=100,
        num_threads=4,
        verbosity=-1,
        seed=35,
        deterministic=True,
        force_col_wise=True,
    )
    data = lgb.Dataset(np.concatenate(features), label=np.concatenate(y), group=sizes)
    return lgb.train(params, data, num_boost_round=rounds or iterations)


def fold(key, count=4):
    return int(hashlib.sha256(key.encode()).hexdigest(), 16) % count


def held_out(groups, golds, folds, stage, k):
    """Each group's shortlist is mined without fitting the upstream stage on that group."""
    if len(set(folds)) < 2 or len(groups) != len(folds) or len(groups) != len(golds):
        raise ValueError("At least two distinct folds are required")
    output = [None] * len(groups)
    for f in sorted(set(folds)):
        train = [i for i, v in enumerate(folds) if v != f]
        valid = [i for i, v in enumerate(folds) if v == f]
        model = fit([groups[i] for i in train], [golds[i] for i in train], stage)
        subset = shortlist(model, [groups[i] for i in valid], k)
        for i, g in zip(valid, subset, strict=True):
            output[i] = g
    return output


def fit_projection(hidden, semantic, shortlist_scores, hints, targets):
    """Fit the residual preference for a positive over each retrieved hard negative."""
    from scipy.optimize import minimize
    from scipy.special import expit, log_expit

    # No positive-positive comparisons and no examples with an absent gold page.
    good = targets.astype(bool)
    i, j = np.where((~good) & good.any(axis=1, keepdims=True))
    if not len(i):
        raise ValueError("No contrastive pairs")
    positive = good.argmax(axis=1)[i]
    features = (hidden[i, positive] - hidden[i, j]).astype(np.float64)
    scale = np.maximum(features.std(axis=0), 1e-3)
    features /= scale
    prior = semantic + 0.5 * shortlist_scores + 1.4 * hints
    offset = 0.6 * (prior[i, positive] - prior[i, j])

    def objective(weights):
        delta = features @ weights + offset
        loss = -log_expit(delta).mean() + 0.05 * (weights @ weights)
        gradient = -features.T @ expit(-delta) / len(delta) + 0.1 * weights
        return loss, gradient

    result = minimize(objective, np.zeros(features.shape[1]), jac=True, method="L-BFGS-B", options={"maxiter": 100})
    if not np.isfinite(result.x).all() or not result.success:
        raise ValueError("Pairwise projection did not converge")
    return (result.x / scale).astype(np.float32)
