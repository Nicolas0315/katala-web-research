"""Fit pairwise selection and compare pairwise and listwise on a temporal split."""

import json
import sys
from pathlib import Path

import numpy as np

from katala_web_research.listwise import coarse, fine
from katala_web_research.meaning import query


def train(groups, method):
    x = np.vstack([a for a, y in groups])
    y = np.concatenate([y / y.sum() for a, y in groups])
    start = np.cumsum([0] + [len(a) for a, y in groups[:-1]])
    idx = np.repeat(np.arange(len(groups)), [len(a) for a, y in groups])
    if method == "pair":
        x = np.vstack([a[y].mean(0) - a[~y][:32] for a, y in groups])
    import torch

    data = torch.tensor(x, dtype=torch.float64)
    w = torch.zeros(x.shape[1], dtype=torch.float64, requires_grad=True)
    opt = torch.optim.LBFGS([w], max_iter=60, line_search_fn="strong_wolfe")

    def step():
        opt.zero_grad()
        z = data @ w
        if method == "pair":
            loss = torch.nn.functional.softplus(-z).mean() + 0.001 * w.square().sum()
        else:
            index = torch.tensor(idx)
            maxima = torch.full((len(start),), -torch.inf, dtype=z.dtype).scatter_reduce(0, index, z.detach(), "amax")
            z = z - maxima[index]
            loss = (
                torch.zeros(len(start), dtype=z.dtype).scatter_add(0, index, torch.exp(z)).log().sum()
                - z @ torch.tensor(y)
            ) / len(start) + 0.006 * w.square().sum()
        loss.backward()
        return loss

    opt.step(step)
    return w.detach().numpy()


def norm(s):
    return s.split("#")[0].rstrip("/")


def build(path, source):
    facts = json.loads((path / "screened.json").read_text())
    docs = {u: d for u, d, *_ in json.loads((path / "purpose.json").read_text())}
    cases = []
    for line in source:
        q, rows = json.loads(line)
        gold = set(map(norm, q["gold"]))
        y = np.array([norm(u) in gold for u, *_ in rows], dtype=bool)
        if not y.any() or y.all():
            continue
        cases.append(
            (np.array([coarse(s, m) for u, t, s, m in rows]), y, rows, query(q["query"]), int(q["id"][1:3]) >= 22)
        )
    for final in [False, True]:
        w = train([(x, y) for x, y, _, _, dev in cases if final or not dev], "pair")
        trainset = []
        test = []
        for x, y, rows, q, dev in cases:
            ix = np.argsort(-(x @ w), kind="stable")[:64]
            a = np.array(
                [
                    fine(
                        x[i].tolist(),
                        q,
                        rows[i][0],
                        rows[i][1],
                        docs.get(rows[i][0], ""),
                        *facts.get(rows[i][0], ["", ""]),
                    )
                    for i in ix
                ]
            )
            if dev and not final:
                test.append((a, y[ix]))
            elif y[ix].any():
                trainset.append((a, y[ix]))
        print("selection", len(cases), len(trainset), len(test), sum(y.any() for a, y in test), flush=True)
        for method in ["list"] if final else ["pair", "list"]:
            v = train(trainset, method)
            print(method, [sum(y[np.argsort(-(a @ v))[:k]].any() for a, y in test) for k in (1, 5)], flush=True)
        if final:
            (path / "listwise.json").write_text(json.dumps([w.tolist(), v.tolist()], allow_nan=False))


if __name__ == "__main__":
    import torch

    torch.set_num_threads(2)
    build(Path(sys.argv[1]), sys.stdin)
