import sqlite3
import unittest

from katala_web_research import examples, intent_client
from katala_web_research.models import SearchResult


class UnionTest(unittest.TestCase):
    def test_union(self):
        hits = [SearchResult(url=str(i), title="chapter", snippet="") for i in range(8)]
        found = examples.merge(hits[:5], hits[2:])
        self.assertEqual([x.rank for x in found], [1, 2, 3, 4, 5])
        self.assertEqual(len(set(x.url for x in found)), 5)
        self.assertEqual(examples.merge(hits[:5], hits[5:])[-1].url, "6")

    def test_pairs(self):
        db = sqlite3.connect(":memory:")
        try:
            self.assertEqual(examples.bilingual(db), {})
            db.execute("create table rust_titles(url,en,ja)")
            db.execute("insert into rust_titles values('a','Names','名前')")
            self.assertEqual(examples.bilingual(db), {"names": "名前"})
        finally:
            db.close()

    def test_non_language_syntax(self):
        for query in ("スタイルシートの構文を調べる", "分散ロックの規則を確認する", "書式指定の文法を調べる"):
            self.assertEqual(examples.find(None, query), [])

    def test_scope(self):
        self.assertTrue(intent_client.out_of_scope("仮想環境に導入する"))
        self.assertFalse(intent_client.out_of_scope("コンテナの仮想環境に導入する"))
