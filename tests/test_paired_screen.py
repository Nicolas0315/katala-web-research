import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "scripts/p35"


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Requires local index builder")
class PairedScreenTests(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            import paired_screen
        self.lib = paired_screen
        self.np = np

    def test_skip_requires_margin_and_stable_leader(self):
        from types import SimpleNamespace

        g = SimpleNamespace(ids=self.np.array([4, 5, 6]), x=self.np.zeros((3, 5)))
        g.x[:, 0] = [8, 2, 1]
        hints = self.np.zeros(3)
        self.assertTrue(self.lib.confident(g, 4, hints, {}, 3))
        self.assertFalse(self.lib.confident(g, 5, hints, {}, 3))
        self.assertFalse(self.lib.confident(g, 4, hints, {6: 3}, 3))
        g.x[1, 0] = 8
        self.assertFalse(self.lib.confident(g, 4, hints, {4: 8}, 3))

    def test_disagreement_uses_wider_gate(self):
        from types import SimpleNamespace

        a = self.np.array
        groups = [SimpleNamespace(ids=a([1, 2, 3]), x=self.np.zeros((3, 5))) for _ in range(2)]
        prior = a([[0.0, 0, 0], [0.0, 0, 0]])
        multi = a([[1, 0, 0], [1, 0, 0]])
        native = a([[1, 0, 0], [0, 1, 0]])
        z, agree = self.lib.combine(groups, prior, None, multi, native)
        self.np.testing.assert_allclose(z, [[0.9, 0, 0], [0.4, 0.5, 0]])
        self.assertEqual(agree, [True, False])
        self.assertEqual(self.lib.comparisons([3, 2.4, 1.6], True), 0)
        self.assertEqual(self.lib.comparisons([3, 2.4, 1.6], False), 3)
        self.assertEqual(self.lib.comparisons([3, 2.6, 0.2], False), 2)
        self.assertEqual(self.lib.comparisons([5, 2.5, 2.4], False), 0)
        self.assertRaises(ValueError, self.lib.comparisons, [3, 3.1, 0], True)

    def test_missing_or_nonfinite_scores_fail(self):
        z = self.np.zeros((1, 8))
        self.assertRaises(ValueError, self.lib.combine, [], z, None, z, z)
        self.assertRaises(ValueError, self.lib.combine, [None], z, None, z, z[:, :7])
        self.assertRaises(ValueError, self.lib.combine, [None], z, None, z, z + self.np.nan)

    def test_ordered_context(self):
        r = {
            "url": "https://example.org/a",
            "title": "h — Version",
            "summary": "example",
            "path": "ja/docs/a",
            "intents": ["other", "same"],
        }
        self.assertEqual(self.lib.description(r, ["local", "same"]), "local。other。same h example")
        self.assertEqual(self.lib.description(dict(r, intents=[]), []), "h example")

    def test_either_ties_or_caps_cannot_invert(self):
        self.assertEqual(self.lib.comparisons([1.0, 1.0, 1.0], True), 3)
        self.assertRaises(ValueError, self.lib.comparisons, [1.0, 0.0], False)
        self.assertRaises(ValueError, self.lib.comparisons, [1.0, 0.0, float("-inf")], True)

    def test_paired_prefix_keeps_alignment_and_the_fifth_candidate(self):
        if not importlib.util.find_spec("lightgbm"):
            self.skipTest("Requires local ranker")
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from pipeline import paired_prefix
            from ranking import Candidates

        a = self.np.array
        g = Candidates(a([0, 1, 2, 3, 4, 5, 6, 7, 8]), self.np.zeros((9, 5)))
        hints = a([[0.0, 0.0, 0.0, 0.0, 0.2, 0.0, 0.0, 0.1]])

        class Second:
            width = 4

            def screen(self, queries, groups, docs):
                assert list(groups[0].ids) == [7, 6, 5, 4, 3, 2, 1, 0, 8]
                return a([[0.0, 0.0, 0.0, 10.0]])

        group, rules, scores, votes = paired_prefix(
            Second(), ["q"], [g], hints, [{}], a([[0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]]), []
        )
        self.assertEqual(group[0].ids.tolist(), [4, 7, 6, 5, 3, 2, 1, 0, 8])
        self.np.testing.assert_allclose(rules[0], [0.2, 0.1, 0, 0, 0, 0, 0, 0])
        self.np.testing.assert_allclose(scores[0], [6, 3.5, 3, 2.5])
        self.assertEqual(votes, [False])

    def test_opposed_operations(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from facets import contrast
        for query, host, good, bad in [
            ("範囲が重なっていても要素をコピーしたい", "doc.rust-lang.org", "fn.copy", "fn.copy_nonoverlapping"),
            ("重ならない領域へポインタの内容をコピーしたい", "doc.rust-lang.org", "fn.copy_nonoverlapping", "fn.copy"),
            ("演算子で排他的論理和を左辺に代入したい", "doc.rust-lang.org", "trait.BitXorAssign", "trait.BitOrAssign"),
            ("十六進数の大文字で表示する書式にしたい", "doc.rust-lang.org", "trait.UpperHex", "trait.LowerHex"),
            ("二次元の離散フーリエ変換を行う", "numpy.org", "numpy.fft.fft2", "numpy.fft.fftn"),
            ("どちらか一方だけが立ったビットを取り出す", "numpy.org", "numpy.bitwise_xor", "numpy.bitwise_or"),
            (
                "級数の変換後の出力区間が同一か確認する",
                "numpy.org",
                "Chebyshev.has_samewindow",
                "Chebyshev.has_samedomain",
            ),
            ("属性名を接頭辞なしで取り出す", "developer.mozilla.org", "Attr/localName", "Attr/prefix"),
        ]:
            a, b = contrast(query, host, [{"path": k} for k in (good, bad)])
            self.assertGreater(a, b, query)
            self.assertEqual(contrast("詳細を確認する", host, [{"path": good}, {"path": bad}]), [0.0, 0.0])

    def test_competing_docs_and_specific_operations(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from other_scope import outside
        self.assertTrue(outside("モジュールの依存関係を洗い出したい", 0.53, 0.70, 0.1))
        self.assertFalse(outside("配列を二分割したい", 0.65, 0.64, 0.2))
        self.assertTrue(outside("ブランチの作成を取り消したい", 0.6, 0.58, 0.2))
        self.assertFalse(outside("保存のトランザクションがコミットされたときのイベントを受けたい", 0.62, 0.59, 0.15))
        self.assertTrue(outside("分散環境で稼働するポッドの数を増やしたい", 0.64, 0.62, 0.1))
        self.assertFalse(outside("画像を取り出したい", 0.60, 0.61, 0.0))
        self.assertRaises(ValueError, outside, "query", 0.6, float("nan"), 0.1)

    @unittest.skipUnless(importlib.util.find_spec("mlx"), "MLX inference environment")
    def test_pair_template_preserves_query_and_pads_a_valid_example(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from japanese_rank import LIMIT, Japanese
        m = Japanese.__new__(Japanese)
        m.tokens = lambda q: [5] * q
        a = m.batch([90], [[[8] * 130]], capacity=2)
        self.assertEqual(a.shape, (2, LIMIT))
        self.assertEqual(a[0].tolist(), [1] + [5] * 48 + [2, 1] + [8] * 44 + [2])
        self.assertEqual(a[1, :5].tolist(), [1, 2, 1, 2, 3])
        self.assertRaises(ValueError, m.batch, [1], [[[], []]], capacity=1)
        self.assertRaises(ValueError, m.batch, [1], [])

    def test_expanded_view_restricts_full_comparison_to_tighter_ties(self):
        decide = self.lib.comparisons
        self.assertEqual(decide([1.25, 1.0, 0.8], True, expanded=True), 0)
        self.assertEqual(decide([1.25, 1.0, 0.8], False, expanded=True), 3)
        self.assertEqual(decide([1.0, 0.9, -1.0], True, expanded=True), 2)
        self.assertEqual(decide([1.50, 1.0, 0.8], False, expanded=True), 0)
        self.assertEqual(decide([1.25, 1.0, 0.8], True), 3)

    def test_expanded_comparison_preserves_prior_and_only_breaks_tight_ties(self):
        a = self.np.array
        final = self.lib.finalize
        evidence = a([1.0, 0.9, 0.5])
        zero = a([0.0, 0.0, 0.0])
        self.np.testing.assert_array_equal(final(evidence, zero, zero), evidence)
        changed = final(evidence, a([0.0, 1.0, 2.0]), a([0.0, 0.5, 1.0]))
        self.np.testing.assert_allclose(changed, [1.0, 1.05, 0.8])
        self.assertEqual(int(changed.argmax()), 1)
        self.assertRaises(ValueError, final, evidence, zero[:2], zero)
        self.assertRaises(ValueError, final, evidence, zero, zero + float("nan"))

    @unittest.skipUnless(importlib.util.find_spec("mlx"), "MLX inference environment")
    def test_multilingual_score_shape_is_independent_of_microbatch_size(self):
        from types import SimpleNamespace

        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from compact_cross import CompactReranker

        m = CompactReranker.__new__(CompactReranker)
        m.width = 3
        m.tokens = lambda text: [17, 31]
        m.pool_last()
        sizes = []

        def infer(ids):
            sizes.append(tuple(ids.shape))
            return self.np.arange(len(ids), dtype=self.np.float32)

        m.inference = infer
        pages = [[i] for i in range(3)]
        for n in range(1, 5):
            scores = m.screen(["test"] * n, [SimpleNamespace(ids=range(3))] * n, pages)
            self.assertEqual(scores.shape, (n, 3))
            self.np.testing.assert_array_equal(scores[0], [0, 1, 2])
        self.assertEqual(sizes, [(12, 96)] * 4)
