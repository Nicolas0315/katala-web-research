import json
import tempfile
import unittest
from pathlib import Path

from katala_web_research.purpose import Purpose, description, facets, question


class PurposeTests(unittest.TestCase):
    def test_translation(self):
        objects, actions, conditions = facets("最後の要素を削除したい")
        self.assertIn("element", objects)
        self.assertIn("remove", actions)
        self.assertIn("last", conditions)
        self.assertIn("削除する", question("Remove the last element of an array."))
        self.assertEqual(question("Overview"), "")
        self.assertIn("指定した値", question("このメソッドは、指定した値を返します。"))

    def test_strip_navigation_and_preserve_verbs(self):
        self.assertEqual(question(description("title", "std::io Copy item path")), "")
        self.assertNotIn("返する", question("値をそのまま返します。"))
        self.assertNotIn("Copy page", description("title", "Copy page Copy Some text"))

    def test_alignment_and_scope(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("optional semantic dependencies")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            urls = ["a", "b", "c"]
            text = ["保存する", "最後の要素を削除する", "最後の要素を削除する"]
            rows = [[u, t, question(t), facets(t)] for u, t in zip(urls, text, strict=True)]
            (root / "purpose.json").write_text(json.dumps(rows))
            np.save(root / "purpose.npy", np.zeros((3, 384), np.float32))
            with self.assertRaises(ValueError):
                Purpose(root, urls[::-1])
            index = Purpose(root, urls)
            scores = index.search("最後の要素を削除したい", np.zeros(384), 0, 2)
            self.assertNotIn("c", scores)
            self.assertGreater(scores["b"], scores["a"])
            (root / "purpose-weights.json").write_text("[1]")
            with self.assertRaises(ValueError):
                Purpose(root, urls)
