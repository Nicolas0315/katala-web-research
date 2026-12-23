"""Causal last-token pooling for local MLX embeddings and short paired judgments."""

import os

import numpy as np


def instruction(query):
    return (
        "Instruct: Retrieve the official technical documentation that directly implements the requested operation, including its object and constraints.\nQuery:"
        + query
    )


class Prefix:
    def __init__(self, mx, kv):
        self.mx = mx
        self.keys, self.values = kv
        self.offset = int(self.keys.shape[2])

    def update_and_fetch(self, keys, values):
        # Read-only prefix: neither requests nor docs are retained across batches.
        def prepend(prefix, data):
            shape = (data.shape[0], *prefix.shape[1:])
            return self.mx.concatenate((self.mx.broadcast_to(prefix, shape), data), axis=2)

        return prepend(self.keys, keys), prepend(self.values, values)


def query_batches(items, prefix, *, short_width=64):
    """Group on individual token counts. Fall back if tokenization crosses the prefix boundary."""
    batches = {}
    for i, item in enumerate(items):
        matched = bool(prefix and len(item) > len(prefix) and item[: len(prefix)] == prefix)
        skip = len(prefix) if matched else 0
        width = short_width if len(item) - skip <= short_width else 112 - skip
        indices, tokens = batches.setdefault((matched, width), ([], []))
        indices.append(i)
        tokens.append(item[skip:111] + item[-1:] if len(item) > 112 else item[skip:])
    for (matched, width), (indices, tokens) in batches.items():
        yield matched, width, indices, tokens


class Encoder:
    def __init__(self, directory):
        # Only MLX is used. Avoid loading PyTorch and its separate OpenMP runtime via Transformers.
        os.environ["USE_TORCH"] = "0"
        import mlx.core as mx
        from mlx_lm import load

        mx.set_cache_limit(256 << 20)
        mx.set_memory_limit(10 << 30)
        self.mx = mx
        m, self.tok = load(str(directory.resolve()))
        self.model = m.model
        self._compiled = None
        self._prefix = None
        self._constant = []
        self.short_width = 48 if os.getenv("KWR_QUERY_WIDTH") == "48" else 64

    def prepare_queries(self):
        """Precompute keys and values for the constant instruction, excluding its final punctuation."""
        from mlx_lm.models.cache import KVCache

        mx = self.mx
        prefix = self.tok.encode(instruction(""))[:-1]
        if not 1 <= len(prefix) <= 48:
            raise ValueError("Unsupported instruction length")
        cache = [KVCache() for _ in self.model.layers]
        self.model(mx.array([prefix]), cache=cache)
        values = [Prefix(mx, layer.state) for layer in cache]
        mx.eval([(p.keys, p.values) for p in values])
        self._constant = prefix
        self.prepare_inference(values)

    def prepare_inference(self, prefix=None):
        # Capture only immutable weights and the constant instruction (if any).
        self._prefix = prefix
        self._compiled = self.mx.compile(lambda ids: self.model(ids, cache=prefix))

    def hidden(self, tokens, width=None, cache=None):
        # Causal attention permits right-padding when pooling before the pad tokens.
        mx = self.mx
        n = width or max(len(t) for t in tokens)
        ids = mx.array([t + [0] * (n - len(t)) for t in tokens])
        ends = mx.array([len(t) - 1 for t in tokens])
        if self._compiled is not None and cache is self._prefix:
            hidden = self._compiled(ids)
        else:
            hidden = self.model(ids, cache=cache)
        return hidden[mx.arange(len(tokens)), ends, :]

    def queries(self, queries):
        # Changing matrix shapes can change half-precision kernels and flip near-ties.
        # Split long queries out instead of truncating them to a shorter neighbour.
        if not 1 <= len(queries) <= 4:
            raise ValueError("Expected 1-4 requests")
        mx = self.mx
        items = [self.tok.encode(instruction(q)) for q in queries]
        result = [None] * len(items)
        for shared, width, indices, tokens in query_batches(items, self._constant, short_width=self.short_width):
            cache = self._prefix if shared else None
            v = self.hidden(tokens + [[0]] * (4 - len(tokens)), width, cache).astype(mx.float32)
            matrix = np.asarray(v / mx.maximum(mx.linalg.norm(v, axis=1, keepdims=True), 1e-8))
            for position, i in enumerate(indices):
                result[i] = matrix[position]
        return np.stack(result)

    def encode(self, texts, limit=160):
        mx = self.mx
        tokens = [self.tok.encode(t) for t in texts]
        v = self.hidden([p[: limit - 1] + p[-1:] if len(p) > limit else p for p in tokens]).astype(mx.float32)
        return np.asarray(v / mx.maximum(mx.linalg.norm(v, axis=1, keepdims=True), 1e-8))

    def batches(self, texts, limit=160, batch=32):
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        arrays = []
        for i in range(0, len(order), batch):
            arrays.append(self.encode([texts[j] for j in order[i : i + batch]], limit))
        matrix = np.vstack(arrays)[np.argsort(order)]
        if not np.isfinite(matrix).all() or (np.linalg.norm(matrix, axis=1) < 0.99).any():
            raise ValueError("Invalid vectors")
        return matrix
