"""Compare the five searchable families to a separate class for other archived domains."""

import json
import sqlite3
from contextlib import closing
from urllib.parse import urlsplit

import numpy as np
from indexing import HOSTS, checksum, lines
from other_scope import outside
from routing import PREFIX, fit_words, supported, tokens


def get_topics(urls, rows):
    """One classified page per outside URL. A failed translation can have an empty list."""
    if (
        not urls
        or len({r["stamp"] for r in rows}) != 1
        or len(rows) != len(urls)
        or {r["url"] for r in rows} != set(urls)
    ):
        raise ValueError("Inconsistent background archive")
    topics = []
    for row in rows:
        notes = row["intents"]
        if (
            not isinstance(notes, list)
            or len(notes) > 2
            or any(not isinstance(q, str) or not 8 <= len(q) <= 90 for q in notes)
        ):
            raise ValueError("Invalid background descriptions")
        topics.extend(notes)
    if not topics:
        raise ValueError("Missing background descriptions")
    return topics


def fit(root, rows, notes, outside_pages, background, history, additional):
    """Keep the old five-way model unchanged. The sixth class can veto a weak implicit route."""
    with closing(sqlite3.connect((root.parent / "katala.db").resolve().as_uri() + "?mode=ro", uri=True)) as db:
        urls = [u for (u,) in db.execute("SELECT url FROM pages ORDER BY url") if urlsplit(u).hostname not in HOSTS]
    generated = [(q, "other") for q in get_topics(urls, lines(outside_pages))]
    for row, text in zip(rows, notes, strict=True):
        generated.extend((q, urlsplit(row["url"]).hostname) for q in dict.fromkeys(row["intents"] + text))
    spec = json.loads((root / "routing.json").read_text())
    trained = json.loads((root / "japanese/model.json").read_text())
    if (
        checksum(history) != spec["training"]
        or checksum(additional) != trained["additional"]
        or checksum(background) != spec["background"]
    ):
        raise ValueError("Scope training mismatch")
    examples = [
        (PREFIX.sub("", r["query"]), urlsplit(r["gold"][0]).hostname)
        for p in (history, additional)
        for r in json.loads(p.read_text())
    ]
    examples.extend((q, "other") for group in json.loads(background.read_text()).values() for q in group)
    return fit_words(generated, examples, classes=(*HOSTS, "other"))


def supported_implicit(query, domain, specialist, peak, purpose, competitor, margin, *, consistent=False):
    """Require semantic support even for a large lexical margin. Preserve explicit vetoes."""
    if not np.isfinite([domain, specialist, peak, purpose, competitor, margin]).all():
        raise ValueError("Non-finite domain evidence")
    # The purpose descriptions translate technical manuals into the language of the
    # request. Only rely on a strong passage when the independent word model agrees.
    if (
        consistent
        and len(query.strip()) >= 20
        and domain >= -0.2
        and peak >= 0.52
        and purpose >= 0.58
        and purpose > competitor + 0.05
        and (margin >= 1.5 or (margin >= 0.5 and purpose > competitor + 0.08))
    ):
        return not outside(query, max(peak, purpose), competitor, specialist)
    if outside(query, peak, competitor, specialist):
        return False
    if margin < 0 and not consistent:
        return False
    if margin < -1.5 or (margin < 1.0 and purpose < competitor + 0.10):
        return False
    if supported(query, domain, specialist, peak):
        return purpose >= 0.58 or peak >= 0.58 or margin >= 4
    return (
        len(query.strip()) >= 20 and peak >= 0.52 and purpose >= 0.62 and purpose > competitor + 0.05 and margin >= 3.5
    )


class Scopes:
    def __init__(self, words, idf, coef):
        self.words = {k: i for i, k in enumerate(words.tolist())}
        n = len(self.words)
        if (
            not n
            or n != len(words)
            or idf.shape != (n,)
            or coef.shape != (n, len(HOSTS) + 1)
            or not np.isfinite(idf).all()
            or not np.isfinite(coef).all()
            or (idf <= 0).any()
        ):
            raise ValueError("Invalid alternate scope model")
        self.idf = idf
        self.coef = coef

    def logits(self, query):
        ids = [self.words[t] for t in tokens(query) if t in self.words]
        weights = self.idf[ids]
        return weights @ self.coef[ids] / np.sqrt(weights @ weights + 1e-6)

    def choose(self, router, query, embedding, peaks, bonus, scores):
        from ranking import best

        logits = self.logits(query)
        if not logits.any():
            return []
        foreground = logits[:-1]
        margin = foreground.max() - logits[-1]
        purpose = np.array([0.5 * (s.max() + np.partition(s, -5)[-5:].mean()) for s in scores])
        if not bonus.any():
            domain, specialist = embedding @ router.scope
            other = (router.competitors @ embedding).max()
            if not supported_implicit(
                query,
                domain,
                specialist,
                peaks.mean(1).max(),
                purpose.max(),
                other,
                margin,
                consistent=np.argmax(foreground) == np.argmax(purpose),
            ):
                return []
        dense = (embedding - router.mean) @ router.dense
        base = foreground + 5 * dense + peaks @ np.array([20.0, 40.0, 20.0]) + bonus
        value = 0.70 * base + 40.0 * purpose
        if not np.isfinite(value).all():
            raise ValueError("Non-finite route scores")
        i, j = best(value, 2)
        diff = float(value[i] - value[j])
        return [(HOSTS[i], 0.0)] + ([(HOSTS[j], diff)] if diff < 5 else [])
