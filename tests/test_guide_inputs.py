import importlib.util
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "scripts/p35"


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Requires the offline document builder")
class GuideInputsTests(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import guide_inputs

        self.lib = guide_inputs

    def test_later_source_sections_survive_trimming(self):
        sample = "start " + "a " * 400 + "b " * 400 + "c " * 400 + "end"
        actual = self.lib.excerpt(sample)
        self.assertTrue(actual.startswith("start"))
        self.assertIn("b b b", actual)
        self.assertIn("c c c", actual)
        self.assertLessEqual(len(actual), 1000)
        self.assertEqual(self.lib.excerpt("  summary   x    "), "summary x")

    def test_recipe_lock_prevents_prompt_and_model_mixups(self):
        with TemporaryDirectory() as root:
            d = Path(root)
            self.lib.protect(d, "numpy", "m1", "sig")
            self.lib.protect(d, "numpy", "m1", "sig")
            self.assertRaises(ValueError, self.lib.protect, d, "numpy", "m2", "sig")
            self.assertRaises(ValueError, self.lib.protect, d, "numpy", "m1", "other")
            (d / "rust.jsonl").write_text("unrelated")
            self.assertRaises(FileExistsError, self.lib.protect, d, "rust", "m1", "sig")
            self.assertEqual((d / "rust.jsonl").read_text(), "unrelated")
