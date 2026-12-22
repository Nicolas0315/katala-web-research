import unittest

from katala_web_research import routing
from katala_web_research.models import SearchResult


class RoutingTest(unittest.TestCase):
    def test_target(self):
        target = routing.deletion("git", "Gitで追加した作業ツリーを安全に取り除く方法")
        self.assertEqual(target, routing.GIT + "worktree")
        self.assertTrue(routing.incompatible(routing.GIT + "rm", target))
        self.assertFalse(routing.incompatible(target, target))
        self.assertFalse(routing.deletion("git", "作業ツリーを削除せず一覧表示"))
        self.assertFalse(routing.deletion("git", "ブランチを削除してタグを削除"))
        self.assertFalse(routing.deletion("git", "タグを削除したくない"))
        target = routing.deletion("docker", "Dockerのネットワークを削除")
        self.assertTrue(routing.incompatible(routing.DOCKER + "image/rm/", target))
        self.assertFalse(routing.incompatible(target + "/", target))
        self.assertEqual(routing.deletion("cargo", "依存関係を削除したい"), routing.CARGO + "remove")

    def test_numpy(self):
        self.assertEqual(routing.numpy_goal("欠損値を無視した最大値の位置"), "nanargmax")
        self.assertEqual(routing.numpy_goal("最大値を返す"), "max")
        self.assertEqual(routing.numpy_goal("マスクされた配列の合計"), "ma.sum")

    def test_reserve(self):
        hits = [SearchResult(url=str(i), title="", metadata={"engine_ranks": {"chunks": i + 1}}) for i in range(70)]
        hits[-1].metadata["engine_ranks"]["semantic"] = 1
        kept = routing.reserve(hits)
        self.assertEqual(len(kept), 64)
        self.assertIn(hits[-1], kept)
        self.assertEqual(kept[:2], hits[:2])

    def test_file_qualifiers(self):
        for label in ("追跡していない", "未追跡の", "無視された"):
            target = routing.deletion("git", "Gitで" + label + "ファイルを削除したい")
            self.assertEqual(target, routing.GIT + "clean")
            self.assertFalse(routing.incompatible(routing.GIT + "clean", target))
        self.assertEqual(routing.deletion("git", "Gitで追跡中のファイルを削除したい"), routing.GIT + "rm")
        self.assertFalse(routing.deletion("git", "Gitでファイルを削除したい"))
        self.assertFalse(routing.deletion("git", "Gitで追跡中と未追跡のファイルを削除したい"))

    def test_target_bonus(self):
        self.assertEqual(routing.target_bonus(routing.NUMPY + "max.html"), 12)
        self.assertEqual(routing.target_bonus(routing.GIT + "worktree"), 24)
