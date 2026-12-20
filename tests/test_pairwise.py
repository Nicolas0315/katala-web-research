import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from katala_web_research import cross, pairwise
from katala_web_research.models import SearchResult


def candidates():
    return [
        SearchResult(
            title=str(n),
            url=f"https://git-scm.com/docs/git-{n}",
            score=10 - n * 1.6,
            rank=n + 1,
            metadata={"engine_ranks": {}},
        )
        for n in range(12)
    ]


class RankingTests(unittest.TestCase):
    def test_pairs_from_same_query(self):
        try:
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("requires semantic dependencies")
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "queries"
            output = Path(tmp) / "weights"
            hits = candidates()
            hits[3].metadata["engine_ranks"] = {"semantic": 1}
            row = [dict(query="Gitの設定", gold=[hits[3].url]), [h.to_dict() for h in hits]]
            source.write_text(json.dumps(row) + "\n")
            pairwise.fit(source, output)
            model = json.loads(output.read_text())
            self.assertEqual(model["queries"], 1)
            self.assertEqual(model["pairs"], 9)
            self.assertGreater(model["weights"][-6], 0)

    def test_packaged_model_and_single_candidate(self):
        hits = candidates()
        pairwise.rank("Gitの設定", hits)
        self.assertIn("pairwise_score", hits[0].metadata)
        self.assertEqual([h.rank for h in hits], list(range(1, 13)))
        hit = candidates()[0]
        pairwise.rank("Gitの設定", [hit])
        self.assertEqual(hit.score, 10)

    @patch.object(cross, "load")
    def test_conflicting_votes_widen_batch(self, load):
        hits = candidates()
        hits[0].metadata["engine_ranks"] = {"semantic": 1}
        hits[1].metadata["engine_ranks"] = {"sparse": 1}
        hits[11].metadata["engine_ranks"] = {"rustxng": 1}
        load.return_value.predict.return_value = [-6, 5] + [-6] * 8
        cross.rerank("Gitの設定", hits, Path("test"))
        self.assertEqual(hits[0].title, "1")
        self.assertEqual(hits[0].metadata["cross_batch"], 10)
        self.assertIn("cross_logit", hits[-1].metadata)
        self.assertEqual(hits[1].metadata["engine_dissent"], 2)

    @patch.object(cross, "load")
    def test_flat_logits_do_not_change_ranking(self, load):
        hits = candidates()
        hits[2].metadata["engine_ranks"] = {"semantic": 1, "sparse": 1}
        load.return_value.predict.return_value = [1] * 10
        cross.rerank("Gitの設定", hits, Path("test"))
        self.assertEqual(hits[0].score, 10)

    def test_examples_are_scoped_to_their_page(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires semantic dependencies")
        from katala_web_research.prototypes import Prototypes

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "prototype.npz"
            prefix = "https://git-scm.com/docs/"
            urls = ["https://a.example/"] + [prefix + leaf for leaf in "abc"]
            centers = np.eye(4, 384)
            examples = centers[[0, 1, 2, 2, 3]]
            np.savez(path, urls=urls, centers=centers, examples=examples, offsets=[0, 1, 2, 4, 5])
            self.assertEqual(list(Prototypes(path).best(centers[2], prefix)), [urls[2]])
            np.savez(path, urls=urls, centers=centers, examples=examples, offsets=[0, 1, 2, 9, 5])
            with self.assertRaises(ValueError):
                Prototypes(path)
