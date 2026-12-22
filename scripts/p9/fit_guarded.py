"""Refit a residual on historical CPU pools, weighting missed top-five positives."""

import json
import sys
from pathlib import Path

import numpy as np
from fit_delta import fit, norm

from katala_web_research.rank_delta import features


def refit(lines, destination):
    groups = []
    seen = set()
    missed = 0
    for line in lines:
        case, hits = json.loads(line)
        if case["id"] in seen:
            raise ValueError("Duplicate question")
        seen.add(case["id"])
        labels = {norm(u) for u in case["gold"]}
        y = np.array([norm(h[0]) in labels for h in hits], dtype=bool)
        if not y.any() or y.all():
            continue
        x = np.asarray([features(h[3]) for h in hits])
        scores = np.asarray([h[2] for h in hits])
        group = x, scores, y
        groups.append(group)
        if not y[:5].any():
            missed += 1
            groups.append(group)
    if len(groups) - missed < 300:
        raise ValueError("Insufficient independent groups")
    weights = fit(groups)
    destination.write_text(json.dumps(weights.tolist(), allow_nan=False))
    print(len(seen), len(groups) - missed, missed)


if __name__ == "__main__":
    refit(sys.stdin, Path(sys.argv[1]))
