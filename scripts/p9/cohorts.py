"""Validate and freeze a fresh intent cohort separately from a fixed replay."""

import hashlib
import json
import runpy
from pathlib import Path

tools = runpy.run_path(str(Path(__file__).resolve().parents[1] / "unseen-pages.py"))


def freeze(fresh, regression, history, output, second=None):
    replay = json.loads(regression.read_bytes())
    rows = json.loads(fresh.read_bytes())
    past = [q for p in history for q in json.loads(p.read_bytes())]
    groups = [("fresh", rows, fresh), ("regression", replay, regression)]
    if second:
        other = json.loads(second.read_bytes())
        tools["validate"](replay, other)
        groups.append(("regression2", other, second))
        past.extend(other)
    tools["validate"](past + replay, rows)
    manifest = {}
    for name, cohort, path in groups:
        if len(cohort) != 100 or any(x.get("kind") != "intent" for x in cohort):
            raise ValueError("Expected 100 operation-only cases")
        if any(len(set(x["gold"])) != len(x["gold"]) or not x["gold"] for x in cohort):
            raise ValueError("Missing or repeated label")
        inputs = json.dumps([{"query": x["query"]} for x in cohort], ensure_ascii=False).encode()
        manifest[name] = dict(
            labels=hashlib.sha256(path.read_bytes()).hexdigest(),
            inputs=hashlib.sha256(inputs).hexdigest(),
            multiple=sum(len(x["gold"]) > 1 for x in cohort),
        )
        (output / (name + ".json")).write_bytes(inputs)
    (output / "cohorts.json").write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("fresh", type=Path)
    parser.add_argument("regression", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("history", type=Path, nargs="*")
    parser.add_argument("--second", type=Path)
    freeze(**vars(parser.parse_args()))
