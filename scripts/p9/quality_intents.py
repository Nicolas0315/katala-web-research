"""Keep unique questions supported by an independent E5 retrieval check."""

import json
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from katala_web_research.dense import Encoder


def select(root: Path):
    path = root / "neural"
    rows = [json.loads(s) for s in (path / "llm-intents.jsonl").read_text().splitlines()]
    counts = Counter(q for u, q, d in rows)
    with np.load(root / "e5/index.npz", allow_pickle=False) as data:
        urls = data["urls"].tolist()
        matrix = data["vectors"]
    ids = {u: i for i, u in enumerate(urls)}
    enc = Encoder(root / "e5", 6)
    chosen = []
    rows = [
        (u, q)
        for u, q, d in rows
        if u in ids
        and counts[q] == 1
        and 10 <= len(q) <= 70
        and re.search("たい|には|方法", q)
        and not re.search("コマンド名|資料|質問|API名|出力する以下|^例", q)
    ]
    for i in range(0, len(rows), 32):
        batch = rows[i : i + 32]
        scores = enc.encode(["query: " + q for _, q in batch]) @ matrix.T
        for (u, q), s in zip(batch, scores, strict=True):
            if (s > s[ids[u]]).sum() < 100:
                chosen.append((u, q))
    print(len(rows), len(chosen))
    (path / "accepted.jsonl").write_text("".join(json.dumps(pair, ensure_ascii=False) + "\n" for pair in chosen))


if __name__ == "__main__":
    select(Path(sys.argv[1]))
