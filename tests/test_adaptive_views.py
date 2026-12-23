import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1] / "scripts/p35"


@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("lightgbm"), "Requires MLX host")
class FastTests(unittest.TestCase):
    def setUp(self):
        patched = patch.object(sys, "path", [str(HERE), *sys.path])
        patched.start()
        self.addCleanup(patched.stop)
        import numpy as np
        from pipeline import paired_prefix
        from ranking import Candidates

        self.np = np
        self.project = paired_prefix
        self.groups = Candidates

    def test_large_gap_is_enough_only_if_both_views_select_the_same_leader(self):
        np = self.np
        hi = np.zeros((8, 5))
        hi[0, 0] = 3.0
        g = self.groups(np.arange(8), hi)
        calls = []

        class Second:
            width = 3

            def screen(self, queries, groups, docs):
                calls.append(queries)
                return np.array([[0.0, 0.0, 4.0], [0.0, 0.0, 0.0]])

        biases = np.zeros((3, 8))
        first = np.zeros((3, 8))
        first[1, 1] = 8.0
        first[2, 1] = 20.0
        used = []
        out, aligned, scores, agree = self.project(
            Second(), ["clear", "close", "conflict"], [g] * 3, biases, [{}] * 3, first, [], fast=True, used=used
        )
        self.assertEqual(calls, [["close", "conflict"]])
        self.assertEqual(used, [False, True, True])
        self.assertEqual(agree, [True, True, False])
        self.assertEqual([int(t.ids[0]) for t in out], [0, 0, 1])
        self.assertTrue(np.allclose(aligned, biases))
        self.assertEqual(scores.shape, (3, 3))
        self.assertEqual(out[1].ids.tolist(), [0, 1, 2, 3, 4, 5, 6, 7])

    def test_batch_can_contain_only_clear_requests(self):
        np = self.np

        class Second:
            width = 3

            def screen(self, *args):
                raise AssertionError("No multilingual screening needed")

        g = self.groups(np.arange(8), np.zeros((8, 5)))
        x = np.zeros((1, 8))
        x[0, 3] = 4
        used = []
        ranked, hints, scores, votes = self.project(
            Second(), ["clear"], [g], x, [{}], np.zeros_like(x), [], fast=True, used=used
        )
        self.assertEqual(used, [False])
        self.assertEqual(votes, [True])
        self.assertEqual(ranked[0].ids.tolist(), [3, 0, 1, 2, 4, 5, 6, 7])
        self.assertEqual(hints[0, 0], 4)

    def test_entire_native_input_votes_even_when_old_leader_drops_out(self):
        np = self.np
        calls = []

        class Second:
            width = 3

            def screen(self, queries, groups, docs):
                calls.extend(queries)
                return np.zeros((1, 3))

        hi = np.zeros((8, 5))
        hi[0, 0] = 1.0
        hi[1, 0] = 0.8
        group = self.groups(np.arange(8), hi)
        first = np.zeros((1, 8))
        first[0, 0] = -10.0
        first[0, 1] = 12.0
        used = []
        ranked, _, _, _ = self.project(
            Second(), ["evicted"], [group], np.zeros_like(first), [{}], first, [], fast=True, used=used
        )
        self.assertTrue(0 not in ranked[0].ids[:3])
        self.assertEqual(calls, ["evicted"])
        self.assertEqual(used, [True])
