import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "scripts/p35"


class DeclarationTests(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import declarations

        self.lib = declarations

    def compare(self, q, types, ctx):
        ask = self.lib.requested(q, ctx)
        a, b = self.lib.match(ask, types)
        self.assertGreater(a, b)
        self.assertEqual([b, a], self.lib.match(ask, types[::-1]))

    def test_claims_come_from_the_declaration(self):
        parse = self.lib.numpy_declaration
        self.assertEqual(parse("item# property item.data# details"), "attribute")
        self.assertEqual(parse("item# attribute item.data# details"), "attribute")
        self.assertEqual(parse("item# method item.data(a)# details"), "method")
        self.assertEqual(parse("item# class item(a)# details"), "class")
        self.assertEqual(parse("item# item(a)# Examples use the method"), "function")
        self.assertEqual(parse("See the class page for details about the method"), "")
        self.assertEqual(parse("item# Some notes about an attribute. The call item() is used below."), "")

    def test_numpy(self):
        self.compare("読み取り専用の属性として値を参照したい", ["attribute", "method"], "numpy.org")
        self.compare("この配列のメソッドを使って形を変更したい", ["method", "function"], "numpy.org")
        self.compare("行列を作る独立した関数を調べたい", ["function", "class"], "numpy.org")
        self.compare("配列を保持するクラス自体の仕様が知りたい", ["class", "method"], "numpy.org")
        self.assertFalse(self.lib.requested("属性を指定してクラスを作るには", "numpy.org"))

    def test_rust_returns(self):
        h = "doc.rust-lang.org"
        self.compare("変換した結果を返す関数を呼びたい", ["function", "struct"], h)
        self.compare("変換を行う関数から返される型を調べたい", ["struct", "function"], h)
        self.compare("反復子の型を受け取って適合させるトレイトを実装したい", ["trait", "struct"], h)
        self.compare("入力を複製せず参照として借りるためのトレイトを実装したい", ["trait", "function"], h)

    def test_web(self):
        web = "developer.mozilla.org"
        self.compare("端末の状態が変わった瞬間にイベントを受け取りたい", ["event", "attribute"], web)
        self.compare("イベントの中のプロパティから新しい値を取り出したい", ["attribute", "event"], web)
        self.compare("映像の再生を開始するメソッドを呼びたい", ["method", "event"], web)
        self.assertEqual(self.lib.match("", ["method", "attribute"]), [0.0, 0.0])
