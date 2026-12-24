"""A small Japanese ModernBERT cross-encoder for the profile-based document view."""

import json

import mlx.core as mx
import numpy as np
from compact_cross import fingerprint
from indexing import checksum
from mlx import nn
from tokenizers import Tokenizer

LIMIT = 96
CONFIG = {
    "model_type": "modernbert",
    "hidden_size": 384,
    "num_attention_heads": 6,
    "num_hidden_layers": 13,
    "hidden_activation": "gelu",
    "classifier_activation": "gelu",
    "classifier_pooling": "cls",
    "local_attention": 128,
    "global_attn_every_n_layers": 3,
    "global_rope_theta": 160000.0,
    "local_rope_theta": 10000.0,
    "bos_token_id": 1,
    "eos_token_id": 2,
    "pad_token_id": 3,
    "attention_bias": False,
    "norm_bias": False,
    "mlp_bias": False,
    "norm_eps": 1e-5,
}


def dependencies(root, path):
    return dict(
        version=1,
        base=fingerprint(path),
        ranking=checksum(root / "ranking.json"),
        routing=checksum(root / "routing.json"),
        passages=checksum(root / "segments" / "pool.json"),
    )


def load(root, path):
    directory = root / "japanese"
    metadata = json.loads((directory / "model.json").read_text())
    head = directory / "head.safetensors"
    if metadata["dependencies"] != dependencies(root, path) or metadata["weights"] != checksum(head):
        raise ValueError("Japanese reranker mismatch")
    model = Japanese(path)
    model.load_head(head)
    return model


class Japanese:
    def __init__(self, path):
        self.tok = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tok.no_padding()
        self.tok.no_truncation()
        self.cfg = json.loads((path / "config.json").read_text())
        if any(self.cfg.get(k) != v for k, v in CONFIG.items()):
            raise ValueError("Unsupported Japanese model")
        self.weights = {k: v.astype(mx.float16) for k, v in mx.load(str(path / "model.safetensors")).items()}
        mx.eval(self.weights)
        self.inference = mx.compile(self.forward)

    def tokens(self, text):
        return self.tok.encode(text, add_special_tokens=False).ids

    def trainable(self):
        return {
            k: v
            for k, v in self.weights.items()
            if not k.startswith("model.embeddings.")
            and (not k.startswith("model.layers.") or int(k.split(".")[2]) >= 4)
        }

    def replace(self, w):
        return {**self.weights, **{k: v.astype(mx.float16) for k, v in w.items()}}

    def load_head(self, path):
        head = mx.load(str(path))
        expected = self.trainable()
        if head.keys() != expected.keys() or any(v.shape != expected[k].shape for k, v in head.items()):
            raise ValueError("Incompatible Japanese weights")
        if not bool(mx.all(mx.stack([mx.all(mx.isfinite(v.astype(mx.float16))) for v in head.values()]))):
            raise ValueError("Non-finite Japanese weights")
        self.weights = self.replace(head)
        mx.eval(self.weights)
        self.inference = mx.compile(self.forward)

    def batch(self, queries, docs, capacity=0):
        rows = []
        for q, group in zip(queries, docs, strict=True):
            # The checkpoint's pair template uses EOS and BOS between the two sequences.
            prefix = [1] + self.tokens(q)[: LIMIT // 2] + [2, 1]
            for d in group:
                ids = prefix + d[: LIMIT - len(prefix) - 1] + [2]
                rows.append(ids + [3] * (LIMIT - len(ids)))
        if not rows or (capacity and capacity < len(rows)):
            raise ValueError("Invalid pair count")
        rows.extend([[1, 2, 1, 2] + [3] * (LIMIT - 4)] * (capacity - len(rows)))
        return np.asarray(rows, np.int32)

    def screen(self, queries, groups, docs, width):
        if any(len(g.ids) < width for g in groups):
            raise ValueError("Too few paired candidates")
        pairs = [[docs[j] for j in g.ids[:width]] for g in groups]
        # Avoid padding sparse batches to 28 pairs. Keep a bounded set of shapes.
        slots = 1 if len(groups) == 1 else 2 if len(groups) == 2 else 4
        batch = self.batch(queries, pairs, capacity=slots * width)
        # Reuse a small set of shapes and discard padding only when every row fits.
        for n in (64, 80):
            if not np.any(batch[:, n:] != 3):
                batch = np.ascontiguousarray(batch[:, :n])
                break
        z = np.asarray(self.inference(mx.array(batch)))
        return z[: len(groups) * width].reshape(len(groups), width)

    def pool_last(self):
        self.inference = mx.compile(lambda ids: self.forward(ids, pool_only=True))

    def forward(self, ids, weights=None, *, pool_only=False):
        w = self.weights if weights is None else weights

        def linear(x, p):
            return x @ w[p + ".weight"].T

        def norm(x, p):
            return mx.fast.layer_norm(x, w[p + ".weight"], None, 1e-5)

        b, n = ids.shape
        h = self.cfg["num_attention_heads"]
        d = self.cfg["hidden_size"] // h
        x = norm(w["model.embeddings.tok_embeddings.weight"][ids], "model.embeddings.norm")
        pos = mx.arange(n)
        mask = mx.where(ids[:, None, None, :] == 3, mx.array(-1e4, x.dtype), mx.array(0, x.dtype))
        local = mx.where(mx.abs(pos[:, None] - pos) > 64, mx.array(-1e4, x.dtype), mask)
        for i in range(self.cfg["num_hidden_layers"]):
            p = f"model.layers.{i}."
            a = norm(x, p + "attn_norm") if i else x
            fused = linear(a, p + "attn.Wqkv").reshape(b, n, 3, h, d).transpose(2, 0, 3, 1, 4)

            def rope(v, i=i):
                return mx.fast.rope(v, d, traditional=False, base=10000.0 if i % 3 else 160000.0, scale=1.0, offset=0)

            attention_mask = local if i % 3 else mask
            queries = fused[0]
            if pool_only and i + 1 == self.cfg["num_hidden_layers"]:
                # Only the first query contributes to the pooled output. Keep all keys and values.
                queries = queries[:, :, :1, :]
                attention_mask = attention_mask[:, :, :1, :]
                x = x[:, :1]
            ctx = mx.fast.scaled_dot_product_attention(
                rope(queries), rope(fused[1]), fused[2], scale=d**-0.5, mask=attention_mask
            )
            ctx = ctx.transpose(0, 2, 1, 3).reshape(b, x.shape[1], -1)
            x = x + linear(ctx, p + "attn.Wo")
            a, g = mx.split(linear(norm(x, p + "mlp_norm"), p + "mlp.Wi"), 2, axis=-1)
            x = x + linear(nn.gelu(a) * g, p + "mlp.Wo")
        z = norm(nn.gelu(linear(norm(x[:, 0], "model.final_norm"), "head.dense")), "head.norm")
        return (linear(z, "classifier") + w["classifier.bias"])[:, 0].astype(mx.float32)
