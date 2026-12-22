import unittest

from katala_web_research import consensus
from katala_web_research.models import SearchResult


def hit(i):
    return SearchResult(
        url=str(i),
        title="",
        score=2 - i / 10,
        metadata=dict(
            engine_ranks={"x": i + 1},
            operation_score=0,
            object_match=0,
            action_match=0,
            action_conflict=0,
            constraint_conflict=0,
        ),
    )


class ConsensusTests(unittest.TestCase):
    def test_protect_target(self):
        pool = [hit(i) for i in range(65)]
        pool[63].metadata["engine_ranks"]["target"] = 1
        pool[64].metadata["engine_ranks"]["related"] = 1
        result = consensus.reserve(pool, pool[:64])
        self.assertEqual(len({h.url for h in result}), 64)
        self.assertIn(pool[63], result)
        self.assertIn(pool[64], result)

    def test_disagreement(self):
        a, b = hit(0), hit(1)
        b.metadata.update(operation_score=1, object_match=1, action_match=1)
        a.metadata["route_target"] = True
        consensus.arbitrate([a, b])
        self.assertGreater(a.score, b.score)
        a.metadata["route_target"] = False
        consensus.arbitrate([a, b])
        self.assertGreater(b.score, a.score)

    def test_budget(self):
        pool = [hit(i) for i in range(12)]
        self.assertEqual(consensus.budget(pool), 5)
        pool[7].metadata["focus_bonus"] = 8
        self.assertEqual(consensus.budget(pool), 10)
        pool[0].score += 2
        self.assertEqual(consensus.budget(pool), 0)
