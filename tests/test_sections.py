import unittest
from pathlib import Path
from unittest.mock import patch

from katala_web_research import cross, sections
from katala_web_research.models import SearchResult


class SectionTests(unittest.TestCase):
    def test_late_heading_and_flat_export(self):
        for heading in ["## Further reading", "読込方法 ¶", "OPTIONS"]:
            text = "a" * 130 + "\n" + heading + "\n" + "z" * 200
            self.assertEqual([text[a:b] for a, b in sections.split(text)][1], text[131:])
        flat = "x" * 3000
        self.assertEqual("".join(flat[a:b] for a, b in sections.split(flat)), flat)

    def test_bounded_sampling(self):
        text = "".join(f"## Section {i}\n" + "text " * 60 + "\n" for i in range(32))
        items = sections.split(text)
        self.assertEqual(len(items), 8)
        self.assertTrue(text[items[-1][0] :].startswith("## Section 31"))
        self.assertEqual(sections.split(""), [])

    @patch.object(cross, "load")
    def test_high_confidence_skips_model(self, load):
        hits = [
            SearchResult(title="git", url="https://git-scm.com/docs/git-" + key, score=score)
            for key, score in [("add", 11), ("log", 6)]
        ]
        cross.rerank("Git add", hits, Path("missing"))
        load.assert_not_called()
        self.assertEqual(hits[0].metadata["cross_decision"], "skip")

    def test_sentence_boundary_at_end(self):
        body = "z" * 1200 + "a" * 100 + "。"
        self.assertTrue(all(a < b for a, b in sections.split(body)))

    def test_best_passage_for_each_document(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires semantic dependencies")
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "index.npz"
            values = np.zeros((4, 384))
            values[:, 0] = [0.2, 0.9, 0.8, 1]
            urls = ["a", "b", "c"]
            np.savez(p, urls=urls, vectors=values, ids=[0, 0, 1, 2], starts=[0, 25, 0, 0], ends=[25, 50, 10, 10])
            index = sections.SectionIndex(p, urls)
            found = index.best(values[-1], 0, 2)
            self.assertEqual(list(found), ["a", "b"])
            self.assertEqual(found["a"][:2], (25, 50))
            with self.assertRaises(ValueError):
                sections.SectionIndex(p, urls[::-1])

    @patch.object(cross, "load")
    def test_margin_and_override(self, load):
        import os

        load.return_value.predict.return_value = [-1, 2]
        for gap, mode, run in [(1.24, "", True), (1.25, "", False), (2.0, "always", True)]:
            with self.subTest(gap=gap, mode=mode), patch.dict(os.environ, KWR_CROSS_MODE=mode):
                load.reset_mock()
                hits = [
                    SearchResult(title="git", url="https://git-scm.com/docs/git-" + key, score=score)
                    for key, score in [("add", gap), ("log", 0)]
                ]
                cross.rerank("Git add", hits, Path("missing"))
                self.assertEqual(load.called, run)
                self.assertEqual(any("cross_logit" in h.metadata for h in hits), run)

    @patch.object(cross, "load")
    def test_outside_leader_margin(self, load):
        load.return_value.predict.return_value = [3, -5]
        for score, winner in [(10, "add"), (10.75, "other")]:
            with self.subTest(score=score):
                load.reset_mock()
                hits = [
                    SearchResult(title="other", url="https://example.org/page", score=score),
                    SearchResult(title="add", url="https://git-scm.com/docs/git-add", score=9.5),
                    SearchResult(title="log", url="https://git-scm.com/docs/git-log", score=7),
                ]
                cross.rerank("Git add", hits, Path("missing"))
                self.assertEqual(hits[0].title, winner)
                self.assertEqual(load.called, winner == "add")
