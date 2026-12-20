import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from katala_web_research import cross, rustxng
from katala_web_research.archive import Archive
from katala_web_research.models import PageSnapshot, SearchResult


class CrossTests(unittest.TestCase):
    @patch.object(cross, "load")
    def test_close_race_can_recover_sixth(self, load):
        hits = [SearchResult(url=f"https://git-scm.com/docs/git-{n}", title=str(n), score=1 - n / 10) for n in range(8)]
        load.return_value.predict.return_value = [-3.0] * 5 + [5.0, -2.0]
        cross.rerank("Gitの操作", hits, Path("test"))
        self.assertEqual(hits[0].title, "5")
        self.assertEqual(hits[0].metadata["cross_logit"], 5.0)
        self.assertEqual([h.rank for h in hits], list(range(1, 9)))
        self.assertNotIn("cross_logit", hits[-1].metadata)

    @patch.dict(os.environ, KWR_CROSS_DIR="missing", KWR_E5_DIR="model")
    @patch.object(rustxng, "fetch", return_value=[])
    @patch.object(rustxng.hybrid, "load")
    @patch.object(cross, "load", side_effect=ValueError())
    def test_optional_model_failure(self, broken, index, fetch):
        url = "https://git-scm.com/docs/git-log"
        hit = SearchResult(url=url, title="git log", rank=1, source="semantic")
        index.return_value.candidates.return_value = ([hit], {url: 0.95})
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "archive.db"
            with closing(Archive(path)) as db:
                db.upsert_page(PageSnapshot(url, "git log", "Show logs", "test", "2026"))
            result = rustxng.search("Git log", 1, path)
            self.assertEqual(result["results"][0]["url"], url)
            self.assertEqual(result["warnings"], ["Cross-encoder unavailable"])
            self.assertFalse(result["external_attempted"])
