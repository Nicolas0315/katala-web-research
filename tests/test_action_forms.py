import unittest

from katala_web_research.intent_client import unnamed


class ImplicitActionTests(unittest.TestCase):
    def test_common_goal_forms(self):
        for text in (
            "配列の各行を降順に整列する",
            "配列から偶数だけを残す",
            "設定済みの上限値を一時的に変える。",
            "指定した範囲の要素を選ぶ",
            "動画の音量の変化を検出",
            "配列の要素数を確認",
            "既存の全コンテナの一覧表示",
            "未処理の通知をまとめて読み取る",
            "値を指定した桁で丸める",
            "スレッド間の通信処理を実装",
            "圧縮された資料を別の機械へ転送",
            "複数の構成をまとめてビルド",
            "配列から指定の行を複製",
            "複数の乱数列の生成",
            "保存した観測データの可視化",
            "通信経路ごとの負荷の計測。",
            "巨大な行列の正規化",
            "配列の要素への読み取り専用のアクセス",
            "リソースを作成した後の自動解放",
            "ウェブページで発生した例外の追跡",
        ):
            with self.subTest(text=text):
                self.assertTrue(unnamed(text))

    def test_targets_still_exclude_non_tasks_identifiers_and_paths(self):
        for text in (
            "多次元配列の一般的な説明",
            "特定の値を含む配列",
            "設定を変更した理由",
            "任意の処理を実行する仕組み",
            "削除を停止したのは昨日です",
            "配列を作成します",
            "ドキュメントを確認した",
            "最初に実行する手続きの意味",
            "状態についてのメモ",
            "複数の座標の変化",
            "識別子の生成について",
            "画面の可視化に関する制約",
            "テーブルの値の正規化の意味",
            "npで疑似乱数の生成",
            "一覧を表示",
            "git の枝を一覧表示する",
            "データを/tmp に保存する",
            "変数を記録\n設定を確認する",
            "ｎｐの平均を取得する",
            "配列の要素を削除するかどうかは未定",
        ):
            with self.subTest(text=text):
                self.assertFalse(unnamed(text))
