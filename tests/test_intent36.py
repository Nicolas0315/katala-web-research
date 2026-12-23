import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from katala_web_research import intent_client

HERE = Path(__file__).resolve().parents[1] / "scripts" / "p35"
RUST = "doc.rust-lang.org"
WEB = "developer.mozilla.org"
NUMPY = "numpy.org"


class ConditionTests(unittest.TestCase):
    def contrast(self, host, a, b, q1, q2):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from facets import evidence

        rows = [dict(url="https://" + host + "/" + p) for p in (a, b)]
        self.assertGreater(*evidence(q1, host, rows))
        self.assertLess(*evidence(q2, host, rows))
        self.assertEqual(evidence(q1, host, rows), evidence(q1, host, rows[::-1])[::-1])

    def test_alignment_vs_padding(self):
        self.contrast(
            NUMPY,
            "numpy.strings.ljust.html",
            "numpy.strings.rjust.html",
            "左揃えで右に空白を詰めたい",
            "左側を文字で埋めたい",
        )

    def test_storage_and_element_size(self):
        self.contrast(
            NUMPY,
            "numpy.memmap.T.html",
            "numpy.ndarray.T.html",
            "ファイルをメモリに割り当てた配列の軸を逆順にしたい",
            "多次元配列で軸の順序を入れ替えたい",
        )
        self.contrast(
            NUMPY,
            "numpy.ndarray.itemsize.html",
            "numpy.ndarray.nbytes.html",
            "配列の各要素のバイト数を見たい",
            "配列全体の総バイト数を取得したい",
        )

    def test_hermite_conventions(self):
        self.contrast(
            NUMPY,
            "numpy.polynomial.hermite.hermmul.html",
            "numpy.polynomial.hermite_e.hermemul.html",
            "物理学でのエルミート多項式を掛けたい",
            "確率論でのエルミート多項式を掛けたい",
        )

    def test_extensions_and_common_type(self):
        self.contrast(
            RUST,
            "std/os/unix/fs/trait.FileExt.html",
            "std/fs/struct.File.html",
            "ファイル操作で環境固有の拡張機能を使いたい",
            "どの環境でも共通のファイル操作を調べたい",
        )
        self.contrast(
            RUST,
            "std/char/struct.ToUppercase.html",
            "std/char/struct.ToLowercase.html",
            "一文字を大文字化する反復子を知りたい",
            "一文字を小文字化する反復子を知りたい",
        )

    def test_type_overview_does_not_promote_top_level_functions(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from facets import evidence
        rows = [
            {"url": "https://numpy.org/doc/numpy." + x + ".html"} for x in ("ndarray", "common_type", "ndarray.dtype")
        ]
        type_score, function_score, property_score = evidence("多次元配列の型そのものについて知りたい", NUMPY, rows)
        self.assertGreater(type_score, function_score)
        self.assertEqual(function_score, 0.0)
        self.assertGreater(type_score, property_score)

    def test_default_and_current(self):
        self.contrast(
            WEB, "AudioParam/defaultValue", "AudioParam/value", "音量の初期値を確認したい", "音量の現在値を取得したい"
        )
        self.contrast(
            WEB,
            "MediaStreamTrack/id",
            "MediaStream/id",
            "音声トラックの識別情報を読みたい",
            "ストリーム全体の識別情報を取得したい",
        )

    def test_manuals_and_procedures(self):
        self.contrast(
            "docs.kernel.org",
            "subsystem/maintainer-profile.html",
            "subsystem/usage.html",
            "保守担当者の投稿ルールを読みたい",
            "利用者向けの使い方を調べたい",
        )
        self.contrast(
            "docs.docker.com",
            "guide/gettingstarted/",
            "reference/cli/example/",
            "最初の環境を作る練習をしたい",
            "端末から一覧を取りたい",
        )

    def test_limit(self):
        self.contrast(
            NUMPY,
            "numpy.polynomial.X.truncate.html",
            "numpy.polynomial.X.cutdeg.html",
            "高次の項を落として残す係数の数を指定したい",
            "高次の項を落として残す最大の次数を指定したい",
        )

    def test_negated_transfer(self):
        self.contrast(
            RUST,
            "std/os/fd/trait.AsRawFd.html",
            "std/os/fd/trait.IntoRawFd.html",
            "所有権を手放さずに使いたい",
            "所有権を手放して使いたい",
        )

    def test_timers(self):
        self.contrast(
            WEB,
            "Window/setTimeout",
            "Window/setInterval",
            "指定した時間の後で一回だけ動かしたい",
            "指定した時間ごとに何度も動かしたい",
        )

    def test_receiver(self):
        self.contrast(
            WEB,
            "ServiceWorkerContainer/message_event",
            "ServiceWorkerGlobalScope/message_event",
            "サービスワーカーからの通信をページで受けたい",
            "ページからの通信をサービスワーカーで受けたい",
        )

    def test_creator(self):
        self.contrast(
            RUST,
            "std/iter/fn.sample.html",
            "std/iter/struct.Sample.html",
            "反復子を作成する関数を確認したい",
            "関数の戻り値の型を確認したい",
        )

    def test_type_member(self):
        self.contrast(
            NUMPY,
            "numpy.ndarray.html",
            "numpy.ndarray.dtype.html",
            "配列の型全体を知りたい",
            "配列のデータ型を表す属性を読みたい",
        )

    def test_scope(self):
        self.assertTrue(intent_client.unnamed("配列の列ごとに合計を計算したい"))
        for query in (
            "ログをまとめて保存できますか",
            "文字列の配列を並べ替えられますか",
            "任意の列だけを抜き出した表が欲しい",
        ):
            self.assertTrue(intent_client.unnamed(query), query)
        for query in (
            "gitでブランチを消したい",
            "np.sum の挙動を知りたい",
            "How to read a file?",
            "配列",
            "https://example.org を開きたい",
            "RustとLinuxの違いを知りたい",
        ):
            self.assertFalse(intent_client.unnamed(query), query)


@unittest.skipUnless(importlib.util.find_spec("numpy"), "optional numpy")
class SelectionTests(unittest.TestCase):
    def test_margin(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from selection import budget
        self.assertEqual(budget([3.0, 2.8, 2.75], 2), 3)
        self.assertEqual(budget([5.0, 2.0, 0.0], 2), 0)
        self.assertEqual(budget([9.0, 2.0, 1.99], 2), 0)
        self.assertEqual(budget([3.0, 3.0, 3.0], 3), 3)
        self.assertEqual(budget([3.3, 2.0, 0.5], 2), 2)
        self.assertEqual(budget([3.3, 2.0, 0.5], 2, agreed=True), 0)
        self.assertEqual(budget([2.9, 2.0, 1.5], 2, agreed=True), 3)
        self.assertEqual(budget([5.0, 2.0, 1.9], 2, agreed=True), 0)
        with self.assertRaises(ValueError):
            budget([0.0, 1.0, 0.0], 2)

    def test_split_large_batches_without_mixing_questions(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from ranking import Candidates, Request
            from selection import final_scores

        class Probe:
            def evaluate(self, pairs, limit, rows):
                self_outer.assertIn(rows, (2, 4, 6, 8, 10))
                self_outer.assertEqual(limit, 140)
                a = np.array([10 * int(q) + j for q, j in pairs])
                return a, a[:, None]

        self_outer = self
        for sizes in [[3], [2, 3], [3, 2, 3, 3], [3, 3, 3, 3]]:
            queries = [Request(str(i), NUMPY) for i in range(len(sizes))]
            groups = [Candidates(np.arange(k), np.zeros((k, 1))) for k in sizes]
            logits, hidden = final_scores(Probe(), queries, groups, list(range(4)), 140)
            self.assertEqual(len(logits), len(sizes))
            for i, k in enumerate(sizes):
                self.assertEqual(logits[i].tolist(), [10 * i + j for j in range(k)])
                self.assertEqual(hidden[i][:, 0].tolist(), logits[i].tolist())

    def test_routes_can_abstain_or_search_two_families(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from indexing import HOSTS
            from routing import Router

        router = Router.__new__(Router)
        router.competitors = None
        router.words = {"例": 0}
        router.idf = np.ones(1)
        router.mean = np.zeros(2)
        router.scope = np.zeros((2, 2))
        router.dense = np.zeros((2, 5))
        router.shifts = np.zeros((5, 2))
        v = np.array([1.0, 0.0])
        scores = {h: [np.ones(6) * 0.2] * 3 for h in HOSTS}
        router.coef = np.zeros((1, 5))
        self.assertEqual(router.choose("例", v, scores), [])
        self.assertEqual(router.choose("未知", v, scores), [])
        router.scope[0] = [0.8, -1.25]
        scores = {h: [np.ones(6) * 0.6] * 3 for h in HOSTS}
        self.assertEqual(router.choose("例", v, scores), [])
        strong = {h: [np.ones(6) * 0.75] * 3 for h in HOSTS}
        self.assertEqual(len(router.choose("例", v, strong)), 2)
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            router.competitors = np.array([[0.95, 0.31]])
            self.assertEqual(router.choose("例", v, strong), [])
            self.assertTrue(router.choose("多次元配列の例", v, strong))
            router.competitors = None
        router.scope[0] = 1.0
        router.coef = np.array([[4.0, 5.0, 0.0, 0.0, 0.0]])
        self.assertEqual([h for h, _ in router.choose("例", v, scores)], [RUST, NUMPY])
        router.coef[0, 0] = 14.0
        self.assertEqual(router.choose("例", v, scores), [(NUMPY, 0.0)])
        self.assertTrue(np.allclose(router.shift_norm(RUST, v), 1.0))
        router.shifts[1] = [-2, 0]
        with self.assertRaises(ValueError):
            router.shift_norm(RUST, v)

    def test_product_and_identifier_exclusion_from_character_weights(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from routing import tokens
        self.assertEqual(tokens("NumPyで配列を作りたい"), tokens("配列を作りたい"))
        self.assertEqual(tokens("Rustで処理をしたい"), tokens("処理をしたい"))


class ProtocolTests(unittest.TestCase):
    def test_bounded_local_bonus(self):
        def needs(*scores):
            return intent_client.competitive({"hits": [dict(score=v) for v in scores]})

        self.assertTrue(needs(9, 8, 7.8))
        self.assertTrue(needs(0.3, 0))
        self.assertFalse(needs(4, 3, 2, 1))
        self.assertTrue(needs(0, 1))
        with self.assertRaises(ValueError):
            intent_client.competitive({"hits": [None]})

    def test_unnamed_queries_remain_local_and_archive_bound(self):
        import os
        import tempfile
        from contextlib import closing

        from katala_web_research import rustxng
        from katala_web_research.archive import Archive
        from katala_web_research.models import PageSnapshot, SearchResult

        q = "配列の要素の数を数えたい"
        links = ["https://numpy.org/doc/stable/count.html", "https://doc.rust-lang.org/std/iter/index.html"]
        data = {"mode": "intent36", "hits": [dict(url=u, score=2 - i) for i, u in enumerate(links)]}
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"KWR_FUSED": "intent36", "KWR_INTENT_SOCKET": "local"}, clear=True),
        ):
            path = Path(tmp) / "archive.db"
            with closing(Archive(path)) as db:
                for u in links:
                    db.upsert_page(PageSnapshot(u, "archive title", "body", "docs", "2026"))
            with (
                patch.object(intent_client, "exchange", return_value=data) as exchange,
                patch.object(rustxng, "fetch") as fetch,
            ):
                result = rustxng.search(q, 1, path)
                exchange.assert_called_once_with("local", "", q)
                fetch.assert_not_called()
                self.assertEqual([r["url"] for r in result["results"]], links)
                self.assertEqual(result["results"][0]["source"], "intent36")
                self.assertFalse(result["external_attempted"])
                data["hits"][1]["score"] = 1.9
                fetch.return_value = [SearchResult(title="untrusted", url=links[1])]
                result = rustxng.search(q, 1, path)
                fetch.assert_called_once_with(1, q)
                self.assertEqual(result["results"][0]["url"], links[1])
                self.assertEqual(result["results"][0]["title"], "archive title")
                self.assertEqual(result["results"][0]["metadata"]["engine_ranks"]["rustxng"], 1)
            with self.assertRaises(ValueError):
                intent_client.resolve(path, "numpy", q, data, source="intent36")
            with self.assertRaises(ValueError):
                intent_client.resolve(path, "", q, dict(data, mode="intent35"), source="intent36")
            for u in (
                "https://numpy.org.example/doc/test",
                "https://other.invalid/",
                "https://numpy.org/doc/not-in-db",
            ):
                with self.assertRaises(ValueError):
                    intent_client.resolve(path, "", q, dict(data, hits=[dict(url=u, score=1)]), source="intent36")
