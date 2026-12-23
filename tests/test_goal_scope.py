import sys
import unittest
from pathlib import Path

from katala_web_research import intent_client

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/p35"))


class GoalTests(unittest.TestCase):
    def test_short_nouns(self):
        for q in ("多次元配列の軸の交換", "ソケットの所有権の移譲", "コンテナの実行履歴の消去"):
            self.assertTrue(intent_client.unnamed(q))
        self.assertFalse(intent_client.unnamed("明日の午後の予定"))

    def test_scope(self):
        self.assertTrue(intent_client.out_of_scope("自転車の空気圧を調べたい"))
        self.assertFalse(intent_client.out_of_scope("自転車の速度を配列に記録したい"))

    def test_output(self):
        from operation_units import bias

        def scores(host, query, *names):
            return bias(query, host, [{"url": "https://" + host + "/" + x} for x in names])

        a, b = scores(
            "numpy.org",
            "配列を直列化してバイト列で受け取りたい",
            "numpy.ndarray.dumps.html",
            "numpy.ndarray.tobytes.html",
        )
        self.assertGreater(a, b)
        a, b = scores(
            "docs.docker.com",
            "ボリュームの一覧表示",
            "reference/cli/docker/volume/ls/",
            "reference/cli/docker/image/ls/",
        )
        self.assertGreater(a, b)
        self.assertEqual(scores("numpy.org", "配列を表示したい", "numpy.array.html"), [0])

    def test_declaration_and_direction(self):
        from operation_units import bias

        def prefer(query, host, a, b):
            rows = [{"url": "https://" + host + "/" + x} for x in (a, b)]
            left, right = bias(query, host, rows)
            self.assertGreater(left, right)

        prefer("型の別名を使いたい", "doc.rust-lang.org", "std/io/type.Result.html", "std/result/enum.Result.html")
        prefer("バイトを復号したい", "numpy.org", "numpy.char.decode.html", "numpy.char.encode.html")
        prefer("キャッシュを削除したい", "docs.docker.com", "cache/prune/", "cache/")

    def test_insufficient_coverage(self):
        from types import SimpleNamespace

        hits = [SimpleNamespace(title="Widget", url="https://example.org", snippet="")]
        self.assertTrue(intent_client.unsupported_terms("Gadgetの設定を確認したい", hits))
        self.assertFalse(intent_client.unsupported_terms("widgetの設定を確認したい", hits))
        self.assertFalse(intent_client.unsupported_terms("設定を確認したい", hits))

    def test_family_and_sign_are_both_required(self):
        from operation_keys import key, matches, symbols

        host = "doc.rust-lang.org"
        rows = [{"url": "https://doc.rust-lang.org/std/num/type.NonZero" + t + ".html"} for t in ["I32", "U32"]]
        q = "符号なしの三十二ビットでゼロを取らない整数を使いたい"
        self.assertEqual(matches(q, host, rows), [0, 1])
        self.assertEqual(symbols(rows, host)[key(q, host)], [1])
        self.assertFalse(key(q.replace("符号なし", "符号付きと符号なし"), host))
        self.assertFalse(key(q, "numpy.org"))
        self.assertFalse(key("分散と中央値を比較する", "numpy.org"))

    def test_arithmetic_and_output_directions(self):
        from operation_keys import key

        self.assertEqual(key("配列の内積", "numpy.org"), "inner")
        self.assertEqual(key("配列の外積", "numpy.org"), "outer")
        self.assertEqual(key("外部関数の符号なし短整数", "doc.rust-lang.org"), "type.c_ushort")
        self.assertEqual(key("外部関数の符号付き長整数", "doc.rust-lang.org"), "type.c_long")
        self.assertFalse(key("コンテナのサブコマンドを一覧表示", "docs.docker.com"))
