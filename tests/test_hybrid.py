import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from katala_web_research import hybrid, rustxng
from katala_web_research.archive import Archive
from katala_web_research.japanese import profile
from katala_web_research.models import PageSnapshot, SearchResult


class HybridTests(unittest.TestCase):
    def test_product_scope(self):
        self.assertIn("flat", profile("JavaScriptで配列を平坦化")[2])
        self.assertNotIn("flat", profile("NumPyで配列を平坦化")[2])
        self.assertIn("closest", profile("ブラウザで最も近い祖先を探す")[2])

    @patch.object(rustxng, "fetch", return_value=[])
    @patch.dict(os.environ, KWR_E5_DIR="absent")
    def test_unavailable_model(self, fetch):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.db"
            url = "https://git-scm.com/docs/git-add"
            with rustxng.closing(Archive(path)) as db:
                db.upsert_page(PageSnapshot(url, "git-add", "example", "test", "2026"))
            with patch.object(hybrid, "load", side_effect=ValueError()):
                result = rustxng.search("Git add", 1, path)
            self.assertEqual(result["results"][0]["url"], url)
            self.assertEqual(result["warnings"], ["Semantic index unavailable"])
            self.assertFalse(result["external_attempted"])

    def test_vector_rerank(self):
        idx = object.__new__(hybrid.Index)
        idx.weights = [0.0] * 31
        idx.weights[3] = 1
        urls = ["https://docs.python.org/3/library/" + s + ".html" for s in ["math", "sys"]]
        hits = rustxng.fuse([[SearchResult(url=u, title=u, source="semantic") for u in urls]], [])
        idx.rank("Pythonの資料", hits, [], {urls[1]: 0.9, urls[0]: 0.7})
        self.assertEqual([h.url for h in hits], urls[::-1])
        self.assertEqual([h.rank for h in hits], [1, 2])

    def test_rare_symbol_is_scoped(self):
        from katala_web_research.symbols import find

        with tempfile.TemporaryDirectory() as d, rustxng.closing(Archive(Path(d) / "test.db")) as db:
            for host in ("kubernetes.io", "example.org"):
                db.upsert_page(
                    PageSnapshot("https://" + host + "/doc", "Guide", "sample OwnerReferences", "test", "2026")
                )
            hits = find(db, "KubernetesのownerReferencesとは")
            self.assertEqual([h.url for h in hits], ["https://kubernetes.io/doc"])
        self.assertIn("configparser", profile("PythonのINIファイル")[2])
