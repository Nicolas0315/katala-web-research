import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "scripts/p35"


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Requires local index builder")
class EncodingTests(unittest.TestCase):
    def test_prefix_and_isolation(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from encoding import query_batches
        short = [1, 2, 4, 7]
        longer = [1, 2] + list(range(78))
        other = [1, 4, 3, 2]
        result = list(query_batches([short, longer, other], [1, 2]))
        self.assertEqual(len(result), 3)

        def first(rows):
            return next((p, width, batch[indices.index(0)]) for p, width, indices, batch in rows if 0 in indices)

        self.assertEqual(first(result), (True, 64, [4, 7]))
        self.assertEqual(first(query_batches([short], [1, 2])), first(result))
        self.assertEqual(first(query_batches([other], [1, 2])), (False, 64, other))
        self.assertEqual(first(query_batches([longer], [1, 2])), (True, 110, longer[2:]))
        self.assertEqual(first(query_batches([short], [])), (False, 64, short))
        self.assertEqual(short, [1, 2, 4, 7])
        compact = list(query_batches([short, [1, 2] + [8] * 49], [1, 2], short_width=48))
        self.assertEqual(first(compact), (True, 48, [4, 7]))
        self.assertEqual(compact[1][3][0], [8] * 49)

    def test_long_prompt_preserves_last_token(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from encoding import query_batches
        long = list(range(200))
        for prefix in ([], long[:23]):
            [(matched, width, indices, batch)] = list(query_batches([long], prefix))
            self.assertEqual(matched, bool(prefix))
            self.assertEqual(width, 112 - len(prefix))
            self.assertEqual(indices, [0])
            self.assertEqual(prefix + batch[0], long[:111] + [199])


class SourceTests(unittest.TestCase):
    def test_redirect_or_matching_name_alone_cannot_displace_a_page(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from reference import equivalents
        base = "https://numpy.org/doc/stable/reference/generated/numpy."
        a, b, c, d = [
            base + t + ".html" for t in ("ma.MaskedArray.sum", "ma.masked_array.sum", "strings.lower", "char.lower")
        ]
        items = {
            a: "ma.MaskedArray.sum adds all values.",
            b: "ma.masked_array.sum adds all values.",
            c: "strings.lower handles Unicode",
            d: "char.lower old behaviour",
        }
        self.assertEqual(equivalents(items), {b: a})
        self.assertEqual(equivalents({a: items[a], b: "Redirecting to another page"}), {})

    def test_rank_representative_once_and_preserve_explicit_choice(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from reference import representatives
        self.assertEqual(representatives([8, 5, 7, 9], {8: 7}), [7, 5, 9, 8])
        self.assertEqual(representatives([8, 5, 9], {8: 7}), [8, 5, 9])
        self.assertEqual(representatives([7, 5, 8, 9], {8: 7}), [7, 5, 9, 8])
        self.assertEqual(representatives([8, 5, 7, 9], {}), [8, 5, 7, 9])

    def test_nightly_is_only_checked_on_the_definition(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from reference import unstable
        note = "This is a nightly-only experimental API."
        self.assertTrue(unstable("pub struct Name " + note + "Expand description"))
        self.assertFalse(unstable("pub struct Name Expand description Method" + note))
        self.assertFalse(unstable("pub struct Name §Implementations " + note))

    def test_receiver_and_member_evidence(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from reference import receiver
        u = "https://developer.mozilla.org/ja/docs/Web/API/HTMLVideoElement"
        rows = {u: dict(summary="文書内に埋め込んだ動画を制御する要素です。")}
        self.assertIn("動画", receiver(u + "/height", rows))
        self.assertEqual(receiver(u, rows), "")
        self.assertEqual(receiver(u + "/missing/nested", rows), "")

    def test_nightly_is_a_soft_preference(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from reference import edition
        docs = [{"url": "std/struct.A.html"}, {"url": "std/unreleased/struct.A.html"}, {"url": "std/struct.Other.html"}]
        flags = [False, True, True]
        stable, same, other = edition("値を保持する型を知りたい", docs, flags)
        self.assertGreater(stable, other)
        self.assertGreater(other, same)
        self.assertEqual(edition("実験的な機能も試したい", docs, flags), [0, 0, 0])

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "Requires local index builder")
    def test_diversity_keeps_scores_aligned(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from ranking import Candidates
            from reference import Sources
        sources = Sources.__new__(Sources)
        sources.aliases = {10: 20}
        ids = np.array([10, 15, 20, 21, 22, 23])
        group = Candidates(ids, ids.reshape(-1, 1))
        result = sources.diversify(group, np.array([7.0, 6.0, 5.0, 4.0, 3.0, 2.0]), 5)
        self.assertEqual(result.ids.tolist(), [20, 15, 21, 22, 23])
        self.assertEqual(result.ids.tolist(), result.x[:, 0].tolist())
        self.assertEqual(result.x[:, -5].tolist(), [7.0, 6.0, 4.0, 3.0, 2.0])


class OperationTests(unittest.TestCase):
    def paired(self, host, left, right, q1, q2):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from facets import evidence
        items = [dict(url="https://" + host + "/" + p) for p in (left, right)]
        self.assertGreater(*evidence(q1, host, items), q1)
        self.assertLess(*evidence(q2, host, items), q2)

    def test_shape_and_array_rank(self):
        self.paired(
            "numpy.org",
            "numpy.ma.MaskedArray.ndim.html",
            "numpy.ma.MaskedArray.size.html",
            "マスクした配列が何次元か調べたい",
            "マスクした配列の要素数の合計を調べたい",
        )
        self.paired(
            "numpy.org",
            "numpy.zeros_like.html",
            "numpy.zeros.html",
            "別の配列と同じ形にしてゼロで埋めたい",
            "作る配列の形状を指定してゼロで埋めたい",
        )

    def test_select_input_or_output_interval(self):
        self.paired(
            "numpy.org",
            "numpy.polynomial.legendre.Legendre.domain.html",
            "numpy.polynomial.legendre.Legendre.window.html",
            "多項式で変換前の入力区間を知りたい",
            "多項式で入力区間が写される先の区間を知りたい",
        )

    def test_samples_and_dimension(self):
        self.paired(
            "numpy.org",
            "numpy.polynomial.legendre.legvander2d.html",
            "numpy.polynomial.legendre.legvander3d.html",
            "平面の点から多項式の基底を並べた行列を作りたい",
            "空間内の点から三変数の多項式の基底を並べた行列を作りたい",
        )

    def test_stream_and_editing_receiver(self):
        self.paired(
            "developer.mozilla.org",
            "TextEncoderStream/encoding",
            "TextEncoder/encoding",
            "文字を扱うストリームの符号化方式を知りたい",
            "文字列を一括変換する際の符号化方式を知りたい",
        )
        self.paired(
            "developer.mozilla.org",
            "HTMLTextAreaElement/selectionStart",
            "HTMLInputElement/selectionStart",
            "複数行の入力欄で選択範囲の先頭を得たい",
            "単一行の入力欄で選択範囲の先頭を得たい",
        )

    def test_notification_or_payload(self):
        self.paired(
            "developer.mozilla.org",
            "Window/storage_event",
            "StorageEvent/key",
            "値の変更を通知で検知して処理したい",
            "変更の通知からキーを読み取りたい",
        )

    def test_rust_borrowing_and_writing(self):
        self.paired(
            "doc.rust-lang.org",
            "std/slice/struct.ChunksExactMut.html",
            "std/slice/struct.ChunksExact.html",
            "スライスを同じ大きさに分けて書き換えたい",
            "スライスを同じ大きさに分けて読み取るだけにしたい",
        )
        self.paired(
            "doc.rust-lang.org",
            "std/slice/struct.ChunksExact.html",
            "std/slice/struct.Chunks.html",
            "最後の短い部分を除いて同じ大きさで取り出したい",
            "最後の短い部分も含めて順に取り出したい",
        )

    def test_tutorial_and_design(self):
        self.paired(
            "docs.kernel.org",
            "drivers/example-design.html",
            "drivers/example-usage.html",
            "内部の設計を理解したい",
            "利用者向けの使用例を探したい",
        )


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Requires local index builder")
class ProfileTests(unittest.TestCase):
    def test_shards_must_be_complete_and_aligned(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from profiles import aligned
        w = "https://developer.mozilla.org/ja/docs/Web/API/"
        rows = [
            dict(url=w + "A"),
            dict(url=w + "A/first"),
            dict(url=w + "A/second"),
            dict(url="https://docs.kernel.org/intro.html"),
        ]
        x = dict(url=w + "A/first", stamp="v", intents=["最初の操作をしたい"])
        y = dict(url=w + "A/second", stamp="v", intents=["次の操作をしたい"])
        self.assertEqual(set(aligned(rows, [[y, x]])), {x["url"], y["url"]})
        self.assertEqual(aligned(rows, []), {})
        # A later corpus increment can be generated separately. Validate completeness across files.
        self.assertEqual(aligned(rows, [[x], [dict(y, stamp="w")]]), aligned(rows, [[y, x]]))
        for bad in (
            [[x]],
            [[x, x]],
            [[dict(x, stamp="w"), y]],
            [[x, y], [x, y]],
            [[x], [x, y]],
            [[x], [dict(y, url=w + "A/unknown")]],
            [[x], [dict(y, url=rows[-1]["url"])]],
            [[dict(x, url=w + "A"), y]],
            [[x, y, dict(x, url=rows[-1]["url"])]],
        ):
            with self.assertRaises(ValueError):
                aligned(rows, bad)

    def test_localized_description_retains_scope_and_excludes_unrelated_sources(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from profiles import profile_text
        w = "https://developer.mozilla.org/ja/docs/Web/API/"
        parent = dict(summary="バッファを処理する機能です。")
        r = dict(
            url=w + "A/size",
            path="ja/docs/Web/API/A/size",
            title="A.size | MDN",
            summary="領域の長さをバイト単位で返す。",
            intents=["長さを取得したい"],
        )
        got = profile_text(r, [], {w + "A": parent, w + "B": dict(summary="他の機能")}, ["バイト数を得たい"])
        for word in ("バッファ", "長さ", "バイト数"):
            self.assertIn(word, got)
        self.assertNotIn("他の機能", got)


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Requires local index builder")
class PairTests(unittest.TestCase):
    def test_preserve_ending_and_document(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from cross_encoder import query_tokens
        short = list(range(42))
        self.assertEqual(query_tokens(short, 87, True), short)
        self.assertEqual(query_tokens(list(range(50)), 87, True), list(range(50)))
        self.assertEqual(query_tokens(list(range(50)), 87, False), list(range(43)))
        long = list(range(120))
        result = query_tokens(long, 87, True)
        self.assertEqual(len(result), 55)
        self.assertEqual(result[:16], long[:16])
        self.assertEqual(result[-20:], long[-20:])
        self.assertEqual(len(query_tokens(long, 32, True)), 16)
        self.assertEqual(long, list(range(120)))

    def test_new_view_joins_before_the_cut(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from passage_rank import augmented
            from ranking import Candidates, Request

        class Overlap:
            def scores(self, terms):
                return np.array([0, 0, 1], np.float32)

        class Shard:
            indices = np.array([3, 5, 9])

            def from_scores(self, req, scores, extra):
                self.extra = extra
                return Candidates(self.indices[[2, 0]], np.zeros((2, 1)))

        sh = Shard()
        scores = [np.array([0.8, 0.6, 0.2])] * 3
        r = Request("画像を表示したい", "example.com")
        for k in [2, 3]:
            new = np.array([0.0, 0.1, 0.9])
            g, x = augmented(sh, r, scores, [*scores[:2], *([new] if k == 3 else [])], Overlap())
            self.assertEqual(x.shape, (2, 1 + 5 * (k + 2)))
            self.assertEqual(g.ids.tolist(), [9, 3])
            if k == 3:
                self.assertTrue(np.allclose(sh.extra[-2], new))
                self.assertTrue(np.allclose(x[:, -10], [0.9, 0.0]))
                self.assertTrue(np.allclose(sh.extra[-1], (sum(scores) + sum(scores[:2]) + new) / 6))


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Requires local index builder")
class ScopeTests(unittest.TestCase):
    def test_require_evidence_for_generic_short_requests(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from routing import supported
        self.assertFalse(supported("再生を止めたい", 0.25, 0.6, 0.67))
        self.assertTrue(supported("先頭の要素を読みたい", 0.90, 0.2, 0.63))
        self.assertTrue(supported("形状に沿って範囲を区切り指定した部分だけを読み取りたい", 0.2, 0.6, 0.67))
        self.assertFalse(supported("書類を手元の箱にまとめたい", 0.9, 0.8, 0.28))
        self.assertFalse(supported("別の仕組みで動かしたい", 0.8, -1.3, 0.60))

    def test_specialized_context_survives_short_request(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from routing import scope_bonus
        self.assertGreater(scope_bonus("正弦を計算したい")[0], 0)
        self.assertEqual(scope_bonus("図形を描きたい").sum(), 0)


class DescriptionTests(unittest.TestCase):
    def test_long_source_is_opt_in(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from generate import prompt, validate_limits

        class Tokenizer:
            def apply_chat_template(self, chat, **options):
                return chat[-1]["content"]

        t = Tokenizer()
        r = dict(path="system", title="Configuration", summary="a" * 750 + "Useful conditions")
        self.assertNotIn("Useful conditions", prompt(t, r, "guide"))
        self.assertIn("Useful conditions", prompt(t, r, "manual"))
        self.assertIn("Useful conditions", prompt(t, r, "member"))
        validate_limits(16, 96, 160, "manual")
        with self.assertRaises(ValueError):
            validate_limits(32, 96, 160, "manual")


class OppositeTests(unittest.TestCase):
    paired = OperationTests.paired

    def test_aliasing_or_duplicating_data(self):
        self.paired(
            "numpy.org",
            "numpy.ndarray.view.html",
            "numpy.ndarray.copy.html",
            "配列をコピーせずに参照先を共有したい",
            "元の配列から独立したコピーを作りたい",
        )
        self.paired(
            "numpy.org",
            "numpy.asarray.html",
            "numpy.array.html",
            "配列の派生型のままにせずコピーを避けて取り込みたい",
            "値をコピーして新しい配列を作りたい",
        )

    def test_negated_alternatives(self):
        self.paired(
            "developer.mozilla.org",
            "Canvas/lineTo",
            "Canvas/stroke",
            "線を描画せず現在のパスへ追加したい",
            "パスの輪郭を実際に描画したい",
        )
        self.paired(
            "developer.mozilla.org",
            "Example/toString",
            "Example/value",
            "対象を文字列に変換したい",
            "現在の値を取得したい",
        )
        self.paired(
            "doc.rust-lang.org",
            "std/slice/struct.RChunksExact.html",
            "std/slice/struct.RChunks.html",
            "余る部分は含めず末尾から取り出す",
            "余る部分も含め末尾から取り出す",
        )

    def test_drop_guard_or_take_lock(self):
        self.paired(
            "doc.rust-lang.org",
            "std/sync/struct.RwLockWriteGuard.html",
            "std/sync/struct.RwLock.html",
            "破棄したとき自動でロックを解除する型を確認したい",
            "書き込み中は排他にするロック自体を作りたい",
        )
