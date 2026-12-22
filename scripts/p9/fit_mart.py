"""Train an optional LambdaMART model on pre-rerank pools, validating on later questions."""

import json
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
from fit_delta import norm

from katala_web_research.rank_delta import features


def compact(node):
    if "leaf_value" in node:
        return node["leaf_value"]
    if node["decision_type"] != "<=":
        raise ValueError("Unsupported split")
    return [node["split_feature"], node["threshold"], compact(node["left_child"]), compact(node["right_child"])]


def train(groups):
    x, y, _ = zip(*groups, strict=True)
    data = lgb.Dataset(np.vstack(x), label=np.concatenate(y), group=list(map(len, y)))
    return lgb.train(
        dict(
            objective="lambdarank",
            num_leaves=12,
            max_depth=5,
            learning_rate=0.08,
            min_data_in_leaf=35,
            num_threads=4,
            verbosity=-1,
            seed=31,
        ),
        data,
        num_boost_round=48,
    )


def main(dest):
    groups = []
    ids = set()
    for line in sys.stdin:
        case, hits = json.loads(line)
        if case["id"] in ids:
            raise ValueError("Duplicate id")
        ids.add(case["id"])
        gold = set(map(norm, case["gold"]))
        y = np.array([int(norm(h[0]) in gold) for h in hits])
        if y.any() and not y.all():
            groups.append((np.array([features(h[3]) for h in hits]), y, np.array([h[2] for h in hits])))
    if len(groups) < 500:
        raise ValueError("Insufficient training groups")
    dev = groups[-200:]
    model = train(groups[:-200])
    pred = [model.predict(x, num_threads=1) for x, _, _ in dev]
    print(len(ids), len(groups))
    for scale in [0, 0.5, 1, 2, 4, 8]:
        print(
            scale,
            [
                sum(
                    int(y[np.argsort(-(s + scale * p), kind="stable")[:k]].any())
                    for (_, y, s), p in zip(dev, pred, strict=True)
                )
                for k in (1, 5)
            ],
        )
    forest = train(groups)
    trees = [compact(t["tree_structure"]) for t in forest.dump_model()["tree_info"]]
    dest.write_text(json.dumps(trees, allow_nan=False))
    from katala_web_research.mart import predict

    x = np.vstack([v[0] for v in dev])
    np.testing.assert_allclose(forest.predict(x), [predict(trees, row) for row in x], atol=1e-6)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
