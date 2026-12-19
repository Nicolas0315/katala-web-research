import io
import json
import tempfile
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import patch

from katala_web_research import rustxng as rx
from katala_web_research.models import PageSnapshot, SearchResult


class Integration(unittest.TestCase):
    def test_expand(self):
        self.assertEqual(rx.expand("Rust 所有権 借用"), ["Rust 所有権 借用", "Rust", "Rust ownership borrowing"])
        self.assertEqual(rx.expand("Git"), ["Git"])

    @patch.object(rx, "fetch")
    def test_local_and_fallback(self, fetch):
        hit = SearchResult(title="Git", url="https://example.org/git", source="rustxng")
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "archive.sqlite"
            with rx.closing(rx.Archive(db)) as archive:
                archive.upsert_page(PageSnapshot(hit.url, "Git", "git", "test", "2026"))
            fetch.return_value = [hit]
            result = rx.search("Git", 1, db, 2)
            self.assertFalse(result["external_attempted"])
            self.assertEqual(len(result["results"]), 1)
            self.assertEqual(result["results"][0]["metadata"]["source_count"], 2)
            fetch.side_effect = OSError()
            self.assertTrue(rx.search("Git", 1, db)["results"])
        fetch.side_effect = None
        fetch.return_value = []
        self.assertFalse(rx.search("Git", 1, None)["external_attempted"])
        self.assertTrue(rx.search("Git", 1, None, 2)["external_attempted"])
        fetch.assert_called_with(2, "Git", True)

    @patch.object(rx, "fetch", return_value=[])
    def test_stdio(self, fetch):
        messages = [
            {"method": "notifications/initialized"},
            {"id": 1, "method": "tools/list"},
            {"id": 2, "method": "tools/call", "params": {"name": "katala_search", "arguments": {"query": "Git"}}},
        ]
        out = io.StringIO()
        with patch("sys.stdin", io.StringIO("".join(json.dumps(x) + "\n" for x in messages))), patch("sys.stdout", out):
            rx.serve(1, None, None)
        listing, result = map(json.loads, out.getvalue().splitlines())
        self.assertEqual(listing["result"]["tools"][0]["name"], "katala_search")
        self.assertIn("content", result["result"])
        fetch.assert_called_once_with(1, "Git")

    @patch.object(rx, "fetch")
    def test_truncated_response_does_not_stop_stdio(self, fetch):
        fetch.side_effect = [IncompleteRead(b"partial"), IncompleteRead(b""), [], []]
        request = {"method": "tools/call", "params": {"name": "katala_search", "arguments": {"query": "Git"}}}
        stream = io.StringIO("".join(json.dumps(dict(request, id=i)) + "\n" for i in (1, 2)))
        out = io.StringIO()
        with patch("sys.stdin", stream), patch("sys.stdout", out):
            rx.serve(1, None, 2)
        first, second = [
            json.loads(json.loads(line)["result"]["content"][0]["text"]) for line in out.getvalue().splitlines()
        ]
        self.assertEqual(first["warnings"], ["Local RustXNG unavailable", "External lookup unavailable"])
        self.assertEqual(second["warnings"], [])
