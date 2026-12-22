import runpy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from katala_web_research import dispatch, diverse
from katala_web_research.archive import Archive
from katala_web_research.models import PageSnapshot, SearchResult


class DispatchTests(unittest.TestCase):
    def test_extra_candidates(self):
        pool = [
            SearchResult(title="", url=str(i), score=10 - i / 10, metadata={"engine_ranks": {"x": i + 1}})
            for i in range(64)
        ]
        pool[-1].metadata["operation_bonus"] = 12
        picked = dispatch.contenders(pool, 10)
        self.assertEqual(picked[:5], diverse.contenders(pool, 5))
        self.assertIn(pool[-1], picked)
        self.assertEqual(len({h.url for h in picked}), 10)

    def test_scoped(self):
        with TemporaryDirectory() as tmp:
            db = Archive(Path(tmp) / "db")
            try:
                u = "https://doc.rust-lang.org/std/cmp/trait.PartialOrd.html"
                db.upsert_page(PageSnapshot(u, "partial order", "text", "official", "now"))
                self.assertEqual([h.url for h in dispatch.expand(db, "rust", "比較できない値")], [u])
                self.assertFalse(dispatch.expand(db, "numpy", "比較できない値"))
                self.assertFalse(dispatch.expand(db, "rust", "全順序"))
            finally:
                db.close()

    def test_blind(self):
        api = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/p9/blind_eval.py"))
        labels = [dict(id="test", query="q", gold=["https://a.org/x", "https://a.org/y"])]
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "blind"
            sha = api["freeze"](labels, out)
            self.assertNotIn("gold", (out / "inputs.json").read_text())
            pred = [dict(id="test", urls=["https://a.org/x/detail", "https://a.org/y#example"])]
            self.assertEqual(api["score"](labels, pred, sha), [dict(id="test", primary=0, accepted=2)])
            labels[0]["gold"].reverse()
            with self.assertRaises(ValueError):
                api["score"](labels, pred, sha)
