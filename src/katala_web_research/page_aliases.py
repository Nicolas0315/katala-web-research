"""Group known NumPy spellings only when the complete archive bodies agree."""

import hashlib

PREFIX = "https://numpy.org/doc/stable/reference/generated/numpy."
SPELLINGS = (("ma.masked_array.", "ma.MaskedArray."), ("lib.scimath.", "emath."))


def identity(url, body):
    if not url.startswith(PREFIX) or not body or len(body) < 100:
        return url
    for old, new in SPELLINGS:
        if url.startswith((PREFIX + old, PREFIX + new)):
            return url.replace(old, new), hashlib.sha256(body.replace(old, new).encode()).digest()
    return url
