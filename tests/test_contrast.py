import unittest

from katala_web_research import contrast
from katala_web_research.models import SearchResult


class PreferenceTest(unittest.TestCase):
    def test_constraint(self):
        q = contrast.query_features("配列の最後の要素だけ取得したい")
        h = SearchResult(title="First element", url="https://example.org/array/first", metadata={"engine_ranks": {}})
        x = contrast.features(q, h, "Return first element")
        self.assertEqual(x[8], 1)
        self.assertEqual(len(x), len(contrast.WEIGHTS))
        self.assertEqual(contrast.features(q, h, "Return last element")[8], 0)

    def test_target_verb(self):
        objects, actions, limits, *_ = contrast.query_features("ローカルのファイルを削除")
        self.assertIn("file", objects)
        self.assertIn("remove", actions)
        self.assertIn("local", limits)

    def test_routing(self):
        def h(i):
            return SearchResult(url="https://example.org/a", title="file", score=i, metadata={"engine_ranks": {}})

        self.assertEqual(contrast.apply("ファイル", [h(2) for _ in range(10)], {}), 8)
        self.assertEqual(contrast.apply("ファイル", [h(200), h(1)], {}), 0)
