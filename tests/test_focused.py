import unittest

from katala_web_research import focused
from katala_web_research.models import SearchResult


class FocusedTest(unittest.TestCase):
    def test_scope(self):
        h = SearchResult(url="https://docs.kernel.org/linux.html", title="Linux", rank=1)
        self.assertEqual(focused.scope("Linuxの設定", h), 0)
        h.url = "https://docs.python.org/linux.html"
        self.assertEqual(focused.scope("Pythonの設定", h), -1)

    def test_pair(self):
        q = focused.parse("ボリュームを削除したい")

        def score(path):
            return focused.boost(q, SearchResult(url="https://example.org/" + path, title="CLI", rank=1))

        self.assertGreater(score("volume/rm"), score("volume/ls"))
        self.assertEqual(score("container/rm"), 0)
        self.assertEqual(focused.parse("再起動")[1], {"restart"})

    def test_budget(self):
        self.assertEqual(focused.budget(12, 0.2), 5)
        self.assertEqual(focused.budget(6, 1), 0)
        self.assertEqual(focused.budget(2, 0.3), 2)

    def test_mixed_pairs(self):
        for q in ("Docker volumeを削除したい", "remove volume", "Docker ボリュームをRMしたい", "volume delete"):
            self.assertEqual(focused.parse(q), ({"volume"}, {"remove"}))
        self.assertEqual(focused.parse("volume2 format volume_id"), (set(), set()))
