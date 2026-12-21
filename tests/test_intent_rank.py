import unittest
from unittest.mock import patch

from katala_web_research import intent_rank as ir
from katala_web_research.models import SearchResult


def hit(name, score=1):
    return SearchResult(
        title=name,
        url="https://a/" + name,
        score=score,
        metadata={"engine_ranks": {name: 1}, "pool_rank": 1, "pool_input_score": score},
    )


class IntentTests(unittest.TestCase):
    def test_conflict(self):
        target = ir.split(ir.expand("ファイルを削除したい"))
        self.assertEqual(ir.vector(target, hit("remove"), "remove file")[18], 0)
        self.assertEqual(ir.vector(target, hit("create"), "create file")[18], 1)

    def test_dissent(self):
        rows = [hit(str(i)) for i in range(16)]
        self.assertEqual(ir.route(rows), 12)
        rows[0].score = 5
        self.assertEqual(ir.route(rows), 0)
        self.assertEqual(ir.route(rows[:1]), 0)
        rows[0].score = 2
        self.assertEqual(ir.route(rows), 6)
        rows[-1].score = -10
        self.assertEqual(ir.route(rows), 6)

    @patch.object(
        ir, "descriptions", return_value={"https://a/remove": "remove file", "https://a/create": "create file"}
    )
    def test_operating_on_same_object(self, _):
        hits = [hit("create"), hit("remove")]
        ir.rank("ファイルを削除したい", hits, None, "fixed8")
        self.assertEqual(hits[0].title, "remove")
        self.assertEqual(hits[0].metadata["gpu_limit"], 2)

    def test_short_aliases(self):
        for text, action in (("git rm file", "remove"), ("Docker LS container", "list"), ("Gitでrmを使う", "remove")):
            self.assertIn(action, ir.split(ir.expand(text))[1])
        self.assertFalse(ir.split(ir.expand("forms tools"))[1])
