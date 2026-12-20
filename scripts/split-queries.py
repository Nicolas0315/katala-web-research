"""Validate Japanese search splits, export blind inputs and hash all inputs."""

import hashlib
import json
import re
import unicodedata
from pathlib import Path


def split(train: Path, dev: Path, test: Path, output: Path) -> None:
    seen: set[str] = set()
    report = {}
    for label, path in (("train", train), ("dev", dev), ("test", test)):
        data = path.read_bytes()
        rows = json.loads(data)
        if not rows:
            raise ValueError(f"Empty {label} split")
        for row in rows:
            query = unicodedata.normalize("NFKC", row["query"]).casefold()
            key = re.sub(r"[_\W]+", "", query)
            if not key or key in seen or not isinstance(row["gold"], list) or not row["gold"]:
                raise ValueError(f"Invalid or repeated question in {label}")
            seen.add(key)
        report[label] = {"count": len(rows), "sha256": hashlib.sha256(data).hexdigest()}
        if label == "test":
            inputs = json.dumps([{"query": row["query"]} for row in rows], ensure_ascii=False)
    output.mkdir(exist_ok=True, parents=True)
    (output / "inputs.json").write_text(inputs, encoding="utf-8")
    (output / "splits.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    import sys

    split(*(Path(name) for name in sys.argv[1:]))
