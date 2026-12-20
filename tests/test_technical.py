import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from katala_web_research.japanese import expand, profile
from katala_web_research.technical import terms


class TechnicalTests(unittest.TestCase):
    def test_scope_and_qualifiers(self):
        self.assertEqual(terms("git", "改名前の履歴"), ["log", "follow"])
        self.assertEqual(terms("python", "改名前の履歴"), [])
        self.assertEqual(terms("git", "変更履歴"), [])
        self.assertIn("strict", terms("python", "長さが異なるときのＺＩＰ"))

    def test_variants(self):
        query = "Pythonで文字列を右から区切る"
        with patch.dict(os.environ, KWR_TRANSLATE="1"):
            self.assertEqual(expand(query)[0], query)
            self.assertIn("rsplit", expand(query)[-1])
            self.assertEqual(profile(query)[2][0], "stdtypes")
        with patch.dict(os.environ, KWR_TRANSLATE="0"):
            self.assertNotIn("rsplit", expand(query)[-1])
        self.assertEqual(expand("git status"), ["git status"])

    def test_wrong_page_order_or_width(self):
        try:
            import numpy as np

            from katala_web_research import dense, hybrid
        except ImportError:
            self.skipTest("requires optional encoder dependencies")
        with (
            TemporaryDirectory() as tmp,
            patch.object(dense, "Encoder"),
            patch.dict(os.environ, KWR_PAGE_MODEL_DIR=tmp),
        ):
            small = Path(tmp) / "small"
            small.mkdir()
            np.savez(small / "index.npz", urls=["a", "b"], vectors=np.zeros((2, 384)))
            for urls, width in [(["b", "a"], 768), (["a", "b"], 384)]:
                np.savez(Path(tmp) / "index.npz", urls=urls, vectors=np.zeros((2, width)))
                with self.assertRaisesRegex(ValueError, "page vector"):
                    hybrid.Index(small)
