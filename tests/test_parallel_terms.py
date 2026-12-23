import unittest

from katala_web_research import examples, page_context


class ContextTests(unittest.TestCase):
    def test_exclusions(self):
        for query in (
            "多次元配列を文字列化しないで保存したい",
            "多次元配列を文字列に変換せず保存",
            "コンテナで稼働中のモデルを一覧表示せず停止したい",
            "データ型のアラインメントではなくサイズを知りたい",
        ):
            with self.subTest(query=query):
                self.assertFalse(page_context.resource(query))
        self.assertFalse(examples.facets("手続きマクロを定義せず利用したい"))
        self.assertTrue(page_context.resource("多次元配列を文字列化したい"))
        self.assertTrue(examples.facets("手続きマクロを定義したい"))
        self.assertFalse(page_context.resource("コンテナで稼働中のモデルを更新したい"))

    def test_alignment(self):
        from katala_web_research.parallel_terms import align, lexicon

        en = "<main><p>borrowing rules</p><pre><p>ignore</p></pre></main>"
        ja = "<main><p>借用の説明</p></main>"
        pairs = list(align(en, ja))
        self.assertEqual(len(pairs), 1)
        self.assertIn("借用", lexicon(pairs * 3)["borrowing"])
        self.assertFalse(list(align(en, ja.replace("借用", "<code>id</code>借用"))))
        self.assertFalse(list(align(en, ja.replace("</main>", "<p>挿入</p></main>"))))

    def test_excluded_resource_from_another_channel(self):
        from katala_web_research.models import SearchResult

        bad = SearchResult("alignment", page_context.ARRAY_DOCS + "dtype.alignment.html", "")
        good = SearchResult("size", page_context.ARRAY_DOCS + "dtype.itemsize.html", "")
        hits = page_context.exclude_rejected("データ型のアラインメントではなく格納サイズを確認", [bad, good])
        self.assertEqual(hits, [good])
        self.assertEqual(good.rank, 1)
        self.assertTrue(page_context.resource("ワーカーへコピーせず所有権を渡す").endswith("Transferable_objects"))
