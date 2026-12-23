import sqlite3
import unittest
from contextlib import closing

from katala_web_research import examples


class CorpusTests(unittest.TestCase):
    def test_glosses(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("create table pages(url, content)")
            db.executemany(
                "insert into pages values(?,?)",
                [
                    (examples.PREFIX + "a", "型推論（inference） move(移動)"),
                    (examples.PREFIX + "b", "move(転送)"),
                    ("https://other/", "外部(other)"),
                ],
            )
            self.assertEqual(examples.corpus_terms(db), {"inference": "型推論"})

    def test_facets(self):
        from katala_web_research import page_context

        self.assertIn("hof", examples.facets("高階関数の組み合わせ"))
        self.assertFalse(examples.facets("関数と定数を使う"))
        self.assertFalse(page_context.resource("コンテナで実行中のモデルを停止する"))
        self.assertFalse(page_context.resource("ファイルの部品表を確認"))
        self.assertTrue(page_context.resource("データ型のアラインメントを調べる").endswith("dtype.alignment.html"))

    def test_one_long_word_is_not_independent_evidence(self):
        from unittest.mock import patch

        term = "エラーハンドリング"
        rows = [(examples.PREFIX + "error.html", term, term)]
        postings = {w: [(0, 2.4)] for w in examples.words(term + " リカバリー")}
        with patch.object(examples, "index", return_value=(rows, postings)):
            self.assertFalse(examples.find(None, term + "について知りたい"))
            self.assertTrue(examples.find(None, term + "とリカバリーについて知りたい"))
