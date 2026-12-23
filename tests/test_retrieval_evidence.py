import unittest

from katala_web_research import examples, page_context
from katala_web_research.models import SearchResult


class EvidenceTests(unittest.TestCase):
    def test_attribute_requires_subject(self):
        self.assertNotIn("attribute", examples.concepts("用途別に名前を付ける"))
        self.assertIn("attribute", examples.concepts("関数に付ける属性の用途"))

    def test_kind(self):
        self.assertEqual(examples.kind("所有権を移すコード例を確認する"), "lesson")
        self.assertEqual(examples.kind("型変換が許される言語仕様を確認する"), "reference")
        self.assertEqual(examples.kind("標準ライブラリで列挙型を返す関数"), "library")

    def test_array(self):
        def h(n, s=""):
            return SearchResult(n, "https://numpy.org/doc/stable/reference/generated/numpy." + n + ".html", s)

        candidates = [h("ndarray.max"), h("memmap.max")]
        page_context.refine("メモリマップ配列の最大値", candidates)
        self.assertEqual(candidates[0].title, "memmap.max")
        candidates = [h("max"), h("argmax")]
        page_context.refine("配列の最大値の位置を求めたい", candidates)
        self.assertEqual(candidates[0].title, "argmax")
        candidates = [h("dot", "dot(a,b)"), h("sum", "sum(a, axis=None)")]
        page_context.refine("配列を指定した軸に沿って集計する", candidates)
        self.assertEqual(candidates[0].title, "sum")

    def test_context(self):
        self.assertLess(page_context.support({"line", "tty"}, {"tty"}, {"line"}, "body"), 1.6)
        self.assertGreaterEqual(page_context.support({"line", "tty"}, {"tty"}, {"line"}, "full"), 1.6)
        self.assertEqual(page_context.support({"line"}, set(), {"line"}, "full"), 0)

    def test_gui(self):
        self.assertFalse(page_context.command("デスクトップのログを画面上で見る"))
        self.assertFalse(page_context.command("デスクトップのログを消去"))

    def test_implicit_language_concepts(self):
        self.assertFalse(examples.concepts("エラー型を確認する"))
        self.assertFalse(examples.concepts("ブラウザの通知でエラーを知らせる"))
        self.assertIn("visibility", examples.concepts("モジュールをどこまで公開するか決めたい"))
