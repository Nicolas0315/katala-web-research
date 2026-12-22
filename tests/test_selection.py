import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from katala_web_research import selection
from katala_web_research.models import SearchResult


def hit(i):
    return SearchResult(
        url=f"https://example.org/{i}",
        title="",
        rank=i,
        score=100 - i,
        metadata={"engine_ranks": {"tasks": i}, "cpu_rank": i, "selection_score": i},
    )


class SelectionTests(unittest.TestCase):
    def test_reserve(self):
        pool = [hit(i) for i in range(1, 65)]
        pool[-1].metadata["route_target"] = True
        pool[-2].metadata["phrase_score"] = 10
        extra = hit(90)
        extra.url = "https://doc.rust-lang.org/std/fs/fn.copy.html"
        selection.reserve([*pool, extra, extra], pool, selection.hints("Rustでファイルをコピー"))
        self.assertEqual(len({h.url for h in pool}), 64)
        self.assertIs(pool[-3], extra)
        self.assertEqual([h.rank for h in pool[-2:]], [63, 64])

    def test_cutoff(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "selection33.json"
            path.write_text(json.dumps([1.0] + [0.0] * (selection.WIDTH - 1)))
            rows = [hit(i) for i in range(1, 66)]
            selection.rerank("", rows, root)
            self.assertEqual([r.url.split("/")[-1] for r in rows[:5]], ["64", "63", "62", "61", "60"])
            self.assertEqual(rows[-1].rank, 65)
            self.assertEqual(rows[0].score, 99)
            rows[0].metadata["operation_target"] = True
            rows[-2].metadata["selection_score"] = 999
            selection.rerank("", rows, root)
            self.assertTrue(rows[0].metadata["operation_target"])
            path.write_text("[0]")
            with self.assertRaises(ValueError):
                selection.load(path, (0, 0, 0))

    def test_rust_hints(self):
        self.assertEqual(selection.hints("Linuxでファイルを取得"), [])
        self.assertIn("trait.", selection.hints("Rustで独自の型に演算を実装"))
