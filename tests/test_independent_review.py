import unittest

from scripts.p9.independent_review import queue, reconcile


class ReviewTests(unittest.TestCase):
    def test_blind_multi(self):
        rows = [dict(id=i, query=str(i), topic="a", gold=[str(i)]) for i in range(2)]
        tasks = queue(rows, 33)
        self.assertNotIn("gold", tasks[0])
        votes = [dict(id=1, accepted=["1"]), dict(id=0, accepted=["0", "1"])]
        self.assertEqual(reconcile(tasks, votes)[0]["gold"], ["0", "1"])
        for bad in (
            votes[:1],
            votes * 2,
            [votes[0], dict(id=0, accepted=["bad"])],
            [votes[0], dict(id=0, accepted=[])],
        ):
            with self.assertRaises(ValueError):
                reconcile(tasks, bad)
