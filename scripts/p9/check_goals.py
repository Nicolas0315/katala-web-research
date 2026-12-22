"""Screen multilingual summaries against original conditions and retrieval evidence."""

import json
import re
import sys
from collections import Counter
from pathlib import Path

from katala_web_research.contrast import OPPOSITES, constraints


def compatible(text, desc):
    source = constraints(desc)
    goal = constraints(text)
    if any(
        (x in source and y in goal and y not in source) or (y in source and x in goal and x not in source)
        for x, y in OPPOSITES
    ):
        return False
    critical = {
        "without",
        "recursive",
        "ascending",
        "descending",
        "async",
        "horizontal",
        "vertical",
        "negative",
        "positive",
    }
    if (source ^ goal) & critical:
        return False
    return not (set(re.findall(r"\d+", text)) - set(re.findall(r"\d+", desc)))


def build(root, model_path):
    import numpy as np
    from embed import encode
    from transformers import AutoModel, AutoTokenizer

    folder = root / "neural"
    generated = dict(json.loads(line) for line in (folder / "generated20.jsonl").read_text().splitlines())
    docs = {u: d for u, d, *_ in json.loads((root / "e5/purpose.json").read_text())}
    facts = json.loads((root / "e5/facts20.json").read_text())
    counts = Counter(generated.values())
    with np.load(folder / "docs.npz", allow_pickle=False) as archive:
        urls = archive["urls"].tolist()
        matrix = archive["vectors"]
    proposals = [
        (i, generated[u])
        for i, u in enumerate(urls)
        if u in generated
        and counts[generated[u]] == 1
        and generated[u].endswith(("たい", "ます", "する", "できる", "可能です"))
        and compatible(generated[u], docs[u][:260] + " " + facts[u][1])
    ]
    model = (
        AutoModel.from_pretrained(model_path, local_files_only=True, attn_implementation="eager")
        .eval()
        .half()
        .to("mps")
    )
    tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True)
    accepted = {}
    vectors = matrix.copy()
    for k in range(0, len(proposals), 96):
        batch = proposals[k : k + 96]
        scores = encode(model, tokenizer, ["検索クエリ: " + q for i, q in batch]) @ matrix.T
        keep = [
            (i, q)
            for (i, q), s in zip(batch, scores, strict=True)
            if np.isfinite(s).all() and np.count_nonzero(s > s[i]) < 100
        ]
        if keep:
            values = encode(model, tokenizer, ["検索文書: " + q for i, q in keep])
            for (i, q), v in zip(keep, values, strict=True):
                accepted[urls[i]] = q
                vec = 0.55 * v + 0.45 * matrix[i]
                vectors[i] = vec / np.linalg.norm(vec)
    if not accepted or not np.isfinite(vectors).all():
        raise ValueError("Invalid index")
    previous = {u for u, (g, _) in facts.items() if g}
    print(len(proposals), len(accepted), len(accepted.keys() - previous), len(previous - accepted.keys()))
    np.savez(folder / "screened.npz", urls=urls, vectors=vectors)
    (root / "e5/screened.json").write_text(
        json.dumps({u: [accepted.get(u, ""), out] for u, (_, out) in facts.items()}, ensure_ascii=False)
    )


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
