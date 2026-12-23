"""Fit on earlier labeled top-five lists and separate background goals. No URL lookup table."""

import json
import math
import sys
from collections import Counter
from pathlib import Path

from katala_web_research.goal_comparison import features, grams


def fit(examples, background):
    positive, negative = Counter(), Counter()
    pairs = []
    for row in examples:
        q = row["query"]
        positive.update(grams(q))
        urls = row["urls"][:5]
        if row["gold"] not in urls:
            continue
        k = urls.index(row["gold"])
        good = features(q, urls[k], k)
        for j, u in enumerate(urls):
            if j != k:
                pairs.append([a - b for a, b in zip(good, features(q, u, j), strict=True)])
    if not pairs or not background:
        raise ValueError("Both labels and background are required")
    for q in background:
        negative.update(grams(q))
    scale = len(examples) / len(background)
    scope = {
        g: round(math.log((positive[g] + 1) / (negative[g] * scale + 1)), 5)
        for g in sorted(positive.keys() | negative.keys())
        if positive[g] + negative[g] >= 2
    }
    # Pairwise logistic regression with a positive retrieval prior and nonnegative evidence.
    w = [2.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    for _ in range(180):
        grad = [0.0] * len(w)
        for x in pairs:
            err = 1 / (1 + math.exp(sum(a * b for a, b in zip(w, x))))
            for j, a in enumerate(x):
                grad[j] += a * err
        w = [max(0.0, a + 1.2 * (g / len(pairs) - 0.003 * a)) for a, g in zip(w, grad)]
    return dict(version=1, rank=w, scope=scope)


if __name__ == "__main__":
    file, output = map(Path, sys.argv[1:])
    data = fit(**json.loads(file.read_text()))
    with output.open("x") as f:
        json.dump(data, f, ensure_ascii=False)
    print(data["rank"], len(data["scope"]))
