"""Use the rest of the local archive as counterevidence for implicit domain selection."""

import argparse
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from encoding import Encoder
from evidence import clean, compact
from indexing import HOSTS, checksum

OTHER = re.compile(
    "ブランチ|作業ツリー|追跡ファイル|ステージング領域|コミット(?!済みのメモリ)|変更履歴.*(?:探索|差分)|"
    "ポッド|レプリカセット|デプロイメント|開発用依存|依存(?:パッケージ|クレート|ライブラリ)|パッケージの依存|"
    "仮想環境|内包表記|関数コンポーネント|[親子]コンポーネント|依存性注入|パスパラメータ|"
    "仮想ホスト|リバースプロキシ|主キー|外部キー|結合クエリ|データベース.*(?:テーブル|クエリ|行|列)|マイグレーション"
)


def outside(query, peak, competitor, specialist):
    """Only reached for unnamed requests without explicit in-scope cues."""
    if not np.isfinite([peak, competitor, specialist]).all():
        raise ValueError("Non-finite domain evidence")
    if OTHER.search(query) and not re.search("イベント|ビルド用|コンテナ|イメージ|オブジェクトストア", query):
        return True
    return peak - competitor + 0.04 * specialist < -0.04


def build(root, encoder):
    archive = root.parent / "katala.db"
    directory = root / "japanese"
    if not directory.is_dir() or (directory / "other.json").exists():
        raise ValueError("Expected a new Japanese ranker directory")
    index = json.loads((root / "index.json").read_text())
    if index["encoder"] != encoder.name:
        raise ValueError("Mismatched embedding model")
    with closing(sqlite3.connect(archive.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        texts = [
            compact(title + " " + clean(body)[:750])
            for url, title, body in db.execute("SELECT url,title,content FROM pages ORDER BY url")
            if urlsplit(url).hostname not in HOSTS
        ]
    if not texts:
        raise ValueError("Expected archive pages outside the five specialist families")
    matrix = Encoder(encoder).batches(texts, 138, 32)
    vectors = directory / "other.npy"
    np.save(vectors, matrix, allow_pickle=False)
    meta = dict(
        version=1,
        index=checksum(root / "index.json"),
        archive=checksum(archive),
        vectors=checksum(vectors),
        pages=len(matrix),
    )
    (directory / "other.json").write_text(json.dumps(meta, indent=2) + "\n")


def load(root, width):
    directory = root / "japanese"
    meta = json.loads((directory / "other.json").read_text())
    vectors = directory / "other.npy"
    if (
        meta.get("version") != 1
        or meta["index"] != checksum(root / "index.json")
        or meta["archive"] != checksum(root.parent / "katala.db")
        or meta["vectors"] != checksum(vectors)
    ):
        raise ValueError("Mismatched archive evidence")
    m = np.load(vectors, allow_pickle=False)
    if (
        m.dtype != np.float32
        or not len(m)
        or m.shape != (meta["pages"], width)
        or not np.isfinite(m).all()
        or not np.allclose(np.linalg.norm(m, axis=1), 1, atol=1e-3)
    ):
        raise ValueError("Invalid archive matrix")
    return m


if __name__ == "__main__":
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("encoder", type=Path)
    args = parser.parse_args()
    build(args.root, args.encoder)
