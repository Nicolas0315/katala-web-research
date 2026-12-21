import json
import unittest
from unittest.mock import patch

from katala_web_research import neural
from katala_web_research.models import SearchResult


class NeuralTests(unittest.TestCase):
    @patch("socket.socket")
    def test_scoped_response(self, socket):
        stream = socket.return_value.__enter__.return_value.makefile.return_value.__enter__.return_value
        prefix = "https://git-scm.com/docs/"
        for row in [["https://example.org/", 0.2, 0], [prefix + "git-status", 0.3, float("nan")]]:
            stream.readline.return_value = json.dumps([row])
            with self.assertRaises(ValueError):
                neural.fetch("/socket", "Gitの状態", prefix, "full")
        stream.readline.return_value = json.dumps([[prefix + "git-add", 0.5, None]])
        self.assertEqual(len(neural.fetch("/socket", "Gitで追加", prefix, "noce")), 1)

    def test_boost(self):
        hits = [SearchResult(title="one", url="a", score=2), SearchResult(title="two", url="b", score=1)]
        extra = [SearchResult(title="two", url="b", rank=1, metadata={"ruri": 0.8, "gpu_logit": 3})]
        neural.boost(hits, extra)
        self.assertEqual([h.url for h in hits], ["b", "a"])
        self.assertEqual(hits[0].metadata["gpu_logit"], 3)

    @unittest.skipUnless(__import__("os").name == "posix", "Unix sockets")
    def test_restart(self):
        import socket
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from katala_web_research.local_socket import listener

        with TemporaryDirectory(dir="/tmp") as directory:
            path = Path(directory) / "model"
            with socket.socket(socket.AF_UNIX) as old:
                old.bind(str(path))
            with listener(path):
                with self.assertRaises(FileExistsError), listener(path):
                    self.fail("replaced active listener")
                self.assertTrue(path.is_socket())
            self.assertFalse(path.exists())
            with listener(path):
                path.unlink()
                path.write_text("keep")
            with self.assertRaises(FileExistsError), listener(path):
                self.fail("replaced file")
            self.assertEqual(path.read_text(), "keep")

    @patch("katala_web_research.neural.Archive")
    @patch("katala_web_research.neural.fetch")
    def test_fused_section_and_atomic_validation(self, fetch, archive):
        from pathlib import Path
        from unittest.mock import Mock

        prefix = "https://git-scm.com/docs/"
        urls = [prefix + "git-add", prefix + "git-status"]
        hits = [SearchResult(title=u, url=u, source="archive", score=2 - i) for i, u in enumerate(urls)]
        section = Mock()
        section.locate.return_value = (35, 900)
        sql = archive.return_value.conn.execute
        sql.return_value.fetchone.return_value = ("body\ntext",)
        args = ("/socket", "Git", prefix, hits, Path("db"), section, "1")
        fetch.return_value = [[urls[1], 0, 3], [urls[0], 0, -3]]
        with self.assertRaises(ValueError):
            neural.rerank(*args)
        self.assertEqual(hits[0].score, 2)
        fetch.return_value.reverse()
        neural.rerank(*args)
        self.assertEqual(fetch.call_args.args[-1][0], [urls[0], "body text"])
        self.assertEqual(sql.call_args.args[1], (36, 180, urls[1]))
        self.assertEqual(hits[0].url, urls[1])
        self.assertEqual(hits[0].metadata["gpu_section_start"], 35)
        self.assertEqual(hits[0].rank, 1)
