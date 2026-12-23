import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "scripts/p35"


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Requires local index builder")
class CoverageTests(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            import operation_views

        self.np = np
        self.lib = operation_views

    def test_sources_complete_even_if_one_has_no_hint(self):
        urls = [f"https://{h}/a" for h in self.lib.MANUALS]
        docs = [dict(url=u, title="summary", summary="") for u in urls]
        data = [[dict(url=u, stamp="f", intents=[])] for u in urls]
        self.assertEqual(self.lib.aligned(docs, list(reversed(data))), [[] for u in urls])
        for bad in [
            data[:-1],
            data + [data[1]],
            [data[0] + data[1], *data[2:]],
            [[dict(data[0][0], intents=[0])], *data[1:]],
        ]:
            self.assertRaises(ValueError, self.lib.aligned, docs, bad)

    def test_avoid_injecting_the_wrong_receiver(self):
        r = dict(
            url="https://developer.mozilla.org/ja/docs/Web/API/Example/part",
            title="Example.part | MDN",
            path="ja/docs/Web/API/Example/part",
            summary="元の説明",
            intents=["値を読む"],
        )
        x, y = self.lib.views(r, {}, ["別の表現"], "attribute")
        self.assertIn("元の説明", x + y)
        self.assertIn("属性", x + y)
        self.assertNotIn("メソッド", x + y)
        self.assertIn("値を読む", x + y)

    def test_bad_matrix(self):
        f = self.lib.check
        m = self.np.eye(4, dtype=self.np.float16)
        f(m, 4, 4)
        for other in [m * 0, m.astype(self.np.float32), m[:3], m * float("nan"), m * 5]:
            self.assertRaises(ValueError, f, other, 4, 4)

    def test_views_must_have_matching_widths(self):
        k = self.np.zeros((2, 11))
        a = self.lib.separate(k[:, :8], 4)
        self.assertEqual(len(a), 2)
        self.assertEqual(a[0].shape, (2, 4))
        self.assertRaises(ValueError, self.lib.separate, k, 4)

    def test_manual_preserves_training_order_and_api_receives_new_notes(self):
        r = dict(
            url="https://doc.rust-lang.org/std/iter/struct.Example.html",
            title="Example",
            path="std/iter/struct.Example.html",
            summary="Summary",
            intents=["型の元の説明"],
        )
        view = dict(notes=["補足の目的"], action="長い手引きの短い要約", detail="条件")
        terms = ["補足の目的", "反復子の説明"]
        f = self.lib.screening_text
        text = f(r, terms, view)
        self.assertIn("反復子の説明", text)
        self.assertIn("型の元の説明", text)
        self.assertIn("補足の目的", text)
        for host in ("docs.docker.com", "docs.kernel.org"):
            manual = dict(r, url=f"https://{host}/setup")
            result = f(manual, terms, view)
            self.assertIn("反復子の説明", result)
            self.assertIn("型の元の説明", result)
            self.assertNotIn("補足の目的", result)
        self.assertRaises(ValueError, f, r, list(reversed(terms)), view)
