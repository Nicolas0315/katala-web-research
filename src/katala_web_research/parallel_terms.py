"""Align local Rust By Example paragraphs using structural and code anchors."""

import json
import re
from collections import Counter
from html import unescape
from pathlib import Path


def blocks(html):
    main = re.search(r"<main\b[^>]*>(.*?)</main>", html, re.S)
    if not main:
        return []
    text = re.sub(r"<pre\b[^>]*>.*?</pre>", "", main[1], flags=re.S)
    out = []
    for tag, body in re.findall(r"<(h[1-6]|p)\b[^>]*>(.*?)</\1>", text, re.S):
        anchors = tuple(sorted(re.findall(r"<code>([a-zA-Z_][a-zA-Z_0-9]*)</code>", body)))
        plain = unescape(re.sub("<[^>]+>", " ", body))
        out.append((tag, anchors, " ".join(plain.split())))
    return out


def align(en, ja):
    a, b = blocks(en), blocks(ja)
    if [x[0] for x in a] != [x[0] for x in b]:
        return
    for (tag, keys, left), (_, other, right) in zip(a, b, strict=True):
        if keys == other and re.search("[一-龥ァ-ヶ]", right):
            yield tag, left, right


def lexicon(pairs):
    en, ja, joint = Counter(), Counter(), Counter()
    for _, left, right in pairs:
        english = set(re.findall(r"[a-z]{4,}", left.lower()))
        japanese = set(re.findall("[一-龥々ァ-ヶー]{2,14}", right))
        en.update(english)
        ja.update(japanese)
        joint.update((e, j) for e in english for j in japanese)
    result = {}
    for (e, j), n in sorted(joint.items()):
        if n >= 3 and n * 2 >= max(en[e], ja[j]):
            result.setdefault(e, []).append(j)
    return {e: " ".join(js) for e, js in result.items() if len(js) <= 3}


def load(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf8"))
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if isinstance(v, str) and len(v) <= 64 and re.fullmatch("[a-z]+", k)}
    except (OSError, ValueError):
        pass
    return {}


def main_operation(query):
    """Separate constraints on secondary actions before interpreting exclusions."""
    query = re.split("したいが|したいけれど|したい。ただし", query, maxsplit=1)[0]
    return re.sub("複製せずに?|コピーせずに?", " ", query)


def positive(query):
    """Isolate the intended operation after an explicit exclusion."""
    # A negated copy does not negate the owner of a transfer operation.
    query = main_operation(query)
    parts = re.split(r"ではなく|じゃなく|する代わりに|せずに?|しないで|を除いて|を使わずに?|を除く", query)
    return parts[-1] if not re.search("しない(?:で|$|よう)|(?:不要|禁止|以外)(?:です)?[。！]?$", parts[-1]) else ""
