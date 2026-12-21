"""Extract mistaken top predictions from a past scoring export, once per query."""

import csv
import json
import sys
from pathlib import Path


def mine(labels, export, condition):
    questions = {x["id"]: x for x in json.loads(Path(labels).read_text())}
    with open(export, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row["条件"] != condition or row["並列数"] != "1" or row["試行"] != "0":
                continue
            item = questions.pop(row["ID"])
            if row["順位"] != "1" and row["1"]:
                yield [item, [{"url": row["1"]}]]
    if questions:
        raise ValueError("Incomplete previous run")


if __name__ == "__main__":
    for pair in mine(*sys.argv[1:]):
        print(json.dumps(pair, ensure_ascii=False))
