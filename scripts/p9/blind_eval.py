"""Freeze author-provided labels before retrieval and score primary and accepted URLs separately."""

import hashlib
import json
import sys
from pathlib import Path


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def norm(url):
    return url.split("#")[0].rstrip("/")


def freeze(rows, folder):
    ids = [r["id"] for r in rows]
    if not rows or len(set(ids)) != len(ids) or any(not r["query"].strip() or not r["gold"] for r in rows):
        raise ValueError("Missing or duplicate labels")
    inputs = [{"id": r["id"], "query": r["query"]} for r in rows]
    folder.mkdir(exist_ok=False)
    for key, data in (("inputs", inputs), ("labels", rows)):
        (folder / f"{key}.json").write_text(json.dumps(data, ensure_ascii=False))
    return digest(rows)


def score(rows, predictions, expected):
    if digest(rows) != expected or len(rows) != len(predictions):
        raise ValueError("Mismatched benchmark")
    result = []
    for label, pred in zip(rows, predictions, strict=True):
        if label["id"] != pred["id"]:
            raise ValueError("Mismatched order")
        urls = list(map(norm, pred["urls"]))
        gold = list(map(norm, label["gold"]))

        def rank(accepted):
            return next((i for i, u in enumerate(urls, 1) if u in accepted), 0)

        result.append({"id": pred["id"], "primary": rank(gold[:1]), "accepted": rank(gold)})
    return result


if __name__ == "__main__":
    command, source, destination, *args = sys.argv[1:]
    labels = json.loads(Path(source).read_text())
    if command == "freeze":
        print(freeze(labels, Path(destination)))
    elif command == "score":
        print(json.dumps(score(labels, json.loads(Path(destination).read_text()), args[0])))
    else:
        raise ValueError("Expected freeze or score")
