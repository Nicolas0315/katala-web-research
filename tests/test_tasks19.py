import unittest

from katala_web_research import diverse, shortlist
from katala_web_research.models import SearchResult


def hits():
    return [
        SearchResult(
            url=f"https://example.org/{i}",
            title=str(i),
            score=10 - i / 10,
            metadata={"engine_ranks": {"tasks": 80 - i}},
        )
        for i in range(80)
    ]


class Tasks(unittest.TestCase):
    def test_deep_source(self):
        pool = hits()
        shortlist.select(pool, [], "https://example.org/", balanced=True)
        self.assertEqual(sum("pool_rank" in h.metadata for h in pool), 64)
        self.assertIn("https://example.org/69", [h.url for h in pool[:64]])

    def test_disagreement(self):
        pool = hits()
        pool[11].metadata["engine_ranks"] = {"semantic": 1}
        chosen = diverse.contenders(pool, 6)
        self.assertEqual(chosen[:3], pool[:3])
        self.assertIn(pool[11], chosen)
        self.assertEqual(len({h.url for h in chosen}), 6)

    def test_tiny(self):
        self.assertEqual(diverse.contenders([], 6), [])
        self.assertEqual(len(diverse.contenders(hits(), 2)), 2)

    def test_heading_subset(self):
        from katala_web_research.japanese import _subset

        rows = (("https://x/some-words", "型変換"), ("https://x/b", "preloading"), ("https://x/c", "other"))
        features = [("word", frozenset({"word"}), 1.0), ("load", frozenset({"load"}), 1.0)]
        self.assertEqual(_subset("https://x/", rows, set(), features), list(rows[:2]))
        self.assertEqual(_subset("https://x/", rows, {"変換"}, []), [rows[0]])
        self.assertEqual(_subset("https://x/", ((rows[0][0], "更新"),), {"変換"}, []), [])
