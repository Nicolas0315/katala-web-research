import json
import runpy
import tempfile
import unittest
from pathlib import Path

from katala_web_research import adapter, definitions, pairwise
from katala_web_research.models import SearchResult


class SearchTests(unittest.TestCase):
    def test_definitions(self):
        terms = definitions.extract(
            "https://docs.python.org/3/library/test.html",
            "",
            "@ functools. singledispatch ¶\nlib.foo(x, *, strict=False) ¶",
        )
        self.assertEqual(terms["functools.singledispatch"], 5)
        self.assertEqual(terms["strict"], 1)
        self.assertEqual(terms["foo"], 4)
        self.assertEqual(
            definitions.extract("https://nginx.org/en/docs/http/example.html", "", "| Syntax: | proxy_buffering on; |"),
            {"proxy_buffering": 5},
        )

    def test_unseen(self):
        validate = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/unseen-pages.py"))["validate"]
        first = dict(query="別の質問", id="a", gold=["https://docs.python.org/ja/3/library/functions.html"])
        second = dict(query="ＰＹＴＨＯＮ", id="b", gold=["https://docs.python.org/3/builtins/functions.html#zip"])
        with self.assertRaises(ValueError):
            validate([first], [second])
        second["gold"] = ["https://docs.python.org/3/library/os.html"]
        validate([first], [second])
        with self.assertRaises(ValueError):
            validate([second], [dict(first, query="python?")])

    def test_adapter_and_mining(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("optional semantic dependencies")
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            np.save(d / "adapter.npy", np.zeros((384, 384), np.float32))
            q = adapter.adapt(np.ones(384), adapter.load(d))
            self.assertAlmostEqual(float(np.linalg.norm(q)), 1)
            np.save(d / "adapter.npy", np.zeros((2, 2), np.float32))
            with self.assertRaises(ValueError):
                adapter.load(d)
            hits = [
                SearchResult(title=str(i), url="https://git-scm.com/docs/git-" + str(i)).to_dict() for i in range(12)
            ]
            label = dict(query="Gitの履歴", gold=[hits[0]["url"], hits[1]["url"]])
            (d / "input").write_text(json.dumps([label, hits]))
            pairwise.fit(d / "input", d / "model", mine=True)
            self.assertEqual(json.loads((d / "model").read_text())["mined"], 10)
