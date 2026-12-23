"""Local multilingual Qwen3 pair scorer. Share the constant system instruction only."""

import numpy as np
from encoding import Encoder, Prefix

HEAD = (
    '<|im_start|>system\nDetermine whether the document addresses the user intent. Answer only "yes" or "no".'
    "<|im_end|>\n<|im_start|>user\n<Instruct>: Find the official developer documentation for the specific task.\n<Query>:"
)
TAIL = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"


def query_tokens(tokens, capacity, preserve):
    """Give long requests room for the final condition while reserving document evidence."""
    half = capacity // 2
    if not preserve:
        return tokens[:half]
    width = max(half, capacity - 32)
    if len(tokens) <= width:
        return tokens
    front = width // 2
    return tokens[:front] + tokens[-(width - front) :]


class CrossEncoder(Encoder):
    preserve_conditions = False

    def __init__(self, directory):
        super().__init__(directory)
        from mlx_lm.models.cache import KVCache

        mx = self.mx
        if not self.model.args.tie_word_embeddings or hasattr(self.model.embed_tokens, "bits"):
            raise ValueError("Use unquantized Qwen3-Reranker-0.6B")
        targets = [self.tok.convert_tokens_to_ids(word) for word in ("yes", "no")]
        self.projection = self.model.embed_tokens.weight[targets].astype(mx.float32)
        self.head = self.tokens(HEAD)
        self.tail = self.tokens(TAIL)
        cache = [KVCache() for _ in self.model.layers]
        self.model(mx.array([self.head]), cache=cache)
        self.prefix = [Prefix(mx, layer.state) for layer in cache]
        mx.eval(self.projection, [(p.keys, p.values) for p in self.prefix])

    def tokens(self, text):
        return self.tok.encode(text, add_special_tokens=False)

    def document(self, text):
        return self.tokens("\n<Document>: " + text)

    def evaluate(self, pairs, limit=160, *, rows=None):
        mx = self.mx
        capacity = limit - len(self.head) - len(self.tail)
        if capacity < 32 or not pairs:
            raise ValueError("Invalid pair batch or token budget")
        inputs = []
        for query, doc in pairs:
            q = query_tokens(self.tokens(" " + query), capacity, self.preserve_conditions)
            tokens = self.document(doc) if isinstance(doc, str) else doc
            inputs.append(q + tokens[: capacity - len(q)] + self.tail)
        if rows is not None and len(inputs) > rows:
            raise ValueError("Too many pairs")
        batch = inputs + [[0]] * ((rows or len(inputs)) - len(inputs))
        hidden = self.hidden(batch, limit - len(self.head), self.prefix)
        logits = hidden.astype(mx.float32) @ self.projection.T
        values = np.asarray(logits[:, 0] - logits[:, 1])[: len(inputs)]
        features = np.asarray(hidden.astype(mx.float32))[: len(inputs)]
        if not np.isfinite(values).all() or not np.isfinite(features).all():
            raise ValueError("Invalid pair judgments")
        return values, features
