import unittest
from concurrent.futures import Future
from pathlib import Path

from katala_web_research import neural, purpose_fusion
from katala_web_research.models import SearchResult


def hit(i, rank):
    return SearchResult(
        title="",
        url=f"https://example.org/{i}",
        score=100 - i,
        rank=i,
        metadata={"cpu_rank": i, "engine_ranks": {"purpose34": rank}},
    )


class PurposeTests(unittest.TestCase):
    def test_shortlist_and_winner(self):
        hits = [hit(i, 100 + i) for i in range(1, 65)]
        hits[6].metadata["engine_ranks"]["purpose34"] = 1
        purpose_fusion.apply(hits)
        self.assertEqual(hits[0].url, "https://example.org/1")
        self.assertIn("https://example.org/7", [h.url for h in hits[:5]])
        self.assertEqual(len({h.url for h in hits}), 64)
        for i, h in enumerate(hits, 1):
            self.assertEqual((h.rank, h.score), (i, 100 - i))

    def test_protected(self):
        hits = [hit(i, 65 - i) for i in range(1, 65)]
        hits[3].metadata["operation_target"] = True
        before = list(hits)
        purpose_fusion.apply(hits)
        self.assertEqual(hits, before)

    def test_recall(self):
        hits = [hit(i, i + 20) for i in range(1, 65)]
        hits[-1].metadata["route_target"] = True
        purpose_fusion.reserve([*hits, hit(65, 2), hit(66, 17)], hits)
        self.assertEqual([h.rank for h in hits[-2:]], [65, 64])

    def test_bad_response(self):
        f = Future()
        f.set_result([["https://example.org/", 1, None]])
        with self.assertRaises(ValueError):
            neural.resolve_purpose(Path("unused"), f, [])
