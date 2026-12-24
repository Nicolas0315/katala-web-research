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


if __name__ == "__main__":
    unittest.main()
