import unittest

from katala_web_research import page_context


class SectionTests(unittest.TestCase):
    def test_system_and_manual_intent(self):
        from katala_web_research import bilingual_sections as sections

        self.assertFalse(sections.matches("ブロックデバイスの割り込み要求を関数で処理したい"))
        self.assertFalse(sections.matches("組み込み機器で周辺機器の通信を監視したい"))
        self.assertTrue(sections.matches("マイコンの周辺機器を初期化したい"))
        self.assertTrue(sections.matches("トレイトを使ってブロックデバイスを扱いたい"))

    def test_system_operation_ignores_excluded_subject(self):
        from katala_web_research import bilingual_sections as sections

        self.assertFalse(sections.system_operation("ブロックデバイスではなく構造体の宣言方法を知りたい"))
        self.assertTrue(sections.system_operation("トレイトではなくブロックデバイスを調べたい"))

    def test_guard_preserves_primary(self):
        query = "多次元配列を文字列化したいがコピーを作成しないで済ませたい"
        self.assertTrue(page_context.resource(query).endswith("array2string.html"))
        self.assertFalse(page_context.resource("多次元配列を文字列化せず保存したい"))

    def test_independent_budgets(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from katala_web_research import bilingual_sections as sections

        with TemporaryDirectory() as d:
            path = Path(d) / "archive"
            with closing(sqlite3.connect(str(path) + ".sections")) as db, db:
                sections.initialize(db)
                for family in sections.FAMILIES:
                    for i in [0] * 12 + [1, 2]:
                        sections.add(db, family, "標準関数", family + str(i), "関数の使い方", {})
            result = sections.find(path, "関数の使い方を学びたい")
            self.assertEqual(len(result), 9)
            self.assertEqual(len({h.source for h in result[:3]}), 3)
            self.assertEqual(len({h.url for h in result}), 9)

    def test_missing_index(self):
        from pathlib import Path

        from katala_web_research import bilingual_sections as sections

        self.assertFalse(sections.find(Path("missing"), "型の定義"))

    def test_media_is_not_a_rust_error_request(self):
        from katala_web_research import examples

        self.assertFalse(examples.find(None, "録画中のエラー通知の原因を調べたい"))

    def test_changed_subject_or_destination(self):
        for text in (
            "配列ではなく文字列をファイルに保存したい",
            "配列をファイルに保存する代わりにメモリに保存したい",
            "データ型ではなくファイルのサイズを調べたい",
            "配列をファイルに保存せず、画像をファイルに保存したい",
            "データ型ではなくファイルのバイト数を知りたい",
        ):
            with self.subTest(text=text):
                self.assertFalse(page_context.resource(text))

    def test_semantic_passage_is_bound_to_row_and_url(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from katala_web_research import bilingual_sections as sections

        with TemporaryDirectory() as d:
            archive = Path(d) / "archive"
            url = "https://doc.rust-lang.org/rust-by-example/ja/asm.html"
            with closing(sqlite3.connect(str(archive) + ".sections")) as db, db:
                sections.initialize(db)
                for title in ("先頭", "オプション"):
                    sections.add(db, "lesson", title, url, "関数", {})
            self.assertTrue(sections.eligible(archive, "トレイトの実装例"))
            self.assertFalse(sections.find(archive, "トレイトの実装例"))
            self.assertEqual(sections.rerank(archive, [], {url: [0.9, "lesson", 2]})[0].title, "オプション")
            lexical = sections.find(archive, "関数")
            self.assertEqual(sections.rerank(archive, lexical, {url: [0.9, "lesson", 2]})[0].title, "オプション")
            self.assertFalse(sections.rerank(archive, [], {url + "x": [0.9, "lesson", 2]}))

    def test_closed_worker_falls_back(self):
        from unittest.mock import Mock, patch

        from katala_web_research import native_sections as native

        child = Mock()
        child.stdin.write.side_effect = BrokenPipeError
        child.stdin.close.side_effect = BrokenPipeError
        with patch.object(native, "_child", child), patch.dict("os.environ", KWR_SECTION_BINARY="/opt/kwr-local"):
            self.assertIsNone(native.request(primary=[]))
            self.assertIsNone(native._child)
            child.wait.assert_called_once()

    def test_data_record_is_not_a_language_specification(self):
        from katala_web_research import bilingual_sections
        from katala_web_research.models import SearchResult

        primary = [SearchResult("record", "https://numpy.org/doc/stable/")]
        extra = [SearchResult("char", "https://doc.rust-lang.org/reference/types/char.html")]
        self.assertIs(bilingual_sections.combine("レコード型の数値の集約仕様を確認したい", primary, extra), primary)

    def test_data_queries_skip_guide_insertion(self):
        from katala_web_research import bilingual_sections

        for text in ("欠損値を含む配列を合計する例を見たい", "構造化配列の型を知りたい", "多次元配列の実例を見たい"):
            self.assertTrue(bilingual_sections.data_operation(text))
        self.assertFalse(bilingual_sections.data_operation("Rustで欠損値を表現する"))
