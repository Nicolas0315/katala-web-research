"""Build a multilingual vector index with excerpts from official pages."""

import json
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

HEADER = re.compile(
    r"(?im)^[#* \t]*(例|使用例|実行例|構文|引数|戻り値|返値|返り値|入力|出力|パラメーター?|examples?|syntax|parameters?|arguments?|returns?|inputs?|outputs?|options|usage)[:：* \t]*$"
)


def excerpts(body: str) -> dict[str, str]:
    # Rustdoc and Sphinx exports can lose line breaks between heading and content.
    body = re.sub(
        r"§(Examples?|Parameters|Returns)\s+|\b(Parameters|Returns|Examples):\s+|\b(Examples)\s+(?=>>>)",
        r"\n\1\2\3\n",
        body,
    )
    result = {}
    spans = list(HEADER.finditer(body))
    for i, m in enumerate(spans):
        label = m[1].lower()
        kind = (
            "example"
            if label.endswith("例") or label.startswith("example")
            else "output"
            if label.startswith(("返", "戻", "出", "return", "output"))
            else "input"
        )
        end = spans[i + 1].start() if i + 1 < len(spans) else len(body)
        value = " ".join(body[m.end() : min(end, m.end() + 640)].split())
        if value:
            result.setdefault(kind, value[:240])
    signature = re.search(
        r"\bpub (?:unsafe )?fn [^(]{1,120}\(([^)]{0,180})\)\s*->\s*(.{1,160}?)(?=Expand description|§|\n)", body
    )
    if signature:
        if signature[1].strip():
            result.setdefault("input", signature[1].strip())
        result.setdefault("output", signature[2].strip())
    code = re.search(r"(?m)^\x60{3}[^\n]*\n(.{1,640}?)\n\x60{3}|(>>> [^\n]{1,240})", body, re.S)
    if code:
        value = " ".join((code[1] or code[2]).split())
        if value:
            result.setdefault("example", value[:240])
    return result


def build(root: Path, directory: Path):
    import numpy as np
    from embed import encode
    from transformers import AutoModel, AutoTokenizer

    docs = {u: d for u, d, *_ in json.loads((root / "e5/purpose.json").read_text())}
    texts = []
    with (
        closing(sqlite3.connect((root / "katala.db").resolve().as_uri() + "?mode=ro", uri=True)) as db,
        (root / "neural/specs.jsonl").open("w") as out,
    ):
        for u in sorted(docs):
            row = db.execute("select content from pages where url=?", (u,)).fetchone()
            parts = excerpts(row[0]) if row else {}
            print(json.dumps([u, parts], ensure_ascii=False), file=out)
            info = " ".join(k + " " + parts[k][:45] for k in ("input", "output", "example") if k in parts)
            texts.append("passage: " + docs[u][:105] + " " + info)
    t = AutoTokenizer.from_pretrained(directory, local_files_only=True)
    m = AutoModel.from_pretrained(directory, local_files_only=True, attn_implementation="eager").eval().half().to("mps")
    vectors = []
    for i in range(0, len(texts), 64):
        vectors.append(encode(m, t, texts[i : i + 64]))
        if i % 1024 == 0:
            print(i, flush=True)
    matrix = np.vstack(vectors)
    if not np.isfinite(matrix).all():
        raise ValueError("Invalid vectors")
    np.savez(root / "neural/specs.npz", urls=sorted(docs), vectors=matrix)


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
