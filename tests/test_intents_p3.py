import unittest

from katala_web_research.japanese import profile


class SectionIntentTest(unittest.TestCase):
    def test_implicit_operation_precedes_generic_noun(self):
        for query, term in (
            ("nginxで接続数の少ないサーバーを優先", "upstream"),
            ("nginxのアクセスログのバッファ", "log"),
            ("nginxでプロキシ先の応答タイムアウト", "proxy"),
            ("Pythonの引数を固定したい", "functools"),
            ("Pythonでディレクトリを再帰的に走査", "os"),
            ("Pythonで数秒休止", "time"),
            ("Rustで複数のimplを定義", "method syntax"),
            ("Rustの文字列を明示的に複製", "ownership"),
            ("Reactで動画の再生と同期", "synchronizing with effects"),
            ("Reactの入力状態が消える", "preserving and resetting state"),
            ("JavaScriptの文字列を3回繰り返す", "repeat"),
            ("JavaScriptの最初の要素を取り出す", "shift"),
            ("JavaScriptでDOM要素を取り除く", "remove"),
            ("JavaScriptでキーを除いて値だけ取得", "values"),
            ("NumPyの全要素が1の行列", "ones"),
            ("FastAPIで非推奨の操作を指定", "path-operation-configuration"),
            ("Dockerでタグを外す", "rm"),
            ("Gitでリベース中にコミットを飛ばす", "rebase"),
        ):
            with self.subTest(query=query):
                self.assertEqual(profile(query)[2][:1], [term])
