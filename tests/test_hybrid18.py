import runpy
import unittest
from pathlib import Path

from katala_web_research import contrast
from katala_web_research.domain_offsets import OFFSETS
from katala_web_research.models import SearchResult


class HybridTests(unittest.TestCase):
    def test_specs(self):
        parse = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/p9/spec_index.py"))["excerpts"]
        self.assertEqual(
            parse("## 引数\n数値\nReturns\n文字列\nExamples:\nf(1)"),
            {"input": "数値", "output": "文字列", "example": "f(1)"},
        )
        self.assertEqual(parse("for example this is prose"), {})

    def test_specialization(self):
        self.assertTrue(all(len(d) == len(contrast.WEIGHTS) for d in OFFSETS.values()))
        hits = [SearchResult(url="https://example.org/", title="file", metadata={"engine_ranks": {}}) for _ in range(9)]
        self.assertEqual(contrast.apply("Pythonでファイルを開く", hits, {}, specialized=True), 4)
        self.assertIn("domain_score", hits[0].metadata)

    def test_fallback(self):
        h = SearchResult(url="https://example.org/", title="file", metadata={"engine_ranks": {}})
        self.assertEqual(contrast.apply("ファイルを開く", [h], {}, specialized=True), 0)
        self.assertNotIn("domain_score", h.metadata)

    def test_flattened_sections(self):
        parse = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/p9/spec_index.py"))["excerpts"]
        self.assertEqual(
            parse("pub fn f(x: u8) -> boolExpand descriptionText §Examples f(0)"),
            dict(input="x: u8", output="bool", example="f(0)"),
        )
        self.assertEqual(
            parse("Heading Parameters: a Returns: b Examples >>> f(a)"), dict(input="a", output="b", example=">>> f(a)")
        )
        self.assertEqual(parse("\x60\x60\x60sh\necho hello\n\x60\x60\x60"), dict(example="echo hello"))
