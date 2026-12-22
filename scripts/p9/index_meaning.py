"""Validate generated goals by retrieving the original description before indexing."""

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from embed import encode
from transformers import AutoModel, AutoTokenizer


def build(directory, root):
    folder = root / "neural"
    with np.load(folder / "docs.npz", allow_pickle=False) as data:
        urls = data["urls"].tolist()
        docs = data["vectors"]
    generated = dict(json.loads(line) for line in (folder / "generated20.jsonl").read_text().splitlines())
    counts = Counter(generated.values())
    rows = [
        (i, generated[u])
        for i, u in enumerate(urls)
        if u in generated and generated[u].endswith("たい") and counts[generated[u]] == 1
    ]
    model = (
        AutoModel.from_pretrained(directory, local_files_only=True, attn_implementation="eager").eval().half().to("mps")
    )
    tok = AutoTokenizer.from_pretrained(directory, local_files_only=True)
    accepted = {}
    matrix = docs.copy()
    for start in range(0, len(rows), 96):
        batch = rows[start : start + 96]
        sims = encode(model, tok, ["検索クエリ: " + q for i, q in batch]) @ docs.T
        keep = [(i, q) for (i, q), s in zip(batch, sims, strict=True) if np.count_nonzero(s > s[i]) < 100]
        if keep:
            values = encode(model, tok, ["検索文書: " + q for i, q in keep])
            for (i, q), v in zip(keep, values, strict=True):
                accepted[urls[i]] = q
                vec = 0.6 * v + 0.4 * docs[i]
                matrix[i] = vec / np.linalg.norm(vec)
    if not accepted or not np.isfinite(matrix).all():
        raise ValueError("invalid generated index")
    np.savez(folder / "meaning.npz", urls=urls, vectors=matrix)
    specs = dict(json.loads(line) for line in (folder / "specs.jsonl").read_text().splitlines())
    (root / "e5/facts20.json").write_text(
        json.dumps({u: [accepted.get(u, ""), specs[u].get("output", "")[:130]] for u in urls}, ensure_ascii=False)
    )
    print(len(generated), len(rows), len(accepted))


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
