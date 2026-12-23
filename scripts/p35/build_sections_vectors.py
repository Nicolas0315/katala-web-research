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
            SELECT url,title,body FROM lesson UNION ALL
            SELECT url,title,body FROM reference UNION ALL
            SELECT url,title,body FROM library
        """).fetchall()
    vectors = Encoder(model).batches([f"{title} {body}" for _, title, body in rows])
    with output.open("xb") as f:
        np.savez(f, urls=[r[0] for r in rows], vectors=vectors)
    print(len(rows), vectors.shape)


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
