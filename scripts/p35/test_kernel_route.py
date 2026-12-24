import unittest

from routing import include_kernel


class KernelRouteTests(unittest.TestCase):
    def test_retains_routes(self):
        routes = [("doc.rust-lang.org", 0.0), ("numpy.org", 1.0)]
        goal = "読み手を止めずに連結リストを更新したい"
        self.assertEqual(include_kernel(routes, goal), routes)
        self.assertEqual(include_kernel(routes[:1], goal), [routes[0], ("docs.kernel.org", 2.0)])
        for text in ["Mutexで排他制御してリストを更新", "Rustで" + goal, "排他制御して更新する"]:
            self.assertEqual(include_kernel([], text), [])

    def test_japanese_boundary(self):
        self.assertTrue(include_kernel([], "RCUで読み手を保護"))
        self.assertTrue(include_kernel([], "archのRCUを検査"))
        self.assertFalse(include_kernel([], "ArcでRCUを実装"))

    def test_passage_capacity(self):
        from pipeline import Pipeline
        import numpy as np
        from unittest.mock import Mock

        p = Pipeline.__new__(Pipeline)
        p.screen = Mock()
        p.passage_tokens = [[i] for i in range(11)]
        p.screen.batch.return_value = np.zeros((8, 96), dtype=np.int32)
        p.screen.inference.return_value = np.arange(8)
        ranks = p.score_passages("例", list(range(11)))
        self.assertEqual(len(p.screen.batch.call_args.args[1][0]), 8)
        self.assertEqual(set(ranks), set(range(8)))


if __name__ == "__main__":
    unittest.main()
