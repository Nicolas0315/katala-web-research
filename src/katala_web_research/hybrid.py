"""Optional product-scoped multilingual retrieval + linear relevance ranking."""

import json
import math
import os
import re
import zipfile
from bisect import bisect_left
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

from . import adapter, purpose
from .archive import Archive
from .concepts import concepts
from .japanese import PRODUCTS, profile
from .models import SearchResult
from .prototypes import Prototypes
from .rank import _dedupe_key
from .sections import SectionIndex, SectionQuery


def compact(text: str) -> str:
    return re.sub("[^a-z0-9]", "", text.lower())


def features(
    query: str, hit: SearchResult, heading: float, peak: float, cosine: float, best: float, vrank: int
) -> list[float]:
    key, words, hints = profile(query)
    path = unquote(hit.url).lower().rstrip("/").removesuffix(".html")
    leaf = path.split("/")[-1].removeprefix("git-").removeprefix("numpy.")
    name = compact(leaf)
    title = hit.title.lower()
    body = hit.snippet.lower()
    official = hit.url.startswith("https://" + PRODUCTS[key])
    inputs = [compact(w) for w in words if w.lower() not in PRODUCTS]
    inferred = [compact(w) for w in hints]
    terms = [w for w in inputs + inferred if len(w) > 1]
    grams = {s[i : i + 2] for s in re.findall("[ァ-ヶ一-龥ー]{2,}", query) for i in range(len(s) - 1)}
    ranks = hit.metadata["engine_ranks"]
    return [
        float(official),
        min(heading / 45, 2),
        heading / max(peak, 1),
        1 / math.sqrt(vrank),
        max(-3, (cosine - best) * 20),
        float(vrank == 1),
        1 / ranks.get("rustxng", 100),
        hit.metadata["rrf_score"] * 15,
        float(name in inputs),
        float(name in inferred[:1]),
        float(name in inferred),
        float(any(t in name for t in terms)),
        float(any(t in compact(title) for t in terms)),
        sum(t in compact(body) for t in terms) / max(len(terms), 1),
        sum(g in title for g in grams) / max(len(grams), 1),
        sum(g in body for g in grams) / max(len(grams), 1),
        float("/ja/" in path),
        float("/book/ch" in path),
        float("/tutorial/" in path),
        float("/concepts/" in path),
        float("/reference/" in path),
        float("/library/" in path),
        float("/learn/" in path),
        float("/user/" in path),
        float("/http/" in path),
        float("/reference/cli/" in path),
        float("/manuals/" in path),
        float("/std/" in path),
        float("old link" in body),
        float("/blog/" in path),
        float("/compose/" in path and "compose" in query.lower()),
    ]


