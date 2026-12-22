"""Encode official descriptions or generated Japanese questions on Apple Silicon."""

import json
import sys
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer


def encode_tensor(model, tokenizer, texts):
    data = tokenizer(texts, padding=True, truncation=True, max_length=72, return_tensors="pt").to(model.device)
    mask = data.attention_mask.unsqueeze(-1)
    with torch.inference_mode():
        hidden = model(**data).last_hidden_state
        return torch.nn.functional.normalize((hidden.float() * mask).sum(1) / mask.sum(1))


def encode(model, tokenizer, texts):
    return encode_tensor(model, tokenizer, texts).cpu().numpy()


if __name__ == "__main__":
    directory, root = map(Path, sys.argv[1:3])
    t = AutoTokenizer.from_pretrained(directory, local_files_only=True)
    m = (
        AutoModel.from_pretrained(directory, local_files_only=True, attn_implementation="eager")
        .eval()
        .to("mps", dtype=torch.float16)
    )
    rows = json.loads((root / "e5/purpose.json").read_text())
    examples = len(sys.argv) > 3
    if examples:
        qa = dict(json.loads(line) for line in (root / "neural/examples.jsonl").read_text().splitlines())
        rows = [(u, qa[u]) for u, *_ in rows if u in qa]
    texts = ["検索文書: " + r[1] for r in rows]
    vectors = []
    for i in range(0, len(rows), 64):
        vectors.append(encode(m, t, texts[i : i + 64]))
        if i % 1024 == 0:
            print(i, flush=True)
    matrix = np.vstack(vectors)
    assert np.isfinite(matrix).all()
    np.savez(root / "neural" / ("examples.npz" if examples else "docs.npz"), urls=[r[0] for r in rows], vectors=matrix)
