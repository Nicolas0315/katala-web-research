import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "scripts/p35"


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Requires offline vector index")
class ScopeModelTests(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            import scope_model
        self.lib = scope_model
        self.np = np

    def test_abstain_if_outside_terms_have_stronger_support(self):
        accept = self.lib.supported_implicit
        self.assertFalse(accept("複数の表を一括して更新できるか確認したい", 1, 0.7, 0.65, 0.66, 0.64, -2))
        self.assertFalse(accept("昨日の続きを書きたい", 0.3, 0.3, 0.45, 0.50, 0.42, 4))
        self.assertFalse(accept("主キーを持つ列に索引を追加したい", 1, 0.5, 0.65, 0.7, 0.65, 6))
        self.assertFalse(accept("日程を決めたい", 0.2, 0.1, 0.54, 0.65, 0.4, 4))

    def test_agreement_can_restore_only_a_supported_document(self):
        accept = self.lib.supported_implicit
        goal = "保管していた測定値を種類ごとに振り分けて出力したい"
        self.assertTrue(accept(goal, 0.0, -1.1, 0.56, 0.65, 0.57, 2.5, consistent=True))
        self.assertFalse(accept(goal, 0.0, -1.1, 0.56, 0.65, 0.57, 2.5, consistent=False))
        self.assertFalse(accept(goal, 0.0, -1.1, 0.56, 0.65, 0.64, 2.5, consistent=True))
        self.assertFalse(accept(goal, -0.7, -1.1, 0.56, 0.65, 0.57, 2.5, consistent=True))
        self.assertFalse(accept(goal, 0.0, -1.1, 0.56, 0.65, 0.57, -1, consistent=True))
        other = "複数の表に対して一意になる複合主キーを作成したい"
        self.assertFalse(accept(other, 0.1, -1.1, 0.58, 0.68, 0.51, 3.2, consistent=True))

    def test_document_and_topic_agreement_can_restore_a_route(self):
        q = "隔離環境をクラウド上に用意して継続して動かしたい"
        accept = self.lib.supported_implicit
        self.assertTrue(accept(q, 0.05, -0.85, 0.60, 0.68, 0.49, 5))
        self.assertFalse(accept(q, 0.05, -0.85, 0.60, 0.50, 0.63, 5))
        self.assertTrue(accept(q, 0.7, 0.2, 0.6, 0.71, 0.6, 2))
        self.assertRaises(ValueError, accept, q, 0.7, 0.2, 0.6, 0.71, float("nan"), 2)

    def test_weak_word_match_needs_support_from_the_same_domain(self):
        accept = self.lib.supported_implicit
        task = "名前を指定して画像を読み込むときの条件を確認したい"
        self.assertFalse(accept(task, 1.0, 0.4, 0.65, 0.70, 0.51, -0.6, consistent=False))
        self.assertTrue(accept(task, 1.0, 0.4, 0.65, 0.70, 0.51, -0.6, consistent=True))
        self.assertTrue(accept(task, 1.0, 0.4, 0.65, 0.70, 0.61, 0.7, consistent=True))
        self.assertFalse(accept(task, 1.0, 0.4, 0.65, 0.70, 0.61, 0.7, consistent=False))
        self.assertFalse(accept(task, 1.0, 0.4, 0.65, 0.65, 0.61, 0.7, consistent=True))

    def test_material_must_match_archive_before_use(self):
        validate = self.lib.get_topics
        pages = ["https://example.org/article", "https://example.org/section"]
        rows = [dict(url=u, intents=["テーブルに列を追加できるようにしたい"], stamp="v") for u in pages]
        self.assertEqual(len(validate(pages, list(reversed(rows)))), 2)
        for bad in (
            [rows[0]],
            [rows[0], rows[0]],
            [rows[0], dict(rows[1], stamp="other")],
            [rows[0], dict(rows[1], intents="a")],
        ):
            self.assertRaises(ValueError, validate, pages, bad)

    def test_lexical_model_must_have_one_class_in_addition_to_families(self):
        model = self.lib.Scopes
        x = self.np.ones
        words = self.np.array(["語", "技術"])
        s = model(words, x(2), x((2, 6)))
        self.assertEqual(s.logits("未知").shape, (6,))
        self.np.testing.assert_array_equal(s.logits("未知"), self.np.zeros(6))
        for a, b, c in [
            (words, x(2), x((2, 5))),
            (words, x(2), x((2, 6)) * float("inf")),
            (words, x(3), x((2, 6))),
            (words, x(2) * 0, x((2, 6))),
            (words[[0, 0]], x(2), x((2, 6))),
        ]:
            self.assertRaises(ValueError, model, a, b, c)
