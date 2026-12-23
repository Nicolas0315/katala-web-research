"""Opt-in worker for a trusted local binary and immutable section snapshot."""

import atexit
import json
import os
import subprocess
import threading
import time
from contextlib import suppress

_lock = threading.RLock()
_child = None
_key = None
_stats = threading.local()


def reset_metrics():
    _stats.values = {"native_json_ms": 0.0, "native_roundtrip_ms": 0.0}


def metrics():
    return getattr(_stats, "values", {})


@atexit.register
def close():
    global _child
    with _lock:
        if _child:
            with suppress(OSError):
                _child.stdin.close()
            try:
                _child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                _child.kill()
                _child.wait()
            _child.stdout.close()
            _child = None


def request(path=None, **payload):
    with _lock:
        try:
            return _request(path, payload)
        except (OSError, ValueError):
            close()
            return None


def _request(path, payload):
    global _child, _key
    binary = os.getenv("KWR_SECTION_BINARY")
    if not binary or not os.path.isabs(binary):
        return None
    with _lock:
        if path:
            stamp = path.stat()
            key = (binary, path.resolve(), stamp.st_ino, stamp.st_mtime_ns)
            if key != _key or not _child or _child.poll() is not None:
                close()
                _child = subprocess.Popen(
                    [binary, "sections", str(path.resolve())],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                )
                _key = key
        if not _child:
            return None
        start = time.perf_counter()
        encoded = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        sent = time.perf_counter()
        _child.stdin.write(encoded)
        _child.stdin.flush()
        line = _child.stdout.readline()
        if not line:
            raise OSError("Section worker stopped")
        received = time.perf_counter()
        answer = json.loads(line)
        if values := metrics():
            values["native_json_ms"] += 1000 * ((sent - start) + (time.perf_counter() - received))
            values["native_roundtrip_ms"] += 1000 * (received - sent)
        return answer
