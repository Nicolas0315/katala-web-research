import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from katala_web_research import rustxng as rx
from katala_web_research.models import PageSnapshot


class JapaneseSearch(unittest.TestCase):
    def test_terms_inside_sentence(self):
        self.assertIn("useEffect", " ".join(rx.expand("ReactのuseEffectで副作用")))
        self.assertIn("volume", " ".join(rx.expand("Dockerでボリュームを使う")))
        self.assertIn("Array.map", " ".join(rx.expand("配列にArray.mapを適用")))

    @patch.object(rx, "fetch", return_value=[])
    def test_domain_and_command(self, fetch):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "db.sqlite"
            with rx.closing(rx.Archive(path)) as db:
                for url, title in [
                    ("https://example.net/git", "Gitで作業を一時退避したい"),
                    ("https://git-scm.com/docs/git-stash", "Git - git-stash Documentation"),
                    ("https://git-scm.com/docs/git-diff", "Git - git-diff Documentation"),
                ]:
                    db.upsert_page(PageSnapshot(url, title, "example", "test", "2026"))
            hits = rx.search("Gitで作業を一時退避したい", 1, path)["results"]
            self.assertEqual(hits[0]["url"], "https://git-scm.com/docs/git-stash")
            self.assertEqual(len(hits), len(set(h["url"] for h in hits)))
