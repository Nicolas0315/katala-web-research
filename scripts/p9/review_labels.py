"""Apply documented label decisions to a separate replay, never the frozen cohort."""

import csv
import json
import sys
from pathlib import Path


def review(rows, decisions, available):
    by_id = {r["id"]: r for r in rows}
    if len(by_id) != len(rows):
        raise ValueError("Duplicate question")
    seen = set()
    for key, action, original, other, extra, note in decisions:
        q = by_id[key]
        if key in seen or original not in q["gold"] or not note.strip() or other not in available:
            raise ValueError(f"Invalid review for {key}")
        seen.add(key)
        if action == "追加":
            if extra not in available or extra in q["gold"]:
                raise ValueError(f"Invalid alternative for {key}")
            q["gold"].append(extra)
        elif action in ("保留", "維持") and not extra:
            if action == "保留":
                q["review"] = "hold"
        else:
            raise ValueError(f"Unknown decision for {key}")
    return rows


if __name__ == "__main__":
    cohort, decisions, index, destination = map(Path, sys.argv[1:])
    with decisions.open(encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        next(reader)
        result = review(json.loads(cohort.read_text()), reader, {r[0] for r in json.loads(index.read_text())})
    with destination.open("x", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=False, indent=1)
