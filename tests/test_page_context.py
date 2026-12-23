import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from katala_web_research import intent_client
from katala_web_research import page_context as pc


class ContextTest(unittest.TestCase):
    def test_compact(self):
        self.assertTrue(intent_client.unnamed("多項式の格子上での評価"))
        self.assertFalse(intent_client.unnamed("朝ご飯の評価"))

    def test_specific(self):
        self.assertEqual(pc.command("デスクトップのクラスタを初期状態に戻す"), "")
        self.assertEqual(pc.command("モデルのコンテキストの詳細を調べたい"), "model/context/inspect")
        self.assertEqual(pc.command("デスクトップのクラスタの状態を知りたい"), "desktop/kubernetes/status")
        self.assertEqual(pc.command("デスクトップのログを削除する"), "")
        self.assertEqual(pc.command("デスクトップの管理画面から状態を確認する"), "")

    def test_parent(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "db"
            db = sqlite3.connect(p)
            with db:
                db.execute("create table pages(url,title,content)")
                db.executemany(
                    "insert into pages values (?,?,?)",
                    [
                        (pc.KERNEL + "a/index.html", "Audio", "audio"),
                        (pc.KERNEL + "a/b.html", "buffer", "basic buffer operations for the generic device"),
                    ],
                )
            db.close()
            with patch.dict(os.environ, KWR_PAGE_CONTEXT="1"):
                self.assertEqual(pc.find(p, "音声ドライバのバッファを調べる")[0].title, "buffer")
            with patch.dict(os.environ, KWR_PAGE_CONTEXT="0"):
                self.assertEqual(pc.find(p, "音声ドライバのバッファを調べる"), [])

    def test_specificity(self):
        from katala_web_research.models import SearchResult

        hits = [
            SearchResult("parent", pc.CLI + "desktop/disable/"),
            SearchResult("child", pc.CLI + "desktop/disable/model-runner/"),
        ]
        pc.refine("モデルを無効化したい", hits)
        self.assertEqual(hits[0].title, "child")
        self.assertEqual([h.rank for h in hits], [1, 2])
