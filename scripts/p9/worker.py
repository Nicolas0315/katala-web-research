"""One local Metal inference worker for multiple MCP clients."""

import json
import os
import select
import signal
import sys
import time
from bisect import bisect_left
from pathlib import Path

import numpy as np
import torch
from embed import encode_tensor
from passages import passage
from safetensors.torch import load_file
from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer


class Worker:
    def __init__(self, root, ruri, cross, tuned=True):
        self.tokenizer = AutoTokenizer.from_pretrained(ruri, local_files_only=True)
        self.encoder = (
            AutoModel.from_pretrained(ruri, local_files_only=True, attn_implementation="eager").eval().half().to("mps")
        )
        self.ct = AutoTokenizer.from_pretrained(cross, local_files_only=True)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            cross, local_files_only=True, attn_implementation="eager"
        )
        if tuned:
            modern = self.model.config.model_type == "modernbert"
            name = Path(cross).name if modern else "tuned"
            delta = load_file(root / f"neural/{name}.safetensors")
            last = self.model.config.num_hidden_layers
            prefix = "model.layers" if modern else "roberta.encoder.layer"
            layers = (f"{prefix}.{last - 2}.", f"{prefix}.{last - 1}.", "classifier.", "head.")
            expected = {n for n, _ in self.model.named_parameters() if n.startswith(layers)}
            if set(delta) != expected:
                raise ValueError("Unexpected fine-tuned layers")
            self.model.load_state_dict(delta, strict=False)
        self.model.eval().half().to("mps")
        self.desc = {u: d for u, d, *_ in json.loads((root / "e5/purpose.json").read_text())}
        with np.load(root / "neural/docs.npz", allow_pickle=False) as data:
            self.urls = data["urls"].tolist()
            self.docs = data["vectors"]
        if self.urls != sorted(self.desc):
            raise ValueError("Archive mismatch")
        with np.load(root / "neural/examples.npz", allow_pickle=False) as data:
            self.ids = np.searchsorted(self.urls, data["urls"])
            if not np.array_equal(np.asarray(self.urls)[self.ids], data["urls"]):
                raise ValueError("Example mismatch")
            self.examples = data["vectors"]
        self.goals = None
        index = root / "neural/goals.npz"
        if index.exists():
            weights = np.load(root / "neural/goal_weights.npy", allow_pickle=False)
            with np.load(index, allow_pickle=False) as data:
                vectors = data["vectors"]
                if (
                    data["urls"].tolist() != self.urls
                    or vectors.shape != (len(self.urls), 2, self.docs.shape[1])
                    or weights.shape != (3,)
                ):
                    raise ValueError("Goal index mismatch")
                self.goals = self.docs * weights[0] + vectors[:, 0] * weights[1] + vectors[:, 1] * weights[2]
                if not np.isfinite(self.goals).all():
                    raise ValueError("Nonfinite goal index")

        self.spec_model = None
        path = os.environ.get("KWR_SPEC_MODEL")
        if path:
            self.spec_tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
            self.spec_model = (
                AutoModel.from_pretrained(path, local_files_only=True, attn_implementation="eager")
                .eval()
                .half()
                .to("mps")
            )
            with np.load(root / "neural/specs.npz", allow_pickle=False) as data:
                self.specs = data["vectors"]
                if (
                    data["urls"].tolist() != self.urls
                    or self.specs.shape != (len(self.urls), self.spec_model.config.hidden_size)
                    or not np.isfinite(self.specs).all()
                ):
                    raise ValueError("Specification index mismatch")

        self.purpose34 = None
        index34 = root / "neural/purpose34.npz"
        if index34.exists():
            with np.load(index34, allow_pickle=False) as data:
                vectors = data["vectors"]
                if (
                    self.spec_model is None
                    or data["urls"].tolist() != self.urls
                    or vectors.shape != self.specs.shape
                    or not np.isfinite(vectors).all()
                ):
                    raise ValueError("Purpose index mismatch")
                self.purpose34 = vectors

        self.tasks = None
        if (root / "neural/tasks.npz").exists():
            with np.load(root / "neural/tasks.npz", allow_pickle=False) as data:
                self.tasks = data["vectors"]
                if (
                    data["urls"].tolist() != self.urls
                    or self.tasks.shape != self.docs.shape
                    or not np.isfinite(self.tasks).all()
                ):
                    raise ValueError("Task index mismatch")

        self.meaning = None
        if (root / "neural/meaning.npz").exists():
            with np.load(root / "neural/meaning.npz", allow_pickle=False) as data:
                self.meaning = data["vectors"]
                if (
                    data["urls"].tolist() != self.urls
                    or self.meaning.shape != self.docs.shape
                    or not np.isfinite(self.meaning).all()
                ):
                    raise ValueError("Generated task index mismatch")

        self.screened = None
        if (root / "neural/screened.npz").exists():
            with np.load(root / "neural/screened.npz", allow_pickle=False) as data:
                self.screened = data["vectors"]
                if (
                    data["urls"].tolist() != self.urls
                    or self.screened.shape != self.docs.shape
                    or not np.isfinite(self.screened).all()
                ):
                    raise ValueError("Screened index mismatch")

    @torch.inference_mode()
    def infer(self, requests):
        use_purpose = [mode == "purpose34" for _, _, mode in requests]
        requests = [(q, p, "hybrid22" if mode == "purpose34" else mode) for q, p, mode in requests]
        texts = ["検索クエリ: " + q for q, _, mode in requests if isinstance(mode, str)]
        primary = encode_tensor(self.encoder, self.tokenizer, texts) if texts else None
        queries = [
            "query: " + q
            for q, _, mode in requests
            if mode in ("hybrid18", "tasks19", "meaning20", "list21", "hybrid22")
        ]
        if queries and self.spec_model is None:
            raise ValueError("Missing specification encoder")
        # Enqueue both encoders before synchronizing Metal with the host.
        secondary = encode_tensor(self.spec_model, self.spec_tokenizer, queries) if queries else None
        qv = iter(primary.cpu().numpy()) if primary is not None else iter(())
        spec_vectors = iter(secondary.cpu().numpy()) if secondary is not None else iter(())
        pairs = []
        results = []
        for query, prefix, mode in requests:
            if isinstance(mode, list):
                rows = []
                for url, section in mode:
                    desc = self.desc[url]
                    pairs.append((query, passage(desc, section)))
                    rows.append([url, 0, None])
                results.append(rows)
                continue
            v = next(qv)
            lo = bisect_left(self.urls, prefix)
            hi = bisect_left(self.urls, prefix[:-1] + "0")
            scores = self.docs[lo:hi] @ v
            if mode != "noqa":
                mask = (self.ids >= lo) & (self.ids < hi)
                idx = self.ids[mask] - lo
                scores[idx] = np.maximum(scores[idx], self.examples[mask] @ v - 0.03)
            if mode in ("recall", "hybrid18", "tasks19", "meaning20", "list21", "hybrid22"):
                if self.goals is None:
                    raise ValueError("Goal index missing")
                # One list and one vote per document across both vector representations.
                scores = 0.7 * scores + 0.3 * (self.goals[lo:hi] @ v)
            if mode in ("hybrid18", "tasks19", "meaning20", "list21", "hybrid22"):
                spec = next(spec_vectors)
                scores = 0.5 * scores + 0.5 * (self.specs[lo:hi] @ spec)
            wide = mode == "hybrid22" and prefix.startswith(
                (
                    "https://numpy.org/",
                    "https://doc.rust-lang.org/std/",
                    "https://doc.rust-lang.org/",
                    "https://docs.kernel.org/",
                )
            )
            best = scores.argsort()[::-1][
                : (
                    192
                    if wide
                    else 96
                    if mode in ("recall", "hybrid18", "tasks19", "meaning20", "list21", "hybrid22")
                    else 16
                )
            ]
            rows = [[self.urls[lo + i], float(scores[i]), None] for i in best]
            if mode in ("tasks19", "meaning20", "list21", "hybrid22"):
                matrix = (
                    self.screened
                    if mode in ("list21", "hybrid22")
                    else self.meaning
                    if mode == "meaning20"
                    else self.tasks
                )
                if matrix is None:
                    raise ValueError("Missing task index")
                tasks = matrix[lo:hi] @ v
                rows.extend([self.urls[lo + i], float(tasks[i]), None] for i in tasks.argsort()[::-1][: len(rows)])
                if use_purpose[len(results)]:
                    if self.purpose34 is None:
                        raise ValueError("Missing purpose index")
                    sims = self.purpose34[lo:hi] @ spec
                    rows.extend([self.urls[lo + i], float(sims[i]), None] for i in sims.argsort()[::-1][: len(best)])
            elif mode == "goals":
                if self.goals is None:
                    raise ValueError("Goal index missing")
                sims = self.goals[lo:hi] @ v
                more = sims.argsort()[::-1][:16]
                rows.extend([self.urls[lo + i], float(sims[i]), None] for i in more)
            elif mode not in ("noce", "recall", "hybrid18", "tasks19", "meaning20", "list21", "hybrid22"):
                pairs.extend((query, self.desc[u]) for u, _, _ in rows[:6])
            results.append(rows)
        if pairs:
            # Preserve request order across mixed stages while bounding the GPU batch.
            if len(pairs) > 64:
                raise ValueError("Reranker batch overflow")
            args = self.ct(pairs, padding="max_length", max_length=64, truncation=True, return_tensors="pt").to("mps")
            values = self.model(**args).logits.float().flatten().tolist()
            offset = 0
            for (_, _, mode), rows in zip(requests, results, strict=True):
                if mode not in ("goals", "recall", "noce", "hybrid18", "tasks19", "meaning20", "list21", "hybrid22"):
                    for row in rows if isinstance(mode, list) else rows[:6]:
                        row[2] = values[offset]
                        offset += 1
        return results


