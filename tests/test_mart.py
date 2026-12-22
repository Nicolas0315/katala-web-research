import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from katala_web_research import mart, purpose_index
from katala_web_research.archive import Archive
from katala_web_research.models import PageSnapshot, SearchResult


class MartTests(unittest.TestCase):
    def test_tree(self):
        trees = [[0, 1.0, 2.0, -1.0], 0.5]
        self.assertTrue(all(map(mart.valid, trees)))
        self.assertEqual(mart.predict(trees, [1.0]), 2.5)
        self.assertEqual(mart.predict(trees, [2.0]), -0.5)
        self.assertFalse(mart.valid([-1, 0, 1, 1]))
        self.assertFalse(mart.valid(float("nan")))

    def test_match(self):
        self.assertGreater(
            purpose_index.evidence("最大値を変更", "最大値を変更できる"),
            purpose_index.evidence("最大値を変更", "読み取り専用の最小値"),
        )

    def test_index(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "pages"
            db = Archive(path)
            try:
                url = purpose_index.ROOT + "API/Example"
                db.upsert_page(PageSnapshot(url, "Example", "画像の最大解像度を設定できる", "official", "now"))
            finally:
                db.close()
            self.assertEqual(purpose_index.lookup(path, "画像の最大解像度を設定したい")[0].url, url)
            self.assertFalse(purpose_index.lookup(path, "音声を再生する"))

    def test_reserve(self):
        hits = [SearchResult(url=str(i), title="", metadata={"engine_ranks": {}}) for i in range(65)]
        hits[63].metadata["engine_ranks"]["target"] = 1
        hits[-1].metadata["phrase_score"] = 10
        pool = hits[:64]
        purpose_index.reserve(hits, pool)
        self.assertIn(hits[-1], pool)
        self.assertIn(hits[63], pool)
        self.assertEqual(len({h.url for h in pool}), 64)

    def test_reorder_preserves_membership(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "mart31.json").write_text("[[0, 1, 0, 1]]")
            hits = [
                SearchResult(
                    url=str(i),
                    title="",
                    score=10 - i,
                    metadata={"cpu_rank": i + 1, "selection_score": i, "engine_ranks": {}},
                )
                for i in range(6)
            ]
            hits[0].metadata["route_target"] = True
            mart.reorder(hits, root)
            self.assertEqual(hits[0].url, "0")
            hits[0].metadata["route_target"] = False
            mart.reorder(hits, root)
            self.assertEqual([h.url for h in hits], ["2", "3", "4", "0", "1", "5"])