class Index:
    def __init__(self, directory: Path):
        import numpy as np

        from .dense import Encoder

        try:
            self.model = Encoder(directory)
        except Exception as exc:
            # Native runtime and tokenizer errors use backend-specific exceptions.
            raise ValueError("Cannot initialize encoder") from exc
        with np.load(directory / "index.npz", allow_pickle=False) as data:
            self.urls = data["urls"].tolist()
            self.matrix = data["vectors"]
        if self.matrix.shape != (len(self.urls), 384) or self.urls != sorted(self.urls):
            raise ValueError("Invalid vector index")
        self.adapter = None
        if (directory / "adapter.npy").is_file() and os.getenv("KWR_ADAPTER") != "0":
            self.adapter = adapter.load(directory)
        self.purpose = None
        if os.getenv("KWR_PURPOSE") != "0" and (directory / "purpose.json").is_file():
            self.purpose = purpose.Purpose(directory, self.urls)
        self.page_model = None
        if alternate := os.getenv("KWR_PAGE_MODEL_DIR"):
            page_dir = Path(alternate)
            with np.load(page_dir / "index.npz", allow_pickle=False) as index:
                matrix = index["vectors"]
                if index["urls"].tolist() != self.urls or matrix.shape != (len(self.urls), 768):
                    raise ValueError("Incompatible page vector index")
            try:
                self.page_model = Encoder(page_dir)
            except Exception as exc:
                raise ValueError("Cannot initialize page encoder") from exc
            self.matrix = matrix
        sections = directory / "sections.npz"
        self.sections = None
        self.section_warning = False
        if sections.is_file() and os.environ.get("KWR_SECTIONS", "1") != "0":
            try:
                self.sections = SectionIndex(sections, self.urls)
            except (ValueError, OSError, KeyError, IndexError, EOFError, zipfile.BadZipFile):
                self.section_warning = True
        prototypes = directory / "prototypes.npz"
        self.prototypes = None
        self.prototype_warning = False
        if prototypes.is_file() and os.getenv("KWR_PROTOTYPES") != "0":
            try:
                self.prototypes = Prototypes(prototypes)
            except (ValueError, OSError, KeyError, TypeError, EOFError, zipfile.BadZipFile):
                self.prototype_warning = True
        self.command_urls: list[str] = []
        self.command_matrix = None
        commands = directory / "commands.npz"
        if commands.is_file() and (directory / "commands.json").is_file():
            with np.load(commands, allow_pickle=False) as data:
                urls = data["urls"].tolist()
                matrix = data["vectors"]
            if matrix.shape != (len(urls), 384):
                raise ValueError("Invalid command vectors")
            self.command_urls = urls
            self.command_matrix = matrix
        weights = directory / "weights.json"
        if not weights.exists():
            weights = Path(__file__).parent / "data" / "e5_weights.json"
        self.weights = json.loads(weights.read_text(encoding="utf-8"))
        if (
            not isinstance(self.weights, list)
            or len(self.weights) != 31
            or not all(isinstance(w, (int, float)) and math.isfinite(w) for w in self.weights)
        ):
            raise ValueError("Invalid relevance weights")

    def candidates(
        self, db: Archive, query: str, context: SectionQuery | None = None
    ) -> tuple[list[SearchResult], dict[str, float]]:
        key, _, _ = profile(query)
        prefix = "https://" + PRODUCTS[key]
        start = bisect_left(self.urls, prefix)
        end = bisect_left(self.urls, prefix[:-1] + "0")
        if start == end:
            return [], {}
        vector = self.model.encode(["query: " + query])[0]
        page_vector = self.page_model.encode(["query: " + query])[0] if self.page_model else vector
        if self.page_model is None and self.adapter is not None:
            page_vector = adapter.adapt(vector, self.adapter)
        scores = self.matrix[start:end] @ page_vector
        similarities = {self.urls[start + i]: float(scores[i]) for i in scores.argsort()[::-1]}
        shortlist = list(similarities)[:36]
        if self.command_matrix is not None and key in {"docker", "git", "cargo"}:
            # Preserve the complete document shortlist. Score a second view only
            # for commands that exist in both indexes and in the current archive.
            extra = self.command_matrix @ vector
            count = 0
            for i in extra.argsort()[::-1]:
                cmd = self.command_urls[i]
                if cmd not in similarities:
                    continue
                if cmd not in shortlist:
                    shortlist.append(cmd)
                similarities[cmd] = max(similarities[cmd], float(extra[i]))
                count += 1
                if count >= 12:
                    break
            similarities = dict(sorted(similarities.items(), key=lambda pair: -pair[1]))
        if context is not None and self.sections is not None:
            context.index, context.vector = self.sections, vector
        passages = self.sections.best(vector, start, end) if self.sections is not None else {}
        learned = self.prototypes.best(vector, prefix) if self.prototypes is not None else {}
        intentions = self.purpose.search(query, vector, start, end) if self.purpose is not None else {}
        for url in intentions:
            if url not in shortlist:
                shortlist.append(url)
        for url in learned:
            if url in similarities and url not in shortlist:
                shortlist.append(url)
        for url in passages:
            if url not in shortlist:
                shortlist.append(url)
        hits: list[SearchResult] = []
        for url in shortlist:
            lo, hi, cosine = passages.get(url, (0, 480, 0.0))
            row = db.conn.execute(
                "SELECT title,substr(content,?,?) FROM pages WHERE url=?", (lo + 1, min(480, hi - lo), url)
            ).fetchone()
            if row:
                hit = SearchResult(title=row[0], url=url, snippet=row[1], source="semantic", rank=len(hits) + 1)
                if url in intentions:
                    hit.metadata["purpose_score"] = intentions[url]
                if url in learned:
                    hit.metadata["prototype_cosine"] = round(learned[url], 6)
                if url in passages:
                    hit.metadata.update(section_start=lo, section_end=hi, section_cosine=round(cosine, 6))
                hits.append(hit)
        return hits, similarities if hits else {}

    def rank(self, query: str, hits: list[SearchResult], matches: list[SearchResult], scores: dict[str, float]) -> None:
        hs = {_dedupe_key(h.url): h.metadata["heading_score"] for h in matches}
        peak = max(hs.values(), default=0.0)
        best = max(scores.values())
        order = {url: i for i, url in enumerate(scores, 1)}
        key, words, hints = profile(query)
        symbols = [w.lower() for w in words if w.lower() not in PRODUCTS]
        translated = concepts(key, query)
        term_peak = max((float(h.metadata.get("term_score", 0)) for h in hits), default=0.0)
        section_scores = sorted(
            (float(h.metadata["section_cosine"]) for h in hits if "section_cosine" in h.metadata), reverse=True
        )
        for hit in hits:
            x = features(
                query,
                hit,
                hs.get(_dedupe_key(hit.url), 0),
                peak,
                scores.get(hit.url, 0),
                best,
                order.get(hit.url, 9999),
            )
            hit.score = sum(a * b for a, b in zip(x, self.weights, strict=True))
            if "prototype_cosine" in hit.metadata:
                hit.score += min(6.0, max(0.0, float(hit.metadata["prototype_cosine"]) - 0.22) * 16)
            if os.getenv("KWR_TERM_BOOST") != "0" and term_peak and "term_score" in hit.metadata:
                term = float(hit.metadata["term_score"])
                rank = hit.metadata["engine_ranks"].get("sparse", 16)
                hit.score += min(4.0, term_peak / 9) * (term / term_peak) ** 2 / rank**0.3
            if "section_cosine" in hit.metadata:
                cosine = float(hit.metadata["section_cosine"])
                r = section_scores.index(cosine) + 1
                hit.metadata["section_rank"] = r
                # A clear semantic lead matters more than tied boilerplate.
                margin = max(0, cosine - section_scores[min(4, len(section_scores) - 1)])
                hit.score += (0.85 + min(2.8, 65 * margin)) / math.sqrt(r)
            # Prefer exact identifiers and canonical guides over obsolete aliases.
            path = unquote(hit.url).lower().rstrip("/").removesuffix(".html")
            leaf = path.split("/")[-1].removeprefix("git-").removeprefix("numpy.")
            if hit.url.startswith("https://" + PRODUCTS[key]):
                if key in ("mdn", "javascript", "ブラウザ"):
                    # A method with the right name on a different receiver is not an exact match.
                    if "/global_objects/" in path:
                        if "文字列" in query and "配列" not in query and "/string/" in path:
                            hit.score += 1.8
                        if "配列" in query and "文字列" not in query and "/string/" in path:
                            hit.score -= 2
                        if "/typedarray/" in path and "型付き" not in query:
                            hit.score -= 1.5
                    if "/web/api/" in path and re.search("要素|ノード|ブラウザ|画面|ウィンドウ|イベント", query):
                        hit.score += 1.4
                if key == "rust" and "/std/" in path and not any(t in query for t in ("::", "標準ライブラリ")):
                    hit.score -= 1.0
                if key in ("kubernetes", "k8s") and "/concepts/" in path and path.count("/") <= 6:
                    hit.score -= 1.1
                if "identifier" in hit.metadata["engine_ranks"]:
                    hit.score += 1.8 / math.sqrt(hit.metadata["engine_ranks"]["identifier"])
                if key == "docker" and "/reference/cli/docker/" in path:
                    if any(
                        "/" + t + "/" in path for t in ("container", "image", "network", "volume", "compose", "system")
                    ):
                        hit.score += 1.6
                    if "compose" in symbols and "/compose/" in path:
                        hit.score += 1
                if key == "rust" and "/book/ch" in path and hints:
                    chapter = re.sub(r"^ch[0-9]+-[0-9]+-", "", leaf)
                    if chapter == hints[0].replace(" ", "-"):
                        hit.score += 3.8
                    if "-00-" in leaf:
                        hit.score -= 1
                    if "redirect" in hit.snippet.lower()[:120]:
                        hit.score -= 3
                if key == "javascript" and "/array/" in path and "配列" in query and "型付き" not in query:
                    hit.score += 1.6
                if key == "docker" and "/build/" in path and "/ci/" in path and "ci" not in symbols:
                    hit.score -= 2
                if key == "linux" and "/admin-guide/" in path:
                    hit.score += 1
                if key == "rust" and "/book/ch" in path and hints and hints[0].replace(" ", "-") in leaf:
                    hit.score += 1.8
                if key == "react" and leaf in symbols:
                    hit.score += 3
                if key == "python" and "/ja/" in path:
                    hit.score += 0.8
                if leaf in symbols or any(path.endswith("/" + w.replace(".", "/")) for w in symbols if "." in w):
                    hit.score += 1.4
                if hints and (translated or key in {"git", "cargo", "react", "docker", "tokio"}):
                    target = hints[0].lower()
                    if (
                        leaf == target
                        or leaf == "cargo-" + target
                        or compact(leaf) == compact(target)
                        or path.endswith("/" + target.replace(" ", "/"))
                    ):
                        hit.score += 3
                    elif target in leaf and len(target) > 3:
                        hit.score += 1.2
                if key == "rust" and "/book/ch" in path and any(leaf.endswith("-" + w) for w in symbols):
                    hit.score += 2
                if key == "nginx" and any(("_" + w + "_") in leaf for w in symbols + hints[:1]):
                    hit.score += 2
                if key == "tokio" and "tcp" in query.lower() and leaf == "io":
                    hit.score += 3
                if key == "rust" and "/book/" in path and "/book/ch" not in path and "/book/appendix" not in path:
                    hit.score -= 3
                if key == "nginx" and "/http/" in path and not {"mail", "stream"}.intersection(symbols):
                    hit.score += 1.3
                if (
                    key == "numpy"
                    and "/reference/generated/" in path
                    and any(leaf.endswith("." + w) or leaf == w for w in hints[:2])
                ):
                    hit.score += 2
                if key in ("kubernetes", "k8s") and any(
                    len(w) > 4 and compact(leaf).rstrip("s") == compact(w).rstrip("s") for w in symbols
                ):
                    hit.score += 2
                if key == "mdn" or "mozilla.org/" in path:
                    if path.split("/")[-2] == leaf and "コンストラク" not in query and "new" not in symbols:
                        hit.score -= 2
        hits.sort(key=lambda h: -h.score)
        # Same Python library document can be stored in two locales.
        if key == "python":
            seen = set()
            distinct = []
            for hit in hits:
                canonical = hit.url.replace("docs.python.org/ja/", "docs.python.org/")
                if canonical not in seen:
                    distinct.append(hit)
                    seen.add(canonical)
            hits[:] = distinct
        for i, hit in enumerate(hits, 1):
            hit.rank = i


@lru_cache(maxsize=1)
def load(directory: Path) -> Index:
    return Index(directory)
