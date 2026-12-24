"""Bounded, process-shared local worker for Katala intent search."""

import json
import os
import select
import signal
import sys
import time
from contextlib import ExitStack, suppress
from pathlib import Path

from indexing import HOSTS
from pipeline import Pipeline
from ranking import Request


def parse(line, *, allow_auto=False):
    if not line.endswith(b"\n"):
        raise ValueError("Truncated request")
    data = json.loads(line)
    if not isinstance(data, dict):
        raise ValueError("Invalid request")
    host, q = data["host"], data["query"]
    if (
        (host not in HOSTS and not (allow_auto and host == "auto"))
        or not isinstance(q, str)
        or not q.strip()
        or len(q) > 500
    ):
        raise ValueError("Invalid search")
    q.encode("utf-8")
    return Request(q, host), data.get("audit") is True


def batch_window(adaptive, idle):
    # Let returning clients rejoin a busy batch instead of splitting GPU passes.
    if not adaptive:
        return 0.0025
    return 0.004 if idle < 0.005 else 0.0025


def serve(model, path):
    from katala_web_research.local_socket import listener

    with listener(path) as server:
        completed = float("-inf")
        print("ready", flush=True)
        while True:
            with ExitStack() as stack:
                connections = []
                requests = []
                audit = []
                arrivals = []
                deadline = 0.0
                for n in range(4):
                    if n and not select.select([server], [], [], max(0.0, deadline - time.perf_counter()))[0]:
                        break
                    conn = stack.enter_context(server.accept()[0])
                    arrival = time.perf_counter()
                    if not n:
                        window = batch_window(model.selector is not None, arrival - completed)
                        deadline = arrival + window
                    conn.settimeout(0.25)
                    try:
                        with conn.makefile("rb") as stream:
                            req, debug = parse(stream.readline(65536), allow_auto=model.selector is not None)
                    except (KeyError, ValueError, TypeError, OSError, RecursionError):
                        continue
                    arrivals.append(arrival)
                    requests.append(req)
                    audit.append(debug)
                    connections.append(conn)
                    if n == 1 and model.selector is not None:
                        # A second arrival indicates concurrency. Allow stragglers
                        # to join, without increasing the isolated query window.
                        deadline = max(deadline, arrivals[0] + 0.004)
                if not requests:
                    continue
                try:
                    started = time.perf_counter()
                    results = model.infer(requests, audit)
                    completed = time.perf_counter()
                except (ValueError, KeyError, RuntimeError, TypeError, OverflowError):
                    # Close this batch. The caller can still use the original local path.
                    continue
                for conn, answer, arrival in zip(connections, results, arrivals, strict=True):
                    if os.getenv("KWR_TIMINGS") == "1" and answer.get("hits"):
                        answer["timing_ms"] = {
                            "passage_ms": answer.pop("passage_ms", 0),
                            "passage_pairs": answer.pop("passage_pairs", 0),
                            "batch_size": len(requests),
                            "window_ms": 1000 * window,
                            "batch_wait": (started - arrival) * 1000,
                            "inference": (completed - started) * 1000,
                        }
                    with suppress(OSError):
                        conn.sendall(json.dumps(answer, ensure_ascii=False, allow_nan=False).encode() + b"\n")


if __name__ == "__main__":
    root, encoder, cross, socket_path = map(Path, sys.argv[1:5])
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    sys.path.insert(0, str(root.parent))
    screen = Path(sys.argv[5]) if len(sys.argv) > 5 else None
    japanese = Path(sys.argv[6]) if len(sys.argv) > 6 else None
    engine = Pipeline(
        root, encoder, cross, screen, adaptive=os.environ.get("KWR_FUSED") == "intent36", japanese=japanese
    )
    engine.infer([Request("Rustで配列の要素を取り出したい", "doc.rust-lang.org")] * 4)
    if engine.selector is not None:
        # Compile all supported comparison shapes before the two-second client deadline applies.
        for size in range(2, 11, 2):
            engine.cross.evaluate([("テスト", engine.documents[0])], limit=engine.limit, rows=size)
        engine.encoder.queries(["配列の要素の扱いについて" * 10])
        engine.infer([Request("範囲を指定して配列を取り出したい", "auto")])
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    serve(engine, socket_path)
