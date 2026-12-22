import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from katala_web_research import leader
from katala_web_research.models import SearchResult


class LeaderTests(unittest.TestCase):
    def setUp(self):
        self.hits = [
            SearchResult(
                url=f"https://numpy.org/{i}",
                title="",
                score=10 - i,
                metadata={"engine_ranks": {}, "mart_score": 0, "selection_score": int(i == 2)},
            )
            for i in range(6)
        ]
        self.weights = [1.0] + [0.0] * leader.WIDTH

    def test_domain_and_order(self):
        leader.select("配列", self.hits, {"*": [0.0] * len(self.weights), "numpy.org": self.weights})
        self.assertEqual([x.url[-1] for x in self.hits], list("201345"))
        self.assertEqual([h.rank for h in self.hits[:5]], [1, 2, 3, 4, 5])

    def test_direct_and_margin(self):
        self.weights[-1] = 1
        leader.select("配列", self.hits, {"*": self.weights})
        self.assertEqual(self.hits[0].url[-1], "0")
        self.weights[-1] = 0
        self.hits[0].metadata["route_target"] = True
        leader.select("配列", self.hits, {"*": self.weights})
        self.assertEqual(self.hits[0].url[-1], "0")

    def test_invalid(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "leader32.json").write_text('{"*":[0]}')
            with self.assertRaises(ValueError):
                leader.rerank("配列", self.hits, path)
