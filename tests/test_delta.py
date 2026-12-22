import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from katala_web_research import api_intent, rank_delta
from katala_web_research.models import SearchResult


class DeltaTests(unittest.TestCase):
    def test_family(self):
        q = "JavaScriptで双方向接続を閉じたい"
        url = api_intent.ROOT + "WebSocket/"
        self.assertGreater(api_intent.bonus(q, url + "close"), api_intent.bonus(q, url + "open"))
        self.assertEqual(api_intent.bonus(q, api_intent.ROOT + "Document/close"), 0)
        self.assertEqual(api_intent.bonus("不明な操作", url + "close"), 0)

    def test_focus(self):
        self.assertTrue(api_intent.lookup("git", "Gitで作業ツリーを削除しないで一覧を見たい").endswith("git-worktree"))
        self.assertTrue(api_intent.lookup("docker", "Dockerでコンテナを削除せず一覧を見たい").endswith("container/ls"))
        self.assertFalse(api_intent.lookup("docker", "Dockerでコンテナを削除したい"))

    def test_affirmative_listing(self):
        self.assertTrue(api_intent.lookup("git", "Gitでブランチを削除せずタグ一覧を見たい").endswith("git-tag"))
        self.assertFalse(api_intent.lookup("git", "Gitでブランチを削除せずファイル一覧を見たい"))
        self.assertFalse(api_intent.lookup("git", "Gitでブランチを削除せずタグとリモートの一覧を見たい"))

    def test_budget(self):
        hits = [SearchResult(url=str(i), title="", metadata={"engine_ranks": {"a": i + 1}}) for i in range(200)]
        hits[-1].metadata["engine_ranks"]["b"] = 30
        selected = api_intent.active(hits)
        self.assertIn(hits[-1], selected)
        self.assertNotIn(hits[-2], selected)
        self.assertEqual(len(hits), 200)

    def test_weights(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "delta25.json").write_text("[]")
            with self.assertRaises(ValueError):
                rank_delta.weights(root)
