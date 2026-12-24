"""Optional local residual adapter, with interchangeable Rust and MLX backends."""

import atexit
import os
import subprocess
from contextlib import suppress

import numpy as np


class Projection:
    def __init__(self, path, mode):
        self.mode = mode
        self.process = None
        if path.stat().st_size != 1024 * 1024 * 4:
            raise ValueError("Wrong adapter length")
        if mode == "rust":
            binary = os.environ["KWR_PROJECTION_BINARY"]
            if not os.path.isabs(binary):
                raise ValueError("Expected an absolute local executable path")
            self.process = subprocess.Popen([binary, "project", path], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            atexit.register(self.close)
        elif mode == "mlx":
            import mlx.core as mx

            self.mx = mx
            self.weights = mx.array(np.fromfile(path, dtype="<f4").reshape(1024, 1024))
        else:
            raise ValueError("Unknown projection mode")

    def close(self):
        p = self.process
        if p:
            with suppress(OSError):
                p.stdin.close()
            try:
                p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            p.stdout.close()
            self.process = None

    def __call__(self, x):
        if len(x) == 0:
            return x
        x = np.ascontiguousarray(x, dtype="<f4")
        if x.ndim != 2 or x.shape[1] != 1024 or not np.isfinite(x).all():
            raise ValueError("Invalid query embedding")
        if self.mode == "mlx":
            t = self.mx.array(x)
            y = np.asarray(t + 0.35 * (t @ self.weights))
        else:
            p = self.process
            rows = []
            if p is None:
                raise RuntimeError("Projection closed")
            for row in x:
                p.stdin.write(row.tobytes())
                p.stdin.flush()
                rows.append(np.frombuffer(p.stdout.read(4096), dtype="<f4"))
            y = np.stack(rows)
        if y.shape != x.shape or not np.isfinite(y).all():
            raise ValueError("Invalid projection result")
        return y / np.maximum(np.linalg.norm(y, axis=1, keepdims=True), 1e-8)
