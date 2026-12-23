import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "scripts/p35"


class SourceRouteTests(unittest.TestCase):
    def test_only_explicit_local_rust_redirects(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from reference import redirects

        root = "https://doc.rust-lang.org/std/"
        body = "pub struct Guard Expansion"
        rows = {root + "sync/struct.Guard.html": body, root + "other/struct.Guard.html": body}
        source = root + "sync/alias/struct.Guard.html"
        rows[source] = "Redirecting to ../struct.Guard.html..."
        for i, value in enumerate(
            (
                "Redirecting to ../../no/struct.Guard.html...",
                "Redirecting to //example.org/struct.Guard.html...",
                "Redirecting to ../sync/alias/struct.Guard.html...",
                "Redirecting to ../sync/struct.Guard.html... unrelated",
                "Redirecting to ../sync/struct.Guard.html#method.test...",
            )
        ):
            rows[root + f"other/{i}.html"] = value
        self.assertEqual(redirects(rows), {source: root + "sync/struct.Guard.html"})

    def test_explicitly_requesting_experimental_lock_semantics(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from reference import edition
        docs = [{"url": "std/sync/struct.Test.html"}, {"url": "std/sync/nonpoison/struct.Test.html"}]
        self.assertEqual(edition("パニックが起きてもロックを汚染しない型", docs, [False, True]), [0, 0])

        stable, competing = edition("読み取り用のガードを取得する", docs, [False, True], expanded=True)
        self.assertLess(competing, edition("読み取り用のガードを取得する", docs, [False, True])[1])
        self.assertEqual(stable, 0)
        self.assertEqual(edition("ロックの汚染を防ぐ", docs, [False, True], expanded=True), [0, 0])

    def test_call_trait_conditions_do_not_leak_to_unrelated_iterators(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from facets import evidence
        rows = [
            dict(path="std/ops/trait." + x + ".html")
            for x in ("Fn", "FnMut", "FnOnce", "AsyncFn", "AsyncFnMut", "AsyncFnOnce")
        ]

        def lead(q):
            scores = evidence(q, "doc.rust-lang.org", rows)
            self.assertEqual(scores.count(max(scores)), 1)
            return scores.index(max(scores))

        self.assertEqual(lead("捕捉した変数を変えずにクロージャを繰り返し呼びたい"), 0)
        self.assertEqual(lead("環境を変更できるクロージャを何度も実行したい"), 1)
        self.assertEqual(lead("一回だけ使えるクロージャでも受け付けたい"), 2)
        self.assertEqual(lead("非同期のクロージャを何度でも状態を変えずに呼ぶ"), 3)
        self.assertEqual(lead("内部状態を更新する非同期クロージャを繰り返し使う"), 4)
        self.assertEqual(lead("非同期のクロージャを一度きりで実行したい"), 5)
        self.assertEqual(evidence("一定間隔で値を返す反復子を作る", "doc.rust-lang.org", rows), [0] * 6)


class CommandTests(unittest.TestCase):
    @staticmethod
    def rate(q, paths):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from facets import evidence

        docs = [dict(path="reference/cli/" + x) for x in paths]
        return evidence(q, "docs.docker.com", docs)

    def test_action_and_target_are_both_relevant(self):
        prefix = "docker/volume/"
        operations = [prefix + op for op in ["rm", "prune", "ls", "inspect"]] + ["docker/network/ls"]
        for i, q in enumerate(
            (
                "名前で指定したボリュームを削除したい",
                "使われていないボリュームをまとめて消したい",
                "端末からボリュームの一覧が見たい",
                "ボリュームを一つ選び詳細情報を確認したい",
            )
        ):
            with self.subTest(q=q):
                scores = self.rate(q, operations)
                self.assertEqual(scores.index(max(scores)), i)
                self.assertGreater(max(scores), min(scores))
                self.assertEqual(scores.count(max(scores)), 1)

    def test_listing_unused_objects_does_not_request_pruning(self):
        scores = self.rate("未使用のボリュームを一覧にする", ["docker/volume/prune", "docker/volume/ls"])
        self.assertGreater(scores[1], scores[0])
        actions = self.rate("対象を起動してから停止したい", ["docker/container/start", "docker/container/stop"])
        self.assertEqual(actions[0], actions[1])

    def test_exclude_negation_and_opposite_directions(self):
        for terms, verbs in (
            (
                ("レジストリにイメージをアップロードしたい", "レジストリのイメージを手元にダウンロードしたい"),
                ["image/push", "image/pull"],
            ),
            (("設定をファイルに書き出す", "設定をファイルから取り込む"), ["plugin/export", "plugin/import"]),
            (("対象を起動したい", "対象を一旦停止する"), ["container/start", "container/stop"]),
            (("拡張機能を有効にする", "拡張機能を無効にする"), ["plugin/enable", "plugin/disable"]),
        ):
            for target, term in enumerate(terms):
                a = self.rate(term, ["docker/" + v for v in verbs])
                self.assertGreater(a[target], a[1 - target], term)
        for q in (
            "対象を削除せずに残したい",
            "対象を削除しないで確認したい",
            "設定の削除方法をコマンドを使わずに調べたい",
        ):
            remove, other = self.rate(q, ["docker/plugin/rm", "docker/plugin/inspect"])
            self.assertLessEqual(remove, other)


class ManualTests(unittest.TestCase):
    @staticmethod
    def rate(q, *paths):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from facets import evaluate, manual_signals
        return evaluate("docs.docker.com", [dict(path=p) for p in paths], manual_signals(q))

    def test_subject_is_independent_of_the_delivery_channel(self):
        for target in ("sandboxes", "sandboxes-web", "sandboxes-api", "sandboxes-cli"):
            a, b = self.rate("隔離環境でエージェントを動かしたい", target + "/guide", "ai/gordon")
            self.assertGreater(a, b)
        a, b = self.rate("対話型のアシスタントにコンテナを操作してもらう", "ai/gordon", "sandboxes")
        self.assertGreater(a, b)

    def test_images_and_organizational_settings_have_separate_context(self):
        a, b = self.rate("強化されたイメージの入手方法を確認したい", "dhi/catalog", "scout")
        self.assertGreater(a, b)
        manual, plan = self.rate("強化イメージの利用料金を知りたい", "dhi", "subscription-billing/plans/dhi")
        self.assertEqual(manual, plan)
        self.assertEqual(self.rate("コンテナの監視を強化したい", "dhi/catalog", "scout"), [0, 0])
        a, b = self.rate("組織全体でエージェントの利用規則を管理したい", "ai-governance", "accounts")
        self.assertGreater(a, b)

    def test_schema_has_a_cost_only_for_interactive_requests(self):
        for q in ("管理画面で一覧を表示したい", "コンテナを移行する手順が知りたい"):
            a, b = self.rate(q, "reference/api/example/latest/schemas", "desktop")
            self.assertLess(a, b)
        for q in ("エンドポイントの引数を調べたい", "一覧画面で使う応答のスキーマを確認したい", "配列の色を設定する"):
            self.assertEqual(self.rate(q, "reference/api/example/latest/schemas", "desktop"), [0, 0])


class QualifierTests(unittest.TestCase):
    def test_mask_type_aliases_are_both_distinct_from_hidden_values(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from facets import contrast

        choices = [dict(path=f"numpy.ma.{name}.html") for name in ("isMA", "isMaskedArray", "is_masked")]
        a, b, hidden = contrast("マスク付き配列かどうかを判定したい", "numpy.org", choices)
        self.assertEqual(a, b)
        self.assertGreater(a, hidden)

    def test_opposite_results_and_unspecified_result(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from facets import contrast
        for domain, a, b, yes, no, neutral in (
            (
                "doc.rust-lang.org",
                "std/ptr/fn.null_mut.html",
                "std/ptr/fn.null.html",
                "可変ポインタを初期化する",
                "読み取り専用のポインターを用意する",
                "ポインターを作る",
            ),
            (
                "doc.rust-lang.org",
                "std/str/struct.MatchIndices.html",
                "std/str/struct.Matches.html",
                "文字列の中で一致した部分と開始位置を取得したい",
                "文字列を検索して一致する部分だけを返してほしい",
                "文字列の一致を調べる",
            ),
            (
                "doc.rust-lang.org",
                "std/slice/struct.ArrayWindows.html",
                "std/slice/struct.Windows.html",
                "スライスから固定長配列をずらして返す反復子を得たい",
                "スライスから実行時に決めた幅で重なる区間を得たい",
                "スライスを滑らせて重なりのある区間をたどりたい",
            ),
            (
                "numpy.org",
                "numpy.ma.isMaskedArray.html",
                "numpy.ma.is_masked.html",
                "引数がマスクされた配列の型か判定したい",
                "マスクで隠された要素が一つでもあるか確認する",
                "配列のマスクの情報を読みたい",
            ),
            (
                "developer.mozilla.org",
                "DOMMatrix/skewXSelf",
                "DOMMatrix/skewYSelf",
                "行列に横方向の傾きを加えたい",
                "行列を縦方向にせん断する",
                "行列を縦方向と横方向に変形したい",
            ),
            (
                "developer.mozilla.org",
                "Window/scrollX",
                "Window/scrollY",
                "横軸のスクロール量を取得する",
                "画面のスクロール位置を垂直方向で測りたい",
                "スクロールの座標を読む",
            ),
        ):
            docs = [dict(path=a), dict(path=b)]
            for case in (yes, no, neutral):
                with self.subTest(case=case):
                    x, y = contrast(case, domain, docs)
                    if case == yes:
                        self.assertGreater(x, y)
                    elif case == no:
                        self.assertGreater(y, x)
                    else:
                        self.assertEqual(x, y)
