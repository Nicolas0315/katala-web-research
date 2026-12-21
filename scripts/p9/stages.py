"""Summarize stages in a local routing audit without reading the query text."""

import csv
import statistics
import sys
from pathlib import Path


def summarize(rows):
    ids = {r["ID"] for r in rows}
    if not rows or len(rows) != len(ids):
        raise ValueError("Missing or repeated query")
    ranks = [int(r["最終順位"]) for r in rows]
    cpu = [int(r["正解CPU順位"]) for r in rows]
    counts = [int(r["全候補"]) for r in rows]
    if any(not 0 <= k <= size for k, size in zip(ranks, counts, strict=True)):
        raise ValueError("Invalid rank")
    return [
        len(rows),
        statistics.median(counts),
        sum(k > 0 for k in ranks),
        *[sum(0 < k <= limit for k in cpu) for limit in (64, 32, 16)],
        sum(0 < k <= 5 for k in ranks),
        ranks.count(1),
    ]


if __name__ == "__main__":
    writer = csv.writer(sys.stdout)
    writer.writerow(["計測", "件数", "候補数中央値", "全候補到達", "CPU64", "CPU32", "CPU16", "Hit@5", "Hit@1"])
    for p in map(Path, sys.argv[1:]):
        with p.open(encoding="utf-8-sig") as f:
            writer.writerow([p.stem, *summarize(list(csv.DictReader(f)))])
