"""Use two document views and two independent scorers for ambiguous requests."""

import numpy as np
from evidence import clean, compact
from indexing import context, web_description


def description(row, extra):
    """Put both localized and original goals before boilerplate and long summaries."""
    title = row["title"].split(" — ")[0].split(" | MDN")[0]
    ja = row["intents"]
    pairs = extra[:1] + ja[:1] + extra[1:] + ja[1:]
    goals = "。".join(dict.fromkeys(pairs))
    caption = web_description(clean(row["summary"]))
    return compact(" ".join([context(row), goals, title, caption[:220]]))


def combine(groups, hints, preliminary, multi, native, *, weights=(0.5, 0.4)):
    """Agreement is about each model's best candidate with the same retrieval prior."""
    if (
        multi.ndim != 2
        or multi.shape != native.shape
        or multi.shape != hints.shape
        or len(groups) != len(multi)
        or multi.shape[1] < 3
        or not np.isfinite(multi).all()
        or not np.isfinite(native).all()
        or not np.isfinite(hints).all()
    ):
        raise ValueError("Inconsistent paired scores")
    a, b = weights[1] * multi, weights[0] * native
    width = multi.shape[1]
    agreements = []
    for i, g in enumerate(groups):
        prior = g.x[:width, -5] + hints[i]
        if preliminary is not None:
            prior += [preliminary[i].get(j, 0.0) for j in g.ids[:width]]
        agreements.append(bool(np.argmax(prior + a[i]) == np.argmax(prior + b[i])))
    return a + b, agreements


def comparisons(scores, agree, *, expanded=False):
    """Compare near ties, including a near third. Disagreement widens the window."""
    if len(scores) != 3 or not np.isfinite(scores).all():
        raise ValueError("Need three finite scores")
    a, b, c = scores
    if not a >= b >= c:
        raise ValueError("Unsorted paired scores")
    threshold = 0.4 if agree else 0.8
    if a - b >= (threshold * 0.5 if expanded else threshold):
        return 0
    return 3 if b - c <= 1.35 else 2


def finalize(prior, logits, offsets):
    """Break close ties without counting the operation preferences twice."""
    if not (prior.shape == logits.shape == offsets.shape and prior.ndim == 1 and len(prior) in (0, 2, 3)):
        raise ValueError("Misaligned final comparison")
    scores = prior + 0.1 * logits + 0.1 * offsets
    if not np.isfinite(scores).all():
        raise ValueError("Invalid final comparison")
    return scores


def confident(group, first, hints, evidence, width):
    """Skip native inference only for a stable leader and a wide adjusted gap."""
    if group.ids[0] != first or width < 2:
        return False
    base = group.x[:width, -5]
    adjusted = base + hints[:width] + [evidence.get(j, 0.0) for j in group.ids[:width]]
    return bool(base[0] > max(base[1:]) and adjusted[0] - max(adjusted[1:]) >= 6.0)
