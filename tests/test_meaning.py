import tempfile
import unittest
from pathlib import Path

from katala_web_research import meaning, neural
from katala_web_research.archive import Archive
from katala_web_research.models import PageSnapshot


class MeaningTests(unittest.TestCase):
    def test_result_and_constraint(self):
        q = meaning.query("最後の位置を整数で取得したい")
        a = meaning.features(q, "first", "", "string")
        b = meaning.features(q, "last", "", "integer index")
        self.assertGreater(b[7], a[7])
        self.assertEqual(a[6], 1)
        self.assertEqual(b[6], 0)
        self.assertEqual(len(b), 13)

    def test_shared_url(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "archive.db"
            db = Archive(path)
            u = "https://example.org/item"
            try:
                db.upsert_page(PageSnapshot(u, "name", "official", "test", "2026"))
            finally:
                db.close()
            left, right = neural.resolve_pair(
                path, [[u, 0.8, None], ["https://example.org/missing", 0.5, None], [u, 0.9, None], [u + "2", 0.1, None]]
            )
            self.assertEqual([x.url for x in left], [u])
            self.assertEqual([x.source for x in right], ["tasks"])
            self.assertEqual(right[0].metadata, {"goal_similarity": 0.9})
            neural.boost(left, left)
            self.assertIsNone(left[0].metadata["gpu_logit"])
            self.assertIsNot(left[0], right[0])

    def test_malformed(self):
        with self.assertRaises(ValueError):
            neural.resolve_pair(Path("absent"), [["bad", 1, None]])
