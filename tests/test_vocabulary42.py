import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/p35"))


class VocabularyTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("numpy"), "requires optional numpy")
    def test_derived_terms_and_routing(self):
        from vocabulary import Vocabulary

        rows = [
            dict(url="https://one/a/unpackData", title="操作", extra={"title": "圧縮データの解凍"}, intents=[]),
            dict(url="https://two/backup", title="保護", intents=["バックアップを作成"]),
        ]
        v = Vocabulary(rows)
        scores = v.lookup("圧縮データの解凍方法")
        self.assertGreater(scores[0], scores[1])
        self.assertEqual(v.extend([], scores, ["one", "two"], "文字列を解凍する"), [("one", 0.0)])
        self.assertFalse(v.extend([], v.lookup("お茶を飲む"), ["one", "two"], "文字列を解凍する"))
        self.assertFalse(v.extend([], scores, ["one", "two"], "花の間隔を調べたい"))
        self.assertGreater(v.lookup("unpack")[0], 0)
        self.assertEqual(len(v.extend([("two", 0.0), ("three", 1.0)], scores, ["one", "two"], "文字列を解凍する")), 2)

    def test_specificity(self):
        from vocabulary import role

        self.assertGreater(role("クリックを監視する", "/click_event"), role("クリックを監視する", "/click"))
        self.assertGreater(
            role("比較の仕組みを学ぶ", "/std/cmp/index.html"), role("比較の仕組みを学ぶ", "/std/cmp/trait.Ord.html")
        )
        self.assertEqual(role("監視ではなく解除", "/click_event"), 0)

    def test_module_families(self):
        from coverage_rules import action, module

        self.assertEqual(module("キーと値からハッシュ表を構成する"), "collections/hash_map")
        self.assertEqual(module("ハッシュ表を使う集合"), "collections/hash_set")
        self.assertEqual(module("古い範囲型を参照する"), "range/legacy")
        self.assertEqual(module("従来の範囲型を置き換える型を調べたい"), "range")
        self.assertIsNone(action("推論モデルのランナーを停止せず使う"))

    @unittest.skipUnless(importlib.util.find_spec("mlx"), "requires optional MLX worker")
    def test_batch_window(self):
        import runpy

        window = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/p35/worker.py"))["batch_window"]
        self.assertEqual(window(False, 0), 0.0025)
        self.assertLess(window(True, 1), window(True, 0))
        self.assertLessEqual(window(True, 0), 0.004)