def serve(worker, path):
    from katala_web_research.local_socket import listener

    with listener(path) as server:
        print("ready", os.getpid(), flush=True)
        while True:
            deadline = 0.0
            sent = []
            sockets = []
            requests = []
            try:
                for i in range(4):
                    # Allow a shared window for short second-stage GPU batches.
                    wait = 0.00035 if requests and isinstance(requests[0][2], list) else 0.001
                    if worker.tasks is not None and requests:
                        # Do not restart the coalescing window for each arrival.
                        wait = max(0.0, deadline - time.perf_counter())
                    if i and not select.select([server], [], [], wait)[0]:
                        break
                    conn, _ = server.accept()
                    sockets.append(conn)
                    conn.settimeout(1)
                    with conn.makefile("rb") as reader:
                        request = json.loads(reader.readline(131072))
                    if isinstance(request, list) and len(request) == 4 and type(request[3]) is int:
                        stamp = request.pop()
                        if 0 <= time.monotonic_ns() - stamp <= 5_000_000_000:
                            sent.append(stamp)
                    if (
                        not isinstance(request, list)
                        or len(request) != 3
                        or not all(isinstance(v, str) for v in request[:2])
                        or not request[1].endswith("/")
                    ):
                        raise ValueError("bad input")
                    mode = request[2]
                    if isinstance(mode, list):
                        if not 1 <= len(mode) <= 16 or any(
                            not isinstance(url, str)
                            or not url.startswith(request[1])
                            or url not in worker.desc
                            or not isinstance(section, str)
                            or len(section) > 480
                            for url, section in mode
                        ):
                            raise ValueError("Invalid passages")
                    elif mode not in (
                        "full",
                        "noce",
                        "noqa",
                        "goals",
                        "recall",
                        "hybrid18",
                        "tasks19",
                        "meaning20",
                        "list21",
                        "hybrid22",
                        "purpose34",
                    ):
                        raise ValueError("Invalid mode")
                    if not requests:
                        deadline = time.perf_counter() + (
                            0.00015 if isinstance(mode, list) else 0.0002 if mode == "hybrid22" else 0.00055
                        )
                    requests.append(request)
                start = time.perf_counter()
                batch_ns = time.monotonic_ns()
                answers = worker.infer(requests)
                if sent:
                    print(
                        json.dumps(
                            {
                                "wait_ms": [(batch_ns - t) / 1e6 for t in sent],
                                "infer_ms": (time.monotonic_ns() - batch_ns) / 1e6,
                            }
                        ),
                        file=sys.stderr,
                        flush=True,
                    )
                print(len(answers), round((time.perf_counter() - start) * 1000, 2), flush=True)
                for conn, answer in zip(sockets, answers, strict=True):
                    conn.sendall(json.dumps(answer, allow_nan=False).encode() + b"\n")
            except Exception as exc:
                print(type(exc).__name__, str(exc)[:120], file=sys.stderr, flush=True)
            finally:
                for conn in sockets:
                    conn.close()


if __name__ == "__main__":
    root, ruri, cross, path = map(Path, sys.argv[1:5])
    worker = Worker(root, ruri, cross, "--base" not in sys.argv)
    worker.infer([("Gitの履歴を知りたい", "https://git-scm.com/docs/", "full")] * 4)
    sys.path.insert(0, str(root))
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    serve(worker, path)
