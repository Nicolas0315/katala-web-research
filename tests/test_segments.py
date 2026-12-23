import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "scripts/p35"


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Requires local index builder")
class SegmentTests(unittest.TestCase):
    def test_body_evidence_has_source_offsets(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from segments import excerpts
        body = (
            "## Overview\n"
            + "An overview of the project. " * 8
            + "\n## Checking a queue\nLook at **pending** jobs and inspect the wait time."
        )
        spans = list(excerpts(body))
        self.assertEqual(len(spans), 2)
        lo, hi, text = spans[-1]
        self.assertIn("pending", text)
        self.assertIn("**pending**", body[lo:hi])
        self.assertNotIn("**", text)

    def test_missing_text_and_misaligned_generated_pages(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from segments import excerpts, localized
        self.assertEqual(list(excerpts("  \n")), [])
        with self.assertRaises(ValueError):
            localized(
                [{"url": "https://numpy.org/b"}], [[{"url": "https://numpy.org/x", "intents": ["test"], "stamp": "x"}]]
            )

    def test_maxima_belong_to_the_right_document_and_request(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from segments import collapse
        a = np.array([[0.4, 0.3, 0.1, 0.9], [0.2, 0.7, 0.8, 0.5]], np.float32)
        layout = np.array([0, 2, 3])
        self.assertTrue(np.allclose(collapse(a, layout), [[0.4, 0.1, 0.9], [0.7, 0.8, 0.5]]))
        self.assertTrue(np.array_equal(collapse(a, layout)[1], collapse(a[1:], layout)[0]))
        with self.assertRaises(ValueError):
            collapse(a, np.array([1, 4, 3]))

    def test_proposals_equal_stable_sort_at_ties(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from ranking import best, proposals
        rng = np.random.default_rng(120)
        for size in (5, 48, 60, 128, 129, 512, 6400):
            for scores in (np.zeros(size), rng.normal(size=size), rng.integers(0, 6, size).astype(np.float32)):
                for limit in (48, 128):
                    self.assertEqual(sorted(proposals(scores, limit)), sorted(best(scores, limit)))
