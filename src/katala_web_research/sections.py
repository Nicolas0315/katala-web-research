"""Build a passage index from official archive text with stable character offsets."""

import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HEADING = re.compile(r"(?m)^(?:#{1,6} +[^\n]+|[^\n]{1,180}¶[ \t]*|[A-Z][A-Z /-]{2,45}|[^\n]{2,100}\n[=-]{4,})$")
PLAIN = re.compile(r"(?m)^(?=[A-Zァ-ヶ一-龥ぁ-ん])[^\n。;{}<>.]{3,58}$")
NOISE = re.compile(r"\{\{[^{}]{1,200}\}\}|\]\([^)]{1,400}\)|[\s*#`]+")


def split(body: str, limit: int = 8) -> list[tuple[int, int]]:
    if limit < 2:
        raise ValueError("Need at least two sample slots")
    start = 0
    for marker in ("\nNAME\n", "\nAPI documentation\n", "\n英語版\n", "Always switch to English"):
        i = body.find(marker, 0, 8000)
        if i >= 0:
            start = i + len(marker)
    if not body[start:].strip():
        start = 0
    offsets = [start]
    for m in HEADING.finditer(body, start):
        if m.start() - offsets[-1] >= 80:
            offsets.append(m.start())
    if len(offsets) == 1 and len(body) - start > 450:
        for m in PLAIN.finditer(body, start):
            if m.start() - offsets[-1] >= 300:
                offsets.append(m.start())
    ranges: list[tuple[int, int]] = []
    for lo, hi in zip(offsets, offsets[1:] + [len(body)]):
        if hi - lo < 35 and ranges:
            ranges[-1] = (ranges[-1][0], hi)
        elif body[lo:hi].strip():
            ranges.append((lo, hi))
    if len(ranges) == 1:
        lo, hi = ranges[0]
        # Flat text exports have no reliable heading markup.
        for i in range(lo + 1100, hi - 150, 1100):
            pos = re.search(r"[。\n]|\. ", body[i : i + 220])
            mid = i + pos.end() if pos else i
            if mid >= hi:
                break
            ranges[-1] = (lo, mid)
            ranges.append((mid, hi))
            lo = mid
    if len(ranges) > limit:
        return [ranges[round(i * (len(ranges) - 1) / (limit - 1))] for i in range(limit)]
    return ranges


def build(db: Path, directory: Path) -> None:
    import numpy as np

    from .dense import Encoder

    model = Encoder(directory, 10)
    model.tokenizer.enable_truncation(max_length=56)
    batch: list[str] = []
    vecs = []
    ids = []
    starts = []
    ends = []
    with np.load(directory / "index.npz", allow_pickle=False) as data:
        urls = data["urls"].tolist()
    n = -1
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        for n, (url, title, body) in enumerate(conn.execute("SELECT url,title,content FROM pages ORDER BY url")):
            if n >= len(urls) or urls[n] != url:
                raise ValueError("Rebuild E5 document index first")
            label = re.split(r" [|—–] | - The Rust", title)[0][:75]
            for lo, hi in split(body):
                text = NOISE.sub(" ", body[lo : min(hi, lo + 600)]).strip()
                batch.append(f"passage: {label} {text.removeprefix(label)}")
                ids.append(n)
                starts.append(lo)
                ends.append(hi)
                if len(batch) == 48:
                    vecs.append(model.encode(batch))
                    batch.clear()
            if n % 1000 == 0:
                print(n, len(ids), flush=True)
    if batch:
        vecs.append(model.encode(batch))
    if not vecs or len(urls) != n + 1:
        raise ValueError("Document count mismatch")
    temp = directory / "sections.tmp.npz"
    np.savez(
        temp,
        ids=np.array(ids, dtype=np.int32),
        starts=np.array(starts, dtype=np.int32),
        ends=np.array(ends, dtype=np.int32),
        vectors=np.vstack(vecs),
        urls=np.array(urls),
    )
    temp.replace(directory / "sections.npz")
    print(len(urls), len(ids), len(set(ids)), flush=True)


if __name__ == "__main__":
    import sys

    build(Path(sys.argv[1]), Path(sys.argv[2]))


class SectionIndex:
    """One best passage per page so long pages cannot fill the result list."""

    def __init__(self, path: Path, urls: list[str]):
        import numpy as np

        with np.load(path, allow_pickle=False) as data:
            self.ids = data["ids"]
            self.starts = data["starts"]
            self.ends = data["ends"]
            self.matrix = data["vectors"]
            if data["urls"].tolist() != urls:
                raise ValueError("Section URL list differs from archive index")
        n = len(self.ids)
        if (
            not n
            or self.matrix.shape != (n, 384)
            or self.ids.shape != (n,)
            or self.starts.shape != (n,)
            or self.ends.shape != (n,)
            or self.ids[0] < 0
            or self.ids[-1] >= len(urls)
            or (np.diff(self.ids) < 0).any()
            or (self.starts < 0).any()
            or (self.ends <= self.starts).any()
        ):
            raise ValueError("Invalid section index")
        self.urls = urls
        self.by_url = {url: i for i, url in enumerate(urls)}

    def locate(self, url: str, vector) -> tuple[int, int] | None:
        page = self.by_url.get(url)
        if page is None:
            return None
        lo, hi = self.ids.searchsorted([page, page + 1])
        if lo == hi:
            return None
        pos = lo + (self.matrix[lo:hi] @ vector).argmax()
        return int(self.starts[pos]), int(self.ends[pos])

    def best(self, vector, start: int, end: int) -> dict[str, tuple[int, int, float]]:
        lo, hi = self.ids.searchsorted([start, end])
        scores = self.matrix[lo:hi] @ vector
        output: dict[str, tuple[int, int, float]] = {}
        for pos in scores.argsort(kind="stable")[::-1]:
            i = lo + pos
            url = self.urls[self.ids[i]]
            if url not in output:
                output[url] = (int(self.starts[i]), int(self.ends[i]), float(scores[pos]))
                if len(output) >= 16:
                    break
        return output


@dataclass
class SectionQuery:
    """One request's embedding, kept out of the shared index and response."""

    index: SectionIndex | None = None
    vector: Any = None

    def locate(self, url: str) -> tuple[int, int] | None:
        return self.index.locate(url, self.vector) if self.index is not None else None
