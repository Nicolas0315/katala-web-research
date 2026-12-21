import unittest

from katala_web_research import diverse
from katala_web_research.models import SearchResult


def hit(i):
    return SearchResult(
        title="array",
        url=f"https://a/{i}",
        rank=i,
        score=1 / i,
        metadata={"engine_ranks": {"semantic": i}, "cpu_rank": i},
    )


class DiverseTests(unittest.TestCase):
    def test_scope(self):
        h = hit(1)
        h.url = "https://numpy.org/doc/stable/reference/generated/numpy.memmap.ndim.html"
        self.assertEqual(diverse.scope("配列の次元", h), -1)
        self.assertEqual(diverse.scope("メモリにマップしたファイルの次元", h), 1)
        self.assertEqual(diverse.scope("配列の次元", hit(2)), 0)

    def test_source_cutoff(self):
        rows = [hit(i) for i in range(1, 35)]
        rows[31].metadata["engine_ranks"] = {"cli": 1}
        rows[32].metadata["engine_ranks"] = {"ruri": 1}
        chosen = diverse.choose(rows, 6)
        self.assertEqual(rows[:3], chosen[:3])
        self.assertIn(rows[31], chosen)
        self.assertNotIn(rows[32], chosen)
        self.assertEqual(len({h.url for h in chosen}), 6)

    def test_top_five_boundary(self):
        rows = [hit(i) for i in range(1, 8)]
        before = rows.copy()
        rows[1].metadata.update(object_match=1, concept=20, action_match=1)
        diverse.promote(rows)
        self.assertIs(rows[0], before[1])
        self.assertEqual(rows[5:], before[5:])
        self.assertEqual([h.rank for h in rows], list(range(1, 8)))
        self.assertEqual([h.score for h in rows], [1 / i for i in range(1, 8)])
