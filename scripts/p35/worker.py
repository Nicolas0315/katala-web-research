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


def parse(line):
    if not line.endswith(b"\n"):
        raise ValueError("Truncated request")
    data = json.loads(line)
    if not isinstance(data, dict):
        raise ValueError("Invalid request")
    host, q = data["host"], data["query"]
    if host not in HOSTS or not isinstance(q, str) or not q.strip() or len(q) > 500:
        raise ValueError("Invalid search")
    q.encode("utf-8")
    return Request(q, host), data.get("audit") is True


def serve(model, path):
    from katala_web_research.local_socket import listener

    with listener(path) as server:
        print("ready", flush=True)
        while True:
            with ExitStack() as stack:
                connections = []
                requests = []
                audit = []
                deadline = 0.0
                for n in range(4):
                    if n and not select.select([server], [], [], max(0.0, deadline - time.perf_counter()))[0]:
                        break
                    conn = stack.enter_context(server.accept()[0])
                    if not n:
                        deadline = time.perf_counter() + 0.0015
                    conn.settimeout(0.25)
                    try:
                        with conn.makefile("rb") as stream:
                            req, debug = parse(stream.readline(65536))
                    except (KeyError, ValueError, TypeError, OSError, RecursionError):
                        continue
                    requests.append(req)
                    audit.append(debug)
                    connections.append(conn)
                if not requests:
                    continue
                try:
                    results = model.infer(requests, audit)
                except (ValueError, KeyError, RuntimeError, TypeError, OverflowError):
                    # Close this batch. The caller can still use the original local path.
                    continue
                for conn, answer in zip(connections, results, strict=True):
                    with suppress(OSError):
                        conn.sendall(json.dumps(answer, ensure_ascii=False, allow_nan=False).encode() + b"\n")


if __name__ == "__main__":
    root, encoder, cross, socket_path = map(Path, sys.argv[1:5])
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    sys.path.insert(0, str(root.parent))
    screen = Path(sys.argv[5]) if len(sys.argv) > 5 else None
    engine = Pipeline(root, encoder, cross, screen)
    engine.infer([Request("Rustで配列の要素を取り出したい", "doc.rust-lang.org")] * 4)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    serve(engine, socket_path)
