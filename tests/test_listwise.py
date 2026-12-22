import json
import runpy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from katala_web_research import listwise, operations
from katala_web_research.models import SearchResult


class ListwiseTest(unittest.TestCase):
    def test_selection(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "screened.json").write_text("{}")
            (d / "listwise.json").write_text(json.dumps([[1] + [0] * 29, [-1] + [0] * 47]))
            hits = [
                SearchResult(url=f"https://e/{i}", title="a", score=i, metadata={"engine_ranks": {}}) for i in range(70)
            ]
            listwise.rank("処理したい", hits, "https://e/", d, {})
            self.assertEqual([h.url for h in hits[:64]], [f"https://e/{i}" for i in range(6, 70)])
            self.assertNotIn("cpu_rank", hits[64].metadata)
            operations.apply("取得したい", hits)
            self.assertTrue(all("pool_rank" in h.metadata for h in hits[:64]))

    def test_trace_both_modes(self):
        from katala_web_research import rustxng

        trace = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/p9/trace_routes.py"))["trace"]
        with TemporaryDirectory() as tmp, trace(rustxng) as records:
            d = Path(tmp)
            (d / "purpose.json").write_text("[]")
            rustxng.intent_rank.rank("表示", [], d, "intent")
            self.assertIn("cpu_rank", records)
            records.clear()
            (d / "screened.json").write_text("{}")
            (d / "listwise.json").write_text(json.dumps([[0] * 30, [0] * 48]))
            rustxng.listwise.rank("表示", [], "https://e/", d, {})
            self.assertIn("cpu_rank", records)

    def test_constraints(self):
        compatible = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/p9/check_goals.py"))[
            "compatible"
        ]
        self.assertFalse(compatible("末尾を取得したい", "first entry"))
        self.assertFalse(compatible("取得したい", "recursive lookup"))
        self.assertFalse(compatible("100件を取得したい", "list 10 items"))
        self.assertTrue(compatible("降順にしたい", "descending order"))

    def test_joint_evidence(self):
        self.assertGreater(listwise.alignment(1, 1, 0, 0), listwise.alignment(0, 1, 0, 0))
        self.assertLess(listwise.alignment(1, 0, 1, 0), 0)
        self.assertLess(listwise.alignment(1, 1, 0, 1), listwise.alignment(1, 1, 0, 0))
