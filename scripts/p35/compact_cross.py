"""Bidirectional multilingual cross-encoder for short query/document pairs on MLX."""

import json
import os

import mlx.core as mx
import numpy as np
from indexing import checksum, context, web_description
from mlx import nn
from mlx.utils import tree_flatten, tree_map, tree_unflatten


def description(row):
    evidence = row.get("extra", row)
    text = evidence["summary"]
    if "mozilla" in row["url"]:
        text = web_description(text)
    goals = "。".join(row["intents"])
    return context(row) + " " + goals + " " + evidence["title"] + " " + text[:480]


def fingerprint(path):
    return {
        key: checksum(path / key)
        for key in ("config.json", "model.safetensors", "tokenizer.json", "tokenizer_config.json")
    }


def cast(tree, dtype):
    return tree_map(lambda x: x.astype(dtype), tree)


DEPTH = 8
SCREEN = 6
LIMIT = 96


class CompactReranker:
    """MLX implementation for the fixed multilingual mMARCO MiniLM checkpoint."""

    def __init__(self, path):
        precision = mx.float16
        spec = json.loads((path / "config.json").read_text())
        expected = dict(
            model_type="xlm-roberta",
            hidden_size=384,
            num_hidden_layers=12,
            num_attention_heads=12,
            intermediate_size=1536,
            pad_token_id=1,
        )
        if any(spec.get(k) != v for k, v in expected.items()):
            raise ValueError("Unsupported multilingual reranker")
        os.environ["USE_TORCH"] = "0"
        os.environ["TOKENIZERS_PARALLELISM"] = "false"
        from transformers import AutoTokenizer

        self.width = SCREEN
        self.tok = AutoTokenizer.from_pretrained(str(path.resolve()), local_files_only=True)
        params = mx.load(str(path / "model.safetensors"))

        def val(k):
            return params[k].astype(precision)

        def lin(k):
            return [val(k + ".weight"), val(k + ".bias")]

        def block(k):
            attn = [lin(k + ".attention.self." + a) for a in ["query", "key", "value"]]
            qkv = [mx.concatenate(parts, axis=0) for parts in zip(*attn, strict=True)]
            return dict(
                qkv=qkv,
                out=lin(k + ".attention.output.dense"),
                norm=lin(k + ".attention.output.LayerNorm"),
                wide=lin(k + ".intermediate.dense"),
                narrow=lin(k + ".output.dense"),
                end=lin(k + ".output.LayerNorm"),
            )

        key = "roberta.embeddings."
        self.tables = [
            val(key + "word_embeddings.weight"),
            val(key + "position_embeddings.weight")[2:],
            val(key + "token_type_embeddings.weight")[0],
        ]
        self.weights = dict(
            start=lin(key + "LayerNorm"),
            blocks=[block("roberta.encoder.layer." + str(i)) for i in range(12)],
            dense=lin("classifier.dense"),
            head=lin("classifier.out_proj"),
        )
        mx.eval(self.tables, self.weights)

    def trainable(self):
        w = self.weights
        return dict(blocks=w["blocks"][-DEPTH:], dense=w["dense"], head=w["head"])

    def replace(self, head):
        w = self.weights
        h = cast(head, mx.float16)
        return dict(start=w["start"], blocks=w["blocks"][:-DEPTH] + h["blocks"], dense=h["dense"], head=h["head"])

    def load_head(self, path):
        data = mx.load(str(path))
        old = dict(tree_flatten(self.trainable()))
        if set(old) != set(data) or any(data[k].shape != v.shape for k, v in old.items()):
            raise ValueError("Invalid reranker weights")
        if not all(bool(mx.all(mx.isfinite(v))) for v in data.values()):
            raise ValueError("Nonfinite reranker weights")
        self.weights = self.replace(tree_unflatten(list(data.items())))
        mx.eval(self.weights)
        self.inference = mx.compile(self.encode)

    def tokens(self, text):
        return self.tok.encode(text, add_special_tokens=False)

    def batch(self, queries, docs, limit, capacity=0):
        if not queries or len(queries) != len(docs) or limit not in (96, 128):
            raise ValueError("Invalid pair dimensions")
        cells = []
        for q, dd in zip(queries, docs, strict=True):
            tokens = self.tokens(q)[: limit // 2]
            prefix = [0] + tokens + [2, 2]
            for doc in dd:
                suffix = self.tokens(doc) if isinstance(doc, str) else doc
                row = prefix + suffix[: limit - len(prefix) - 1] + [2]
                cells.append(row + [1] * (limit - len(row)))
        if not cells or 0 < capacity < len(cells):
            raise ValueError("Invalid batch capacity")
        cells.extend([[0, 2] + [1] * (limit - 2)] * (capacity - len(cells)))
        return np.asarray(cells, dtype="int32")

    def pool_last(self):
        self.inference = mx.compile(lambda ids: self.encode(ids, pool_only=True))

    def encode(self, ids, w=None, *, pool_only=False):
        if w is None:
            w = self.weights

        def linear(x, p):
            return mx.addmm(p[1], x, p[0].T)

        def norm(x, p):
            return mx.fast.layer_norm(x, p[0], p[1], 1e-5)

        b, n = ids.shape
        a, p, t = self.tables
        x = norm(a[ids] + t + p[:n], w["start"])
        mask = mx.where(ids == 1, mx.array(-1e4, x.dtype), mx.array(0, x.dtype))[:, None, None, :]
        for index, layer in enumerate(w["blocks"]):
            fused = linear(x, layer["qkv"]).reshape(b, n, 3, 12, 32).transpose(2, 0, 3, 1, 4)
            q, k, v = fused[0], fused[1], fused[2]
            h = mx.fast.scaled_dot_product_attention(q, k, v, scale=32**-0.5, mask=mask)
            h = h.transpose(0, 2, 1, 3).reshape(b, n, -1)
            # All positions supplied attention. Only the first feeds the classifier.
            if pool_only and index + 1 == len(w["blocks"]):
                h, x = h[:, :1], x[:, :1]
            x = norm(x + linear(h, layer["out"]), layer["norm"])
            x = norm(x + linear(nn.gelu(linear(x, layer["wide"])), layer["narrow"]), layer["end"])
        y = mx.tanh(linear(x[:, 0], w["dense"]))
        score = linear(y, w["head"])[:, 0].astype(mx.float32)
        return score

    def screen(self, queries, groups, docs):
        batch = self.batch(
            queries,
            [[docs[j] for j in g.ids[: self.width]] for g in groups],
            LIMIT,
            # Keep the matrix shape fixed. A 6-row batch uses a different half-precision
            # reduction from a 12-row batch and can flip close scores for the same query.
            capacity=4 * self.width,
        )
        z = np.asarray(self.inference(mx.array(batch)))[: len(queries) * self.width]
        if not np.isfinite(z).all():
            raise ValueError("Nonfinite screening score")
        return z.reshape(len(queries), self.width)
