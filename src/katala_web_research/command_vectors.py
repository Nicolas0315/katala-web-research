"""Build an auxiliary vector index without changing the document vectors."""

import json
from pathlib import Path


def prepare(directory: Path) -> int:
    import numpy as np

    from .dense import Encoder

    rows = json.loads((directory / "commands.json").read_text(encoding="utf-8"))
    if not rows:
        raise ValueError("No official CLI descriptions in this archive")
    vectors = []
    model = Encoder(directory, 6)
    for start in range(0, len(rows), 32):
        batch = rows[start : start + 32]
        texts = ["passage: " + r["command"] + " " + r["description"] + " " + " ".join(r["aliases"]) for r in batch]
        vectors.append(model.encode(texts))
    temp = directory / "commands.tmp.npz"
    np.savez(temp, urls=np.array([r["url"] for r in rows]), vectors=np.vstack(vectors))
    temp.replace(directory / "commands.npz")
    return len(rows)


if __name__ == "__main__":
    import sys

    print(prepare(Path(sys.argv[1])))
