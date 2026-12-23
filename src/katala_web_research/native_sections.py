"""Opt-in worker for a trusted local binary and immutable section snapshot."""

import atexit
import json
import os
import subprocess
import threading

_lock = threading.RLock()
_child = None
_key = None


@atexit.register
def close():
    global _child
    with _lock:
        if _child:
            _child.stdin.close()
            _child.wait()
            _child.stdout.close()
            _child = None


def request(path=None, **payload):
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
                    text=True,
                    encoding="utf8",
                )
                _key = key
        if not _child:
            return None
        _child.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        _child.stdin.flush()
        line = _child.stdout.readline()
        if not line:
            raise OSError("Section worker stopped")
        return json.loads(line)
