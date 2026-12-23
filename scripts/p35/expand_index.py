"""Build the optional operation views and six-way scope classifier on an existing paired index."""

import argparse
import json
import os
from pathlib import Path

import numpy as np
from encoding import Encoder
from indexing import checksum, lines
from operation_views import manifest, records
from passage_rank import learn
from ranking import Index
from scope_model import fit


def build(args):
    root = args.root
    target = root / "expanded"
    if target.exists():
        raise FileExistsError(target)
    index = Index.load(root, args.encoder.name)
    spec = json.loads((root / "ranking.json").read_text())
    if spec["index"] != checksum(root / "index.json"):
        raise ValueError("Mismatched ranking and archive")
    items = list(records(root, index.rows, args.notes))
    # Retain the earlier annotations when learning vocabulary across all six classes.
    terms = [
        x["notes"] + y["notes"] + z["texts"]
        for x, y, z in zip(
            items, lines(root / "segments/profile.jsonl"), lines(root / "segments/texts.jsonl"), strict=True
        )
    ]
    weights = fit(root, index.rows, terms, args.competitors, args.background, args.history, args.additional)
    print("vocabulary", len(weights["words"]), flush=True)
    target.mkdir()
    np.savez(target / "scopes.npz", **weights)
    with (target / "views.jsonl").open("w") as f:
        for row in items:
            print(json.dumps(row, ensure_ascii=False), file=f)
    encoder = Encoder(args.encoder)
    for key, length in (("action", 80), ("detail", 124)):
        m = encoder.batches([r[key] for r in items], length, 32)
        np.save(target / (key + ".npy"), m.astype(np.float16), allow_pickle=False)
        print("encoded", key, m.shape, flush=True)
    del encoder
    cases = json.loads(args.history.read_text()) + json.loads(args.additional.read_text())
    model = learn(root, index, args.encoder, spec, cases, items)
    model.save_model(str(target / "pool.txt"))
    # The manifest is written last. A partial directory must never serve requests.
    (target / "manifest.json").write_text(json.dumps(manifest(root), indent=2) + "\n")
    print("expanded", len(cases), flush=True)


if __name__ == "__main__":
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "encoder", "history", "additional", "background", "competitors"):
        parser.add_argument(name, type=Path)
    parser.add_argument("notes", nargs="+", type=Path)
    build(parser.parse_args())
