import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from katala_web_research import purpose_rank as rank
from katala_web_research import routing, title_index
from katala_web_research.archive import Archive
from katala_web_research.japanese import headings


class PurposeTest(unittest.TestCase):
    def test_rust(self):
        q = rank.rust_intent("Rustで複数回の書き込みをまとめて出力したい")
        self.assertGreater(
            rank.rust_score(q, "/std/io/struct.BufWriter.html"), rank.rust_score(q, "/std/fs/fn.write.html")
        )
        self.assertGreater(rank.rust_score(rank.rust_intent("値を返す関数"), "/std/fs/fn.read.html"), 0)

    def test_indirect(self):
        self.assertEqual(rank.indirect("cargo", "公開した版が新たに選ばれないようにしたい"), routing.CARGO + "yank")
        for q in (
            "公開した版を取り下げず新規利用だけ防ぎたい",
            "公開した版を取り下げない",
            "ブランチを削除しないで一覧にしたい",
        ):
            self.assertFalse(rank.indirect("cargo", q))
        self.assertFalse(rank.indirect("git", "作業ツリーを削除しないで一覧にしたい"))

    def test_snapshot(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "katala.db"
            with closing(sqlite3.connect(p)) as db:
                db.execute("CREATE TABLE pages(url TEXT PRIMARY KEY,title TEXT,content TEXT)")
                db.execute(
                    "INSERT INTO pages VALUES('https://git-scm.com/docs/git-branch','git branch ブランチ','test')"
                )
                db.commit()
            title_index.build(p, p.with_name("katala.db.titles"))
            with closing(Archive(p, read_only=True)) as archive:
                self.assertTrue(title_index.lookup(archive, routing.GIT[:-4], {"branch"}))
                q = "Gitのブランチを一覧表示"
                self.assertEqual(
                    [h.url for h in headings(archive, q, indexed=True)],
                    [h.url for h in headings(archive, q, indexed=True, prepared=True)],
                )
            with closing(sqlite3.connect(p)) as db:
                db.execute("DELETE FROM pages")
                db.commit()
            with closing(Archive(p, read_only=True)) as archive:
                self.assertIsNone(title_index.lookup(archive, routing.GIT[:-4], {"branch"}))

    def test_closed_wal_and_failed_build(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "db"
            destination = p.with_name("db.titles")
            Archive(p).close()
            wal = Path(str(p) + "-wal")
            wal.write_bytes(b"pending")
            with self.assertRaises(ValueError):
                title_index.build(p, destination)
            self.assertFalse(destination.exists())
            wal.unlink()
            title_index.build(p, destination)
            with closing(Archive(p, read_only=True)) as archive:
                self.assertEqual(title_index.lookup(archive, "https://git-scm.com/docs/", {"branch"}), [])
            with self.assertRaises(FileExistsError):
                title_index.build(p, destination)

    def test_remove_local_dependency(self):
        self.assertEqual(
            rank.indirect("cargo", "Cargoで公開した版への依存関係を削除して、依存から外したい"),
            routing.CARGO + "remove",
        )
        self.assertNotEqual(rank.indirect("cargo", "Cargoで公開した版を依存から外したい"), routing.CARGO + "yank")
