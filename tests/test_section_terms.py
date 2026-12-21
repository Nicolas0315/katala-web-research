import unittest

from katala_web_research.section_terms import tokens


class SectionTests(unittest.TestCase):
    def test_bilingual(self):
        self.assertTrue({"queues", "queue", "文字", "文字列", "配列"} <= tokens("Queues 文字列の配列"))

    def test_distinct_terms(self):
        self.assertEqual(tokens("位置 位置"), {"位置"})

    def test_boundary(self):
        self.assertNotIn("文字", tokens("文 字"))
