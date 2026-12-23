import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/p35"))


class RetrievalTests(unittest.TestCase):
    def test_equivalence(self):
        from katala_web_research.page_aliases import identity

        root = "https://numpy.org/doc/stable/reference/generated/numpy.ma."
        text = "ma.masked_array.mean " * 8
        upper = text.replace("masked_array", "MaskedArray")
        a = identity(root + "masked_array.mean.html", text)
        self.assertEqual(a, identity(root + "MaskedArray.mean.html", upper))
        self.assertNotEqual(a, identity(root + "MaskedArray.mean.html", upper + "extra"))
        self.assertNotEqual(a, identity(root + "MaskedArray.max.html", upper))

    def test_context(self):
        from katala_web_research.goal_comparison import grams, reject
        from katala_web_research.intent_client import unnamed

        for q in ["多項式の係数の加算", "推論モデルの対話実行", "コンパイラによるロックの静的検査"]:
            self.assertTrue(unnamed(q))
            self.assertFalse(reject(q, {"scope": dict.fromkeys(grams(q), -4)}))

    def test_command(self):
        from operation_keys import key
        from purpose_paths import docker_family, path_bonus

        self.assertEqual(key("隔離環境を停止せずに使いたい", "docs.docker.com"), "")
        self.assertEqual(key("標準エラーに改行を付けず書き込みたい", "doc.rust-lang.org"), "macro.eprint")
        q = "強化イメージの構築記録を調べたい"
        self.assertEqual(docker_family(q), "dhi")
        root = "https://docs.docker.com/reference/cli/docker/"
        rows = [dict(url=root + p) for p in ["dhi/customization/build/logs/", "build/logs/", "dhi/"]]
        x = path_bonus(q, rows)
        self.assertGreater(x[0], max(x[1:]))
        self.assertFalse(docker_family("画像を編集したい"))
