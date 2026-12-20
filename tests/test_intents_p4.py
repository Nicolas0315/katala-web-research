import unittest

from katala_web_research.japanese import profile


class OperationIntentTest(unittest.TestCase):
    def test_operations_on_the_same_object(self):
        for stem, operations in (
            ("Dockerの未使用ネットワーク", (("を一覧", "ls"), ("を削除", "prune"))),
            ("Dockerでネットワーク", (("に参加中のコンテナを確認", "inspect"), ("を一覧", "ls"))),
            ("JavaScriptで配列を", (("その場で逆順に", "reverse"), ("変更せず逆順に", "toreversed"))),
            ("JavaScriptで末尾から条件に合う", (("値を探す", "findlast"), ("位置を探す", "findlastindex"))),
            ("JavaScriptで文字列の", (("先頭の空白を除去", "trimstart"), ("末尾の空白を除去", "trimend"))),
            ("NumPyでNaNと無限大を", (("値に置換", "nan_to_num"), ("判別", "isinf"))),
        ):
            for action, term in operations:
                with self.subTest(query=stem + action):
                    self.assertEqual(profile(stem + action)[2][0], term)

    def test_specific_intent_precedes_subject(self):
        for query, term in (
            ("Gitのタグのソート順", "tag"),
            ("Rustでワーカーの終了を待機", "graceful shutdown"),
            ("Cargoで公開API変更の互換性", "semver"),
            ("ReactのIDの接頭辞", "useid"),
            ("ReactのuseCallbackやuseMemo", "usecallback"),
            ("Pythonで依存順に並べる", "graphlib"),
            ("Pythonで動的なインポート", "importlib"),
            ("nginxで送信元IPから国を判定", "geoip"),
            ("Kubernetesでコンテナランタイムの選択", "runtime-class"),
            ("Linuxでユーザー別の名前空間数の上限", "user"),
            ("Tokioのタスクスケジューラ", "async"),
            ("FastAPIの追加のレスポンスを定義", "additional-responses"),
            ("NumPyで連立方程式の最小二乗解", "linalg.lstsq"),
        ):
            with self.subTest(query=query):
                self.assertEqual(profile(query)[2][:1], [term])

    def test_copy_and_in_place_are_distinct(self):
        for action, mutating, copying in (
            ("逆順にする", "reverse", "toreversed"),
            ("昇順にソートする", "sort", "tosorted"),
            ("要素を途中に挿入する", "splice", "tospliced"),
        ):
            for qualifier, expected, excluded in (
                ("配列自体を破壊的に", mutating, copying),
                ("元の配列を変更しないで", copying, mutating),
                ("元データを保持したまま", copying, mutating),
            ):
                with self.subTest(action=action, qualifier=qualifier):
                    terms = profile("JavaScriptで" + qualifier + action)[2]
                    self.assertEqual(terms[:1], [expected])
                    self.assertNotIn(excluded, terms)

    def test_direction_and_scope(self):
        for query, term in (
            ("NumPyで行列の上側の三角部分を0にする", "tril"),
            ("NumPyで対角線の上側だけを残す", "triu"),
            ("NumPyで一次元の添字を座標に変換", "unravel_index"),
            ("NumPyで複数の座標を一次元の添字に変換", "ravel_multi_index"),
            ("NumPyで等分できないときの配列分割", "array_split"),
            ("NumPyの平坦化したコピーを作る", "flatten"),
            ("NumPyで配列をコピーせず平坦に", "ravel"),
            ("JavaScriptでコードポイントから文字列を作る", "fromcodepoint"),
            ("JavaScriptで先頭のコードポイントを読む", "codepointat"),
            ("JavaScriptで属性の有無を切り替える", "toggleattribute"),
            ("JavaScriptで親の子ノードを一括で入れ替える", "replacechildren"),
            ("JavaScriptで同じ配列の中でコピーする", "copywithin"),
            ("Pythonの関数のソースを表示", "inspect"),
            ("Gitでブランチに含まれるコミットの履歴を見る", "log"),
            ("Gitでコミットを含むブランチを探す", "branch"),
            ("Dockerでtarファイルからイメージを生成", "import"),
            ("Reactで子要素を数える", "children"),
            ("FastAPIでクエリの非推奨指定", "query-params-str-validations"),
            ("Linuxでシリアルコンソールを有効化", "serial-console"),
        ):
            with self.subTest(query=query):
                self.assertEqual(profile(query)[2][:1], [term])

    def test_future_report_and_copy_receivers(self):
        self.assertEqual(profile("Cargoで将来の非互換レポートを表示したい")[2][0], "report")
        self.assertEqual(profile("JavaScriptで元のDOMを変更せず子要素を置き換える")[2][0], "replacechild")
        self.assertEqual(profile("JavaScriptで元の配列を変更せず要素を置き換える")[2][0], "with")
