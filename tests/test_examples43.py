import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


class ExamplesTest(unittest.TestCase):
    def test_examples_and_abstention(self):
        from katala_web_research.examples import PREFIX, find

        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "a.db"
            with closing(sqlite3.connect(str(p) + ".examples")) as db:
                db.execute("create table pages(url,title,content)")
                db.executemany(
                    "insert into pages values(?,?,?)",
                    [
                        (PREFIX + "hello.html", "マクロ", "独自マクロの定義と呼び出しの例です。" * 6),
                        (PREFIX + "test.html", "テスト", "単体テストの記述方法です。" * 10),
                    ],
                )
                db.commit()
                self.assertFalse(find(p, "庭に植える花の種類を調べたい"))
                self.assertEqual(find(p, "独自のマクロを定義する例を調べたい")[0].url, PREFIX + "hello.html")
                self.assertFalse(find(p, "カーネルのマクロを定義する例を調べたい"))
                db.execute("delete from pages")
                db.commit()
                self.assertFalse(find(p, "独自のマクロを定義する例を調べたい"))

    def test_regression(self):
        import runpy

        compare = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/check-search-regression.py"))[
            "compare"
        ]
        before = {"a": ({"x"}, 1), "b": ({"y"}, 0)}
        after = {"a": ({"x"}, 2), "b": ({"y"}, 1)}
        self.assertEqual(compare(before, after)["hit@1"]["lost"], ["a"])
        self.assertEqual(compare(before, after)["hit@5"]["after"], 2)
        with self.assertRaises(ValueError):
            compare(before, {"a": ({"z"}, 1)})

    def test_bilingual_headings(self):
        from katala_web_research.examples import PREFIX, find

        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "a.db"
            with closing(sqlite3.connect(str(p) + ".examples")) as db:
                db.execute("create table pages(url,title,content)")
                db.execute(
                    "insert into pages values(?,?,?)",
                    (PREFIX + "process/pipe.html", "Pipe", "Connect stdout to another process."),
                )
                db.commit()
                self.assertEqual(find(p, "子プロセスのパイプの利用例を探す")[0].title, "Pipe")
                self.assertFalse(find(p, "水道のパイプを交換したい"))
