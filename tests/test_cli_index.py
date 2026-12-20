import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from katala_web_research.archive import Archive
from katala_web_research.cli_index import build, find
from katala_web_research.models import PageSnapshot


class CommandIndexTests(unittest.TestCase):
    def test_index_and_stale_link(self):
        with tempfile.TemporaryDirectory() as d, closing(Archive(Path(d) / "db")) as db:
            root = Path(d)
            rows = {
                "https://git-scm.com/docs/git-log": "NAME\ngit-log - Show commit logs\nSYNOPSIS\ngit log",
                "https://doc.rust-lang.org/cargo/commands/cargo-yank.html": "cargo-yank(1) NAME cargo-yank — Remove a pushed crate from the index SYNOPSIS",
                "https://docs.docker.com/reference/cli/docker/network/connect/": "command: docker network connect\nshort: |-\n    Connect a container to a network\nlong: foo",
                "https://example.org/docs/git-log": "NAME\ngit-log - Not official\nSYNOPSIS",
            }
            for u, body in rows.items():
                db.upsert_page(PageSnapshot(u, "Title", body, "test", "2026"))
            self.assertEqual(find(db, "git log", root), [])
            self.assertEqual(build(db, root), 3)
            for q, url in zip(
                ["Gitで作者の履歴を検索", "Cargoでバージョンを撤回", "Dockerで別のネットワークに接続"], rows
            ):
                hit = find(db, q, root)[0]
                self.assertEqual(hit.url, url)
                self.assertNotIn("SYNOPSIS", hit.snippet)
                self.assertGreater(hit.metadata["cli_score"], 0)
            self.assertEqual(find(db, "Pythonのlog", root), [])
            db.conn.execute("DELETE FROM pages")
            self.assertEqual(find(db, "git log", root), [])
