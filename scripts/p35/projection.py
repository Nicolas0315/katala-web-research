"""Optional local residual adapter, with interchangeable Rust and MLX backends."""

import atexit
import os
import select
import subprocess
import time
from contextlib import suppress

import numpy as np


class Projection:
    def __init__(self, path, mode):
        self.mode = mode
        self.process = None
        if path.stat().st_size != 1024 * 1024 * 4:
            raise ValueError("Wrong adapter length")
        if mode in ("rust", "rust-batch"):
            binary = os.environ["KWR_PROJECTION_BINARY"]
            if not os.path.isabs(binary):
                raise ValueError("Expected an absolute local executable path")
            self.process = subprocess.Popen(
                [binary, "project-batch" if mode == "rust-batch" else "project", path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )
            atexit.register(self.close)
            try:
                os.set_blocking(self.process.stdin.fileno(), False)
                os.set_blocking(self.process.stdout.fileno(), False)
            except OSError:
                self.close()
                raise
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

    @staticmethod
    def _exchange(p, data, timeout=2.0, size=4096):
        deadline = time.monotonic() + timeout
        reply = bytearray()
        while len(reply) < size:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("Projection worker stalled")
            readable, writable, _ = select.select([p.stdout], [p.stdin] if data else [], [], left)
            if writable:
                data = data[os.write(p.stdin.fileno(), data) :]
            if readable:
                chunk = os.read(p.stdout.fileno(), size - len(reply))
                if not chunk:
                    raise OSError("Truncated projection reply")
                reply.extend(chunk)
        if data:
            raise OSError("Premature projection reply")
        return reply

    def __call__(self, x, metric=None):
        if len(x) == 0:
            return x
        x = np.ascontiguousarray(x, dtype="<f4")
        if x.ndim != 2 or x.shape[1] != 1024 or not np.isfinite(x).all():
            raise ValueError("Invalid query embedding")
        if self.mode == "mlx":
            t = self.mx.array(x)
            # Explicit fp32 reduction avoids reduced-precision GPU matmul.
            y = np.asarray(t + 0.35 * self.mx.sum(t[:, :, None] * self.weights[None, :, :], axis=1))
        else:
            p = self.process
            rows = []
            if p is None:
                raise RuntimeError("Projection closed")
            if self.mode == "rust-batch":
                scale = np.ones(1024, dtype="<f4") if metric is None else np.asarray(metric, dtype="<f4")
                if scale.shape != (1024,):
                    raise ValueError("Expected 1024 scales")
                for i in range(0, len(x), 8):
                    batch = x[i : i + 8]
                    payload = bytes([len(batch)]) + scale.tobytes() + batch.tobytes()
                    reply = self._exchange(p, payload, size=batch.nbytes)
                    rows.append(np.frombuffer(reply, dtype="<f4").reshape(-1, 1024))
                y = np.concatenate(rows)
            else:
                for row in x:
                    rows.append(np.frombuffer(self._exchange(p, row.tobytes()), dtype="<f4"))
                y = np.stack(rows)
        if y.shape != x.shape or not np.isfinite(y).all():
            raise ValueError("Invalid projection result")
        if self.mode in ("rust", "rust-batch"):
            norms = np.linalg.norm(y, axis=1)
            if not np.all(np.isclose(norms, 1, atol=1e-5) | np.all(x == 0, axis=1)):
                raise ValueError("Expected normalized worker output")
            return y
        return y / np.maximum(np.linalg.norm(y, axis=1, keepdims=True), 1e-8)
