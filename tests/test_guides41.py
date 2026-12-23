import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/p35"))


class GuideTests(unittest.TestCase):
    def test_local_book(self):
        from katala_web_research.book_search import chapters, find

        with tempfile.TemporaryDirectory() as d:
            import sqlite3

            db = Path(d) / "a.db"
            with sqlite3.connect(db) as conn:
                conn.execute("CREATE TABLE pages(url,title,content)")
                for u in (
                    "https://doc.rust-jp.rs/book-ja/ch01-00-ownership.html",
                    "https://doc.rust-jp.rs.invalid/book-ja/ch01-00-ownership.html",
                    "https://doc.rust-lang.org/book/ch02-00-ownership.html",
                ):
                    conn.execute(
                        "INSERT INTO pages VALUES(?,?,?)", (u, "所有権", "所有権の基本を学ぶための例です。" * 15)
                    )
            conn.close()
            self.assertEqual(len(chapters(db)), 2)
            hits = find(db, "所有権の基本を例で学びたい")
            self.assertTrue(hits[0].url.startswith("https://doc.rust-jp.rs/"))
            self.assertFalse(find(db, "本棚を整理したい"))

    def test_modules(self):
        from coverage_rules import module, support
        from operation_keys import key

        self.assertEqual(module("子プロセスを起動して終了を待ちたい"), "process")
        self.assertFalse(module("画像を加工したい"))
        self.assertEqual(key("他言語で定義された外部関数を宣言する", "doc.rust-lang.org"), "keyword.extern")
        self.assertGreater(
            support("ウェブに通信要求を送る", "https://developer.mozilla.org/ja/docs/Web/API/Window/fetch"), 0
        )

    def test_timing(self):
        from katala_web_research.rustxng import search

        with patch.dict("os.environ", {"KWR_FUSED": "intent36", "KWR_TIMINGS": "1"}):
            data = search("夕飯の献立を考えたい", 1, Path("unused"))
            self.assertFalse(data["results"])
            self.assertIn("total_search", data["timing_ms"])

    def test_generic_time_and_off_switch(self):
        from katala_web_research.rustxng import search

        with (
            patch("katala_web_research.rustxng.fetch", return_value=[]),
            patch.dict("os.environ", {"KWR_TIMINGS": "1", "KWR_FUSED": "intent36"}) as env,
        ):
            data = search("generic subject", 1, None)
            self.assertIn("fallback", data["timing_ms"])
            env["KWR_TIMINGS"] = "0"
            self.assertNotIn("timing_ms", search("generic subject", 1, None))

    def test_action_scope(self):
        from coverage_rules import action, support, targets

        self.assertFalse(
            support("クリックを発生させる", "https://developer.mozilla.org/en-US/docs/Web/API/HTMLElement/click_event")
        )

        self.assertIsNone(action("カタログを削除せず一覧表示"))
        self.assertIsNone(action("クリックを監視する"))
        host, suffix = action("文字列を解析して文書に変換する")
        self.assertEqual(host, "developer.mozilla.org")
        self.assertEqual(
            targets([{"url": "https://developer.mozilla.org/en-US/docs/Web/API/DOMParser/parseFromString/"}], host)[
                suffix
            ],
            [0],
        )
        self.assertFalse(targets([], "other"))

    def test_module_conflicts(self):
        from coverage_rules import module

        self.assertFalse(module("スレッドの呼び出し履歴と可変長の配列"))
        self.assertFalse(module("ブラウザで可変長配列を扱う"))
        self.assertEqual(module("不変参照から内部を変更する"), "cell")

    def test_active_writer(self):
        import sqlite3
        from contextlib import closing

        from katala_web_research.book_search import chapters

        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "index.db"
            with closing(sqlite3.connect(db)) as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("CREATE TABLE pages(url,title,content)")
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                self.assertFalse(chapters(db))
                conn.execute(
                    "INSERT INTO pages VALUES(?,?,?)",
                    ("https://doc.rust-lang.org/book/ch01-00-ownership.html", "所有権", "例" * 101),
                )
                conn.commit()
                self.assertEqual(len(chapters(db)), 1)
                conn.execute("DELETE FROM pages")
                conn.commit()
                self.assertFalse(chapters(db))

    def test_scope_before_guides(self):
        from katala_web_research.rustxng import search

        with (
            patch.dict("os.environ", {"KWR_FUSED": "intent36"}),
            patch("katala_web_research.book_search.find", return_value=[]) as find,
        ):
            self.assertFalse(search("図書館の本の所有権について学びたい", 1, Path("unused"))["results"])
            find.assert_not_called()
