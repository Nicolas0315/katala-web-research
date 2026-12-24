"""Run with the optional embedding environment and unittest."""

import os
import subprocess
import sys
import unittest

from projection import Projection


class WorkerTests(unittest.TestCase):
    def test_incomplete_response_and_timeout(self):
        for code, error in [("print('short')", OSError), ("import time; time.sleep(10)", TimeoutError)]:
            with (
                self.subTest(code=code),
                subprocess.Popen(
                    [sys.executable, "-c", "import sys;sys.stdin.buffer.read(4096);" + code],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                ) as worker,
            ):
                try:
                    os.set_blocking(worker.stdin.fileno(), False)
                    os.set_blocking(worker.stdout.fileno(), False)
                    with self.assertRaises(error):
                        Projection._exchange(worker, bytes(4096), timeout=0.5)
                finally:
                    worker.kill()


if __name__ == "__main__":
    unittest.main()
