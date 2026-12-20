"""Rerank small ambiguous groups using local multilingual query/passage pairs."""

import math
import os
import re
from functools import lru_cache
from pathlib import Path

from .japanese import PRODUCTS, profile
from .models import SearchResult


class PairModel:
    def __init__(self, directory: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        options = ort.SessionOptions()
        options.intra_op_num_threads = 3
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(
            str(directory / "model_qint8_arm64.onnx"), options, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_padding(pad_token="<pad>", pad_id=1)
        self.tokenizer.enable_truncation(max_length=48, strategy="longest_first")

    def predict(self, query: str, passages: list[str]) -> list[float]:
        import numpy as np

        batch = self.tokenizer.encode_batch([(query, p) for p in passages])
        inputs = {
            "input_ids": np.array([x.ids for x in batch], dtype=np.int64),
            "attention_mask": np.array([x.attention_mask for x in batch], dtype=np.int64),
        }
        scores = self.session.run(None, inputs)[0].reshape(-1)
        if len(scores) != len(passages) or not np.isfinite(scores).all():
            raise ValueError("Invalid cross-encoder output")
        return scores.tolist()


@lru_cache(maxsize=1)
def load(directory: Path) -> PairModel:
    return PairModel(directory)


def passage(h: SearchResult) -> str:
    title = h.title.split(" — ")[0].split(" | ")[0].split(" - The Rust")[0]
    body = h.snippet
    for marker in ("API documentation\n", "英語版\n", "Always switch to English", "Copy page Copy"):
        if marker in body:
            body = body.split(marker, 1)[1]
    body = re.sub(r"\{\{.*?\}\}|\]\([^)]*\)|[\s*#`]+", " ", body)
    return title + " " + body.strip().removeprefix(title)


def leaders(scoped: list[SearchResult]) -> list[SearchResult]:
    # Compare independent first choices. Section and sparse ranks can occur
    # below the initial shortlist, so collect candidates before truncating.
    votes = []
    seen: set[str] = set()
    for h in scoped:
        ranks = h.metadata.get("engine_ranks", {})
        first = {name for name in ("semantic", "rustxng", "sparse", "identifier", "cli") if ranks.get(name) == 1}
        if h.metadata.get("section_rank") == 1:
            first.add("section")
        votes.extend([h] * len(first - seen))
        seen.update(first)
    return votes


def rerank(query: str, hits: list[SearchResult], directory: Path) -> None:
    if not hits:
        return
    key, _, _ = profile(query)
    prefix = "https://" + PRODUCTS[key]
    scoped = [h for h in hits if h.url.startswith(prefix)]
    if not scoped:
        return
    gap = scoped[0].score - scoped[1].score if len(scoped) > 1 else 0
    # Without conflict the maximum correction is 1.25. A larger lead cannot be
    # overturned. A short candidate list with weak evidence is uncertain.
    low = gap < 1.25 if len(scoped) > 1 else scoped[0].score < 1.25
    # Only scoped candidates get a boost. If an outside result leads,
    # measure how far the best scoped contender must climb to win.
    margin = gap
    if hits[0] is not scoped[0]:
        margin = hits[0].score - scoped[0].score
        low = margin < 1.25
    votes = leaders(scoped)
    dissent = sum(h is not scoped[0] for h in votes)
    conflict = (
        len(votes) >= 2 and dissent >= 2 and dissent * 2 >= len(votes) and "operation_target" not in scoped[0].metadata
    )
    if os.getenv("KWR_CONSENSUS") == "0":
        conflict = False
    extended = conflict and margin < 3.5
    low = low or extended
    scoped[0].metadata.update(engine_votes=len(votes), engine_dissent=dissent)
    run = low or os.environ.get("KWR_CROSS_MODE") == "always"
    scoped[0].metadata.update(cross_decision="run" if run else "skip", score_gap=round(margin, 4))
    if not run:
        return
    subset = scoped[: (2 if gap >= 2 else 7 if gap < 0.75 else 4)]
    if extended:
        subset = scoped[:6]
        for contender in votes + scoped[6:10]:
            if len(subset) >= 10:
                break
            if contender not in subset:
                subset.append(contender)
    logits = load(directory).predict(query, [passage(h) for h in subset])
    # Bounded score adjustment. Do not suppress candidates outside the batch.
    high = max(logits)
    # A close race alone is insufficient evidence for a large change.
    # Use a small adjustment when every pair was judged weak.
    strength = 1.25 if high >= -2 else 0.5
    if extended:
        # A nearly flat distribution is weak evidence even when all
        # passages scored highly. Bound the effect of isolated CE errors.
        spread = high - min(logits)
        strength = (3.5 if high >= -2 else 1.0) * min(1.0, spread / 4)
    for hit, logit in zip(subset, logits, strict=True):
        hit.metadata["cross_batch"] = len(subset)
        hit.metadata["cross_logit"] = round(logit, 5)
        hit.score += strength * math.exp((logit - high) / 2.5)
    hits.sort(key=lambda h: -h.score)
    for i, h in enumerate(hits, 1):
        h.rank = i
