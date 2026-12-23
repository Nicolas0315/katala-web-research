import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/p35"))


class ContrastTests(unittest.TestCase):
    def test_rust(self):
        from operation_keys import key

        for q, expected in [
            ("百二十八ビットの符号なし整数型", "primitive.u128"),
            ("ゼロを格納できない十六ビットの符号なし整数型", "type.nonzerou16"),
            ("外部関数の符号付きと符号なし整数", ""),
            ("空の文字列を出力するマクロ", ""),
            ("コンパイルをエラーにするマクロ", "macro.compile_error"),
        ]:
            self.assertEqual(key(q, "doc.rust-lang.org"), expected, q)

    def test_command(self):
        from katala_web_research.goal_comparison import features

        q = "隔離環境の常駐サービスを停止したい"

        def score(path):
            return features(q, "https://docs.docker.com/reference/cli/" + path, 0)

        self.assertGreater(sum(score("sbx/daemon/stop/")[1:]), sum(score("sbx/stop/")[1:]))
        self.assertGreater(sum(score("sbx/stop/")[1:]), sum(score("docker/stop/")[1:]))

    def test_five_only_and_scope(self):
        from types import SimpleNamespace

        from katala_web_research.goal_comparison import compare, grams, reject

        hits = [
            SimpleNamespace(score=1 / (1 + i), url="https://docs.docker.com/reference/cli/" + p)
            for i, p in enumerate(["docker/stop", "sbx/stop", "other", "another", "third", "sbx/daemon/stop"])
        ]
        q = "隔離環境を停止したい"
        data = {
            "rank": [3.0, 0.5, 0.5, 0.0, 0.5, 0.0],
            "scope": dict.fromkeys(grams("架空の技術の使い方を知りたい"), -3.0),
        }
        compare(q, hits, data)
        self.assertTrue(hits[0].url.endswith("sbx/stop"))
        self.assertTrue(hits[-1].url.endswith("daemon/stop"))
        self.assertTrue(reject("架空の技術の使い方を知りたい", data))
        self.assertFalse(reject("配列を走査する", data))
        self.assertFalse(reject(q, None))

    def test_hierarchy(self):
        from operation_keys import matches

        host = "docs.docker.com"
        rows = [
            dict(url="https://docs.docker.com/reference/cli/" + p)
            for p in ("docker/stop/", "sbx/stop/", "sbx/daemon/stop/")
        ]
        self.assertEqual(matches("隔離環境のデーモンを停止したい", host, rows), [0.0, 0.0, 1.0])
        self.assertEqual(matches("隔離環境を停止したい", host, rows), [0.0, 1.0, 0.0])
