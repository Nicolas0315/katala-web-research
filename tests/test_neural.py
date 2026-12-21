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
