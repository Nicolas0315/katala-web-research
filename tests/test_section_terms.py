import unittest

from katala_web_research.section_terms import tokens


class SectionTests(unittest.TestCase):
    def test_bilingual(self):
        self.assertTrue({"queues", "queue", "文字", "文字列", "配列"} <= tokens("Queues 文字列の配列"))

    def test_distinct_terms(self):
        self.assertEqual(tokens("位置 位置"), {"位置"})

    def test_boundary(self):
        self.assertNotIn("文字", tokens("文 字"))

    def test_rebuilt_catalog(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from katala_web_research.section_terms import catalog

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "chunks.sqlite"
            for names in (["b"], ["a", "b"]):
                replacement = path.with_suffix(".tmp")
                with closing(sqlite3.connect(replacement)) as db, db:
                    db.execute("CREATE TABLE docs (id INTEGER PRIMARY KEY, url, title)")
                    db.executemany("INSERT INTO docs VALUES(?,?,?)", [(i, u, u) for i, u in enumerate(names)])
                replacement.replace(path)
                self.assertEqual([u for u, _ in catalog(path)], names)
