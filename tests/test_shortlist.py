import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from katala_web_research import shortlist
from katala_web_research.models import SearchResult


class ShortlistTests(unittest.TestCase):
    def test_scope_and_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "purpose.json").write_text(
                json.dumps([["https://good/a", "Export history"], ["https://bad/a", "Export history"]])
            )
            shortlist.build(d)
            archive = Mock()
            archive.conn.execute.return_value.fetchone.return_value = ("A", "Export history")
            hits = shortlist.retrieve(archive, d, "履歴を書き出す", "https://good/")
            self.assertEqual([h.url for h in hits], ["https://good/a"])
            archive.conn.execute.return_value.fetchone.return_value = None
            self.assertFalse(shortlist.retrieve(archive, d, "履歴を書き出す", "https://good/"))

    def test_reserved_slots_and_gate(self):
        hits = [
            SearchResult(title="x", url=f"https://a/{i}", score=1, metadata={"engine_ranks": {"semantic": i + 1}})
            for i in range(90)
        ]
        rare = hits[-1]
        rare.metadata["engine_ranks"] = {"ruri": 1}
        self.assertTrue(shortlist.select(hits, [], "https://a/"))
        self.assertIn(rare, hits[:64])
        self.assertEqual(sum("pool_rank" in h.metadata for h in hits), 64)
        hits[0].score = 100
        self.assertFalse(shortlist.select(hits, [], "https://a/"))
        self.assertFalse(shortlist.select([], [], "https://a/"))
