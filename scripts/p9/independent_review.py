"""Create a blinded review queue or validate separately supplied multi-page judgments."""

import json
import random
import sys
from pathlib import Path


def queue(rows, seed):
    rng = random.Random(seed)
    result = []
    for row in rows:
        choices = sorted({url for r in rows if r["topic"] == row["topic"] for url in r["gold"]})
        rng.shuffle(choices)
        result.append({"id": row["id"], "query": row["query"], "choices": choices})
    return result


def reconcile(tasks, votes):
    ids = {r["id"] for r in tasks}
    by_id = {v["id"]: v for v in votes}
    if len(ids) != len(tasks) or set(by_id) != ids or len(votes) != len(ids):
        raise ValueError("Incomplete or duplicate review")
    result = []
    for task in tasks:
        v = by_id[task["id"]]
        accepted = v["accepted"]
        if (
            not isinstance(accepted, list)
            or not accepted
            or len(set(accepted)) != len(accepted)
            or not set(accepted).issubset(task["choices"])
        ):
            raise ValueError("Unresolved or invalid judgment")
        result.append(dict(id=task["id"], query=task["query"], gold=accepted))
    return result


if __name__ == "__main__":
    mode, source, arg = sys.argv[1:]
    rows = json.loads(Path(source).read_text())
    if mode == "queue":
        data = queue(rows, int(arg))
    elif mode == "reconcile":
        data = reconcile(rows, json.loads(Path(arg).read_text()))
    else:
        raise ValueError("Expected queue or reconcile")
    print(json.dumps(data, ensure_ascii=False))
