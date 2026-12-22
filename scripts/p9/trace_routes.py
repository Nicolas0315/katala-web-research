"""Measure candidate coverage in a serial offline replay, outside the timed benchmark."""

from contextlib import ExitStack, contextmanager
from threading import Lock
from time import perf_counter
from unittest.mock import patch


@contextmanager
def trace(engine):
    records = {}
    lock = Lock()

    def wrap(name, fn):
        def measure(*args, **kwargs):
            start = perf_counter()
            result = fn(*args, **kwargs)
            ms = (perf_counter() - start) * 1000
            key = name
            if name == "worker":
                key = "cross_rpc" if isinstance(args[3], list) else "vector_rpc"
                urls = [r[0] for r in result]
                if args[3] == "goals":
                    mid = len(urls) // 2
                    with lock:
                        records["goals"] = (None, urls[mid:])
                        records["ruri"] = (None, urls[:mid])
            elif name == "sqlite_resolve":
                urls = [h.url for group in result for h in group]
            elif name == "cpu_rank":
                urls = [h.url for h in args[1] if "cpu_rank" in h.metadata]
            elif name == "hybrid":
                urls = [h.url for h in result[0]]
            else:
                urls = [h.url for h in result]
            with lock:
                elapsed, prior = records.get(key, (0.0, []))
                records[key] = (elapsed + ms, prior + urls)
            return result

        return measure

    with ExitStack() as stack:
        index = engine.hybrid.load
        for key, obj, method in [
            ("rustxng", engine, "fetch"),
            ("titles", engine, "headings"),
            ("concept", engine.shortlist, "retrieve"),
            *([("domain", engine.contrast, "domain")] if hasattr(engine, "contrast") else []),
            *(([("chunks", engine.section_terms, "retrieve")]) if hasattr(engine, "section_terms") else []),
            ("archive", engine.Archive, "query"),
            ("worker", engine.neural, "fetch"),
            *([("sqlite_resolve", engine.neural, "resolve_pair")] if hasattr(engine.neural, "resolve_pair") else []),
            ("cpu_rank", engine.intent_rank, "rank"),
            *([("cpu_rank", engine.listwise, "rank")] if hasattr(engine, "listwise") else []),
            ("sparse", engine.evidence, "find"),
            ("symbols", engine.symbols, "find"),
            ("definition", engine.definitions, "find"),
            ("cli", engine.cli_index, "find"),
        ]:
            stack.enter_context(patch.object(obj, method, wrap(key, getattr(obj, method))))
        import os
        from pathlib import Path

        if "KWR_E5_DIR" not in os.environ:
            yield records
            return
        cls = type(index(Path(os.environ["KWR_E5_DIR"])))
        stack.enter_context(patch.object(cls, "candidates", wrap("hybrid", cls.candidates)))
        yield records
