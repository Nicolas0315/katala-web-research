"""Opt-in local multilingual E5 encoder and document index builder."""

import re
import sqlite3
from pathlib import Path
from urllib.parse import unquote

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer


class Encoder:
    def __init__(self, directory: Path, threads: int = 2):
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.model = ort.InferenceSession(
            str(directory / "model_qint8_avx512_vnni.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=72)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")

    def encode(self, texts: list[str]) -> np.ndarray:
        batch = self.tokenizer.encode_batch(texts)
        ids = np.array([t.ids for t in batch], dtype=np.int64)
        mask = np.array([t.attention_mask for t in batch], dtype=np.int64)
        data = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        hidden = self.model.run(None, {i.name: data[i.name] for i in self.model.get_inputs()})[0]
        pooled = (hidden * mask[:, :, None].astype(np.float32)).sum(axis=1)
        return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)


def passage(url: str, title: str, content: str) -> str:
    for marker in ("\nNAME\n", "\nAPI documentation\n", "\n英語版\n", "Always switch to English"):
        if marker in content[:8000]:
            content = content.split(marker, 1)[1]
    content = re.sub(r"\{\{.*?\}\}|\]\([^)]*\)|[\s*#`]+", " ", content[:800])
    slug = unquote(url.rstrip("/").split("/")[-1]).removesuffix(".html")
    return f"passage: {title} {slug} {content}"


def build(db: Path, directory: Path):
    from contextlib import closing

    model = Encoder(directory, 8)
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        rows = conn.execute("SELECT url,title,substr(content,1,8500) FROM pages ORDER BY url")
        urls: list[str] = []
        vectors = []
        while batch := rows.fetchmany(32):
            urls.extend(row[0] for row in batch)
            vectors.append(model.encode([passage(*row) for row in batch]))
            if len(urls) % 1024 == 0:
                print(len(urls), flush=True)
    np.savez(directory / "index.npz", urls=np.array(urls), vectors=np.vstack(vectors))


if __name__ == "__main__":
    import sys

    build(Path(sys.argv[1]), Path(sys.argv[2]))
