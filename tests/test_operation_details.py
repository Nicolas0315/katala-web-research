import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "scripts/p35"


class DetailTests(unittest.TestCase):
    def order(self, host, a, b, qa, qb=None):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from facets import evidence
        pages = [{"path": a}, {"path": b}]
        self.assertGreater(*evidence(qa, host, pages), msg=qa)
        if qb:
            self.assertLess(*evidence(qb, host, pages), msg=qb)

    def test_interfaces(self):
        h = "docs.docker.com"
        self.order(
            h,
            "feature-web/config",
            "feature-cli/config",
            "コマンドを使わずに管理画面から状態を確認したい",
            "画面を使わず端末からコマンドで状態を確認したい",
        )
        self.order(
            h,
            "feature-web/create",
            "feature-api/create",
            "ウェブの管理画面から環境を作成したい",
            "アプリから呼び出すために利用可能なエンドポイントを知りたい",
        )
        self.order(
            h,
            "feature/configuration/methods",
            "feature/billing/methods",
            "隔離環境の設定値を確認したい",
            "クラウドでの支払い方法を選びたい",
        )
        self.order(h, "feature/local/setup", "feature/cloud/setup", "手元の環境での起動手順", "クラウド上での起動手順")

    def test_rust_direction_and_shape(self):
        h = "doc.rust-lang.org"
        self.order(
            h,
            "std/slice/struct.RSplit.html",
            "std/slice/struct.Split.html",
            "スライスを末尾側から分割したい",
            "スライスを先頭側から分割したい",
        )
        self.order(
            h,
            "std/slice/struct.Windows.html",
            "std/slice/struct.Chunks.html",
            "スライスを一つずつずらして重なりのある区間を取り出したい",
            "スライスを重ならない区間で取り出したい",
        )
        self.order(
            h,
            "std/str/fn.from_utf8.html",
            "std/str/fn.from_utf8_unchecked.html",
            "バイト列の妥当性を検査して文字列に直したい",
            "バイト列の検査を省略して文字列に直したい",
        )
        self.order(
            h,
            "std/io/trait.AsFd.html",
            "std/io/trait.AsRawFd.html",
            "ファイル記述子を寿命付きで借りたい",
            "生のファイル記述子を取り出したい",
        )

    def test_units(self):
        self.order(
            "numpy.org",
            "numpy.polynomial.legendre.Legendre.window",
            "numpy.polynomial.legendre.Legendre.domain",
            "多項式の定義域を移した先の区間を知りたい",
            "多項式の元の定義域を調べたい",
        )
        self.order(
            "numpy.org",
            "numpy.strings.isalpha",
            "numpy.strings.isdigit",
            "文字列の中身がすべて英字かを判定したい",
            "文字列が数字だけか判定したい",
        )
        self.order(
            "numpy.org",
            "numpy.strings.islower",
            "numpy.strings.isupper",
            "文字列が小文字だけか調べたい",
            "文字列が大文字だけか調べたい",
        )
        self.order(
            "numpy.org",
            "numpy.record.copy",
            "numpy.recarray.copy",
            "構造化配列のうち一件のレコードをコピーしたい",
            "レコード配列を丸ごとコピーしたい",
        )

    def test_receivers(self):
        h = "developer.mozilla.org"
        self.order(
            h,
            "Any/baseVal",
            "Any/animVal",
            "アニメーションを適用する前の基準値を知りたい",
            "アニメーションが反映された値を知りたい",
        )
        self.order(
            h,
            "HTMLLinkElement/disabled",
            "HTMLStyleElement/disabled",
            "外部スタイルシートを読み込むリンク要素で無効にする",
            "文書に埋め込んだスタイル要素で無効にする",
        )
        self.order(
            h,
            "AbstractRange/endOffset",
            "AbstractRange/endContainer",
            "範囲の終点がノード内の何文字目かを調べたい",
            "範囲の終了位置を含むノードを調べたい",
        )

    def test_linux(self):
        h = "docs.kernel.org"
        self.order(
            h,
            "process/guide",
            "admin-guide/manual",
            "カーネルに変更を提案する前にレビューの手順を確認したい",
            "システム管理者として設定を確認したい",
        )
        self.order(
            h,
            "networking/devlink/example",
            "networking/socket",
            "ネットワーク機器のファームウェアの版を確認したい",
            "ソケットからデータを送信したい",
        )
