import unittest
from pathlib import Path
from unittest.mock import patch

from katala_web_research import intent_rank, neural
from katala_web_research.models import SearchResult


class GoalTests(unittest.TestCase):
    def test_limit(self):
        import json

        rows = [["https://example.org/doc", 0.9, None]] * 32
        with patch("socket.socket") as m:
            reader = m.return_value.__enter__.return_value.makefile.return_value.__enter__.return_value
            reader.readline.return_value = json.dumps(rows)
            self.assertEqual(neural.fetch("/unused", "q", "https://example.org/", "goals"), rows)
            with self.assertRaises(ValueError):
                neural.fetch("/unused", "q", "https://example.org/", "noce")
            with self.assertRaises(ValueError):
                neural.fetch("/unused", "q", "https://other.org/", "goals")

    def test_goal_vote(self):
        hits = [
            SearchResult(
                url=f"https://example.org/{i}",
                title="Title",
                metadata={"pool_rank": i + 1, "engine_ranks": r, "pool_input_score": 1},
            )
            for i, r in enumerate([{}, {"goals": 1}])
        ]
        with patch.object(intent_rank, "descriptions", return_value={}):
            intent_rank.rank("文書", hits, Path("."), "goals")
        self.assertTrue(hits[0].url.endswith("/1"))
