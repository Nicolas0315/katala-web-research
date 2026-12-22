import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from katala_web_research import focus, neural
from katala_web_research.archive import Archive
from katala_web_research.models import PageSnapshot, SearchResult


class FocusTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "db"
        self.urls = [
            focus.api_intent.ROOT + "Range/cloneContents",
            focus.api_intent.ROOT + "Document/createElement",
            "https://doc.rust-lang.org/std/fs/struct.File.html",
            "https://numpy.org/doc/stable/reference/generated/numpy.ma.mean.html",
        ]
        with closing(Archive(self.path)) as db:
            for u in self.urls:
                db.upsert_page(PageSnapshot(u, "Title", "body", "test", "now"))

    def test_disambiguate(self):
        with closing(Archive(self.path, read_only=True)) as db:
            self.assertEqual([x.url for x in focus.retrieve(db, "mdn", "文書の範囲を複製")], [self.urls[0]])
            self.assertFalse(focus.retrieve(db, "mdn", "文書の範囲"))

    def test_bilingual(self):
        with closing(Archive(self.path, read_only=True)) as db:
            self.assertEqual(focus.retrieve(db, "numpy", "マスク付き平均")[0].url, self.urls[3])
            self.assertEqual(focus.retrieve(db, "rust", "ファイル")[0].url, self.urls[2])
            self.assertFalse(focus.retrieve(db, "rust", "マスク"))

    def test_snapshot(self):
        focus.warm(self.path)
        rows = [[self.urls[0], 0.5, None], ["https://absent.invalid", 0.2, None]]
        self.assertEqual(neural.resolve_pair(self.path, rows), neural.resolve_pair(self.path, rows, prepared=True))
        with closing(Archive(self.path)) as db:
            db.upsert_page(PageSnapshot(self.urls[0], "Updated", "new", "test", "later"))
            self.assertIsNone(focus.projection(self.path))
        self.assertEqual(neural.resolve_pair(self.path, rows, prepared=True)[0][0].title, "Updated")

    def test_budget(self):
        hits = [SearchResult(url=str(i), title="", metadata={"engine_ranks": {"x": i + 1}}) for i in range(90)]
        hits[-1].metadata["focus_bonus"] = 9
        selected = focus.reserve(hits)
        self.assertIn(hits[-1], selected)
        self.assertEqual(len({h.url for h in selected}), 64)
