"""Build optional multilingual passage vectors offline using the intent encoder."""

import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import numpy as np
from encoding import Encoder


def build(index, model, output):
    with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""
            SELECT url,title,body,'lesson',rowid FROM lesson UNION ALL
            SELECT url,title,body,'reference',rowid FROM reference UNION ALL
            SELECT url,title,body,'library',rowid FROM library
        """).fetchall()
    vectors = Encoder(model).batches([f"{title} {body}" for _, title, body, _, _ in rows])
    with output.open("xb") as f:
        np.savez(
            f,
            passages=[f"{title} {body[:300]}" for _, title, body, _, _ in rows],
            urls=[r[0] for r in rows],
            vectors=vectors,
            families=[r[3] for r in rows],
            ids=[r[4] for r in rows],
        )
    print(len(rows), vectors.shape)


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
