"""Optional per-page prototypes from labelled development questions, never the evaluation split."""

import json
from collections import defaultdict
from pathlib import Path


def prepare(labels: Path, directory: Path) -> int:
    import tempfile

    import numpy as np

    from .dense import Encoder

    with np.load(directory / "index.npz", allow_pickle=False) as index:
        canonical = {url.rstrip("/"): url for url in index["urls"].tolist()}
    rows = json.loads(labels.read_text(encoding="utf-8"))
    pages: dict[str, list[int]] = defaultdict(list)
    texts: list[str] = []
    for row in rows:
        q = row["query"].strip()
        if not q or len(q) > 500:
            continue
        urls = {canonical[key] for url in row["gold"] if (key := url.split("#")[0].rstrip("/")) in canonical}
        if urls:
            for url in urls:
                pages[url].append(len(texts))
            texts.append("query: " + q)
    if not texts:
        raise ValueError("No labels match the page index")
    model = Encoder(directory, 6)
    vectors = np.vstack([model.encode(texts[i : i + 32]) for i in range(0, len(texts), 32)])
    urls_sorted = sorted(pages)
    centers = np.stack([vectors[pages[u]].mean(axis=0) for u in urls_sorted])
    # Each URL may cover several intents. Preserve their separate directions
    # alongside the centroid, without serializing raw questions.
    offsets = np.cumsum([0] + [len(pages[u]) for u in urls_sorted])
    examples = vectors[[i for u in urls_sorted for i in pages[u]]]
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        path = Path(tmp) / "prototypes.npz"
        np.savez(path, urls=np.array(urls_sorted), centers=centers, offsets=offsets, examples=examples)
        path.replace(directory / path.name)
    return len(urls_sorted)


class Prototypes:
    def __init__(self, path: Path):
        import numpy as np

        with np.load(path, allow_pickle=False) as data:
            self.urls = data["urls"].tolist()
            self.centers = data["centers"]
            self.offsets = data.get("offsets")
            self.examples = data.get("examples")
        if self.examples is not None and (
            self.offsets is None
            or self.offsets.shape != (len(self.urls) + 1,)
            or self.offsets.dtype.kind != "i"
            or self.offsets[0] != 0
            or (np.diff(self.offsets) <= 0).any()
            or self.examples.shape != (self.offsets[-1], 384)
            or not np.isfinite(self.examples).all()
        ):
            raise ValueError("Invalid prototype offsets")
        if (
            not self.urls
            or self.urls != sorted(self.urls)
            or self.centers.shape != (len(self.urls), 384)
            or not np.isfinite(self.centers).all()
        ):
            raise ValueError("Invalid page prototypes")

    def best(self, vector, prefix: str) -> dict[str, float]:
        from bisect import bisect_left

        import numpy as np

        start, end = bisect_left(self.urls, prefix), bisect_left(self.urls, prefix[:-1] + "0")
        if end - start < 3:
            return {}
        rows = self.centers[start:end]
        mean = rows.mean(axis=0)
        x = rows - mean
        q = vector - mean
        denom = np.maximum(1e-8, np.linalg.norm(x, axis=1) * np.linalg.norm(q))
        scores = (x @ q) / denom
        if self.examples is not None:
            offsets = self.offsets[start : end + 1]
            rows = self.examples[offsets[0] : offsets[-1]] - mean
            distances = (rows @ q) / np.maximum(1e-8, np.linalg.norm(rows, axis=1) * np.linalg.norm(q))
            nearest = np.maximum.reduceat(distances, offsets[:-1] - offsets[0])
            scores = 0.45 * scores + 0.55 * nearest
        return {self.urls[start + i]: float(scores[i]) for i in scores.argsort()[::-1][:10] if scores[i] > 0.18}


if __name__ == "__main__":
    import sys

    print(prepare(Path(sys.argv[1]), Path(sys.argv[2])))
