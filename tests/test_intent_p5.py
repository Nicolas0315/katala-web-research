import unittest

from katala_web_research import operations
from katala_web_research.japanese import profile


class IntentTests(unittest.TestCase):
    def test_discovery_is_a_lookup_unless_followed_by_a_change(self):
        for query in ("Dockerで停止中のコンテナだけを見つけたい", "Dockerでコンテナのみを探したい"):
            self.assertTrue(operations.read_only(query))
            self.assertEqual(operations.docker_target(query), "container/ls")
            self.assertFalse(operations.read_only(query + "。見つけたら削除する"))

    def test_negated_change_and_passive_state(self):
        for query in (
            "Dockerの停止したコンテナを列挙する",
            "Dockerでボリュームは削除するのではなく一覧だけ",
            "Dockerで消去前にイメージ名を確認",
            "Dockerで停止させずにコンテナの状態を見る",
            "Dockerで不要なイメージの削除候補を表示",
            "Dockerで一覧を出したい。pruneは実行しない",
            "Gitで変更したファイルを表示",
            "Dockerでネットワークを切断しないで確認",
        ):
            with self.subTest(query=query):
                self.assertTrue(operations.read_only(query))

    def test_positive_change_survives_other_negation(self):
        for query in (
            "Dockerで一覧から選択して停止する",
            "Dockerでボリュームは削除せず、一覧のコンテナを消す",
            "Dockerで確認後にネットワークを切断",
            "Dockerでログを見た後にコンテナを再起動する",
            "Dockerで確認せずボリュームを破棄",
            "Gitで削除方法を確認",
            "Dockerでコンテナを止める手順を知りたい",
        ):
            with self.subTest(query=query):
                self.assertFalse(operations.read_only(query))

    def test_focus_of_lookup(self):
        for query, target in (
            ("Dockerでコンテナではなくイメージを一覧", "image/ls"),
            ("Dockerでボリュームを削除せず、コンテナを一覧", "container/ls"),
            ("Dockerでコンテナを停止せず、ログを見る", "container/logs"),
            ("Dockerで未使用のネットワークを消さず、名前を列挙", "network/ls"),
            ("Docker Composeでサービスごとに利用するイメージを一覧", "compose/images"),
            ("Dockerで削除したくないボリュームの詳細を確認", "volume/inspect"),
        ):
            with self.subTest(query=query):
                self.assertEqual(operations.docker_target(query), target)

    def test_lexical_scope(self):
        for query, expected in (
            ("CargoでGitから依存クレートを指定", "specifying-dependencies"),
            ("Rustでスコープ終了前にリソースを破棄", "drop"),
            ("Gitでファイルを変更せずコミット内の内容を見る", "show"),
            ("JavaScriptで要素の前にHTMLを挿入", "insertadjacenthtml"),
            ("JavaScriptで属性を変更せず、配列をその場でソート", "sort"),
            ("JavaScriptで配列を変更せず、降順にソート", "tosorted"),
            ("JavaScriptで配列を逆順にせずに並べ替える", "sort"),
            ("JavaScriptでコピーせずにその場で逆順にする", "reverse"),
            ("NumPyで二次元の格子座標を一次元配列から作る", "meshgrid"),
            ("NumPyでソート済みの挿入位置を二分探索", "searchsorted"),
        ):
            with self.subTest(query=query):
                self.assertEqual(profile(query)[2][:1], [expected])

    def test_missing_values_modify_reduction_only(self):
        for noun, operation in (
            ("標準偏差", "std"),
            ("分散", "var"),
            ("中央値", "median"),
            ("累積和", "cumsum"),
            ("最小値の添字", "argmin"),
            ("最大値", "max"),
            ("総積", "prod"),
        ):
            for qualifier, prefix in (("欠損を除いた", "nan"), ("NaNを無視しない", "")):
                with self.subTest(noun=noun, qualifier=qualifier):
                    terms = profile("NumPyで" + qualifier + noun)[2]
                    self.assertEqual(terms[:1], [prefix + operation])
                    self.assertNotIn(operation if prefix else "nan" + operation, terms)

    def test_axis_and_operation(self):
        for axis, split, stack in (
            ("行方向", "vsplit", "vstack"),
            ("列方向", "hsplit", "hstack"),
            ("奥行き方向", "dsplit", "dstack"),
        ):
            for operation, name in (("分割する", split), ("結合する", stack)):
                with self.subTest(axis=axis, operation=operation):
                    self.assertEqual(profile("NumPyで配列を" + axis + "に" + operation)[2][:1], [name])

    def test_operation_variants(self):
        for query, expected in (
            ("NumPyで全件ソートせず下位の値を選ぶ", "partition"),
            ("NumPyで全件ソートせず上位の添字を選ぶ", "argpartition"),
            ("NumPyで欠損を無視せず平均を計算", "mean"),
            ("NumPyで平均を求める際NaNを飛ばす", "nanmean"),
            ("NumPyでNaNを0で埋める", "nan_to_num"),
            ("NumPyで一次元を三次元に変形", "reshape"),
            ("JavaScriptの配列同士を連結", "concat"),
            ("Reactでdispatch後の状態", "usereducer"),
            ("Reactでクリック時に関数を実行", "responding to events"),
            ("LinuxでCPU数の起動時上限", "kernel-parameters"),
            ("Pythonで名前付きのタプルを定義", "collections"),
            ("Dockerで実行中コンテナに環境変数を追加してコマンドを実行", "exec"),
        ):
            with self.subTest(query=query):
                self.assertEqual(profile(query)[2][:1], [expected])

    def test_terminal_punctuation_keeps_copy_intent(self):
        for ending in ("。", "？", "！", "。 "):
            with self.subTest(ending=ending):
                self.assertEqual(profile("JavaScriptで元の配列を変更せずソートする" + ending)[2][0], "tosorted")

    def test_form_validation_and_join_intents(self):
        for question, method in (
            ("フォームを検証せずに送信", "submit"),
            ("フォームをバリデーションしないで送信", "submit"),
            ("フォームを検証して送信", "requestsubmit"),
            ("配列をカンマ区切りで連結", "join"),
            ("配列の要素を結合して文字列にする", "join"),
            ("複数の配列を結合して新しい配列にする", "concat"),
        ):
            with self.subTest(question=question):
                self.assertEqual(profile("JavaScriptで" + question)[2][0], method)

    def test_follow_up_does_not_erase_array_operation(self):
        query = "JavaScriptで元の配列を変更せずにソートする。方法を知りたい"
        self.assertEqual(profile(query)[2][0], "tosorted")

    def test_extremum_positions_precede_values(self):
        for noun, op in (("最大", "max"), ("最小", "min")):
            for qualifier, prefix in (("", ""), ("NaNを無視して", "nan")):
                for kind in ("位置", "添字", "インデックス"):
                    query = f"NumPyで{qualifier}{noun}の値の{kind}を求める"
                    with self.subTest(query=query):
                        self.assertEqual(profile(query)[2][0], prefix + "arg" + op)
                        self.assertNotIn(prefix + op, profile(query)[2])

    def test_negated_ongoing_states(self):
        query = "Dockerで停止していないコンテナを一覧表示"
        self.assertEqual(operations.docker_target(query), "container/ls")
        self.assertTrue(operations.read_only("Gitで変更していないファイルを一覧表示"))
        self.assertFalse(operations.read_only("Dockerで停止していないコンテナを一覧から選択し削除する"))
