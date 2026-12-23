"""Compare paired JSONL traces containing id, gold (URL list) and urls (top five)."""

import argparse
import json
from pathlib import Path


def read(path):
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        item = json.loads(line)
        key = item["id"]
        gold = item["gold"]
        urls = item["urls"]
        if (
            not isinstance(key, str)
            or not key
            or key in result
            or not isinstance(gold, list)
            or not gold
            or not isinstance(urls, list)
            or not all(isinstance(v, str) and v for v in gold + urls)
        ):
            raise ValueError("Invalid regression trace")
        result[key] = (set(gold), next((j for j, u in enumerate(urls[:5], 1) if u in gold), 0))
    if not result:
        raise ValueError("Empty trace")
    return result


def compare(base, current):
    if base.keys() != current.keys() or any(base[i][0] != current[i][0] for i in base):
        raise ValueError("Unpaired labels")
    report = {}
    for k in (1, 5):
        prev, now = ({i for i, (_, r) in rows.items() if 0 < r <= k} for rows in (base, current))
        report[f"hit@{k}"] = dict(before=len(prev), after=len(now), lost=sorted(prev - now), gained=sorted(now - prev))
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("current", type=Path)
    args = p.parse_args()
    result = compare(read(args.base), read(args.current))
    print(json.dumps(result, indent=2))
    raise SystemExit(int(any(row["after"] < row["before"] for row in result.values())))
