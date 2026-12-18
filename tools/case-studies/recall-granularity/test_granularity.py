"""Known-answer tests for granularity.py.

Run: bash tools/ci/python-tool-tests.sh tools/case-studies/recall-granularity

Each expected value is worked out by hand in the test's comment, not taken from the code.
"""

import random
import unittest

import granularity as g


class RandomTree(unittest.TestCase):
    def test_two_rows_two_children_depth_two(self):
        # Cuts of 2 rows into 2 pieces: (2,0), (1,1), (0,2), each 1/3.
        # (2,0) and (0,2) fail to split: 1 unit. (1,1): 2 units. Mean = 4/3.
        self.assertAlmostEqual(g.tree_recall_length(2, 2, 2), 4 / 3)

    def test_three_rows_depth_two_and_three(self):
        # Cuts of 3 into 2: (3,0), (2,1), (1,2), (0,3), each 1/4.
        # Depth 2: 1, 2, 2, 1 units. Mean = 3/2.
        self.assertAlmostEqual(g.tree_recall_length(2, 2, 3), 1.5)
        # Depth 3: the 2-row child splits again and yields 4/3; the 1-row child yields 1.
        # (2,1) and (1,2) give 7/3 each. Mean = (1 + 7/3 + 7/3 + 1) / 4 = 5/3.
        self.assertAlmostEqual(g.tree_recall_length(2, 3, 3), 5 / 3)

    def test_depth_one_is_one_unit(self):
        self.assertEqual(g.tree_recall_length(4, 1, 50), 1.0)

    def test_never_above_ceiling_or_story_length(self):
        for n in (1, 5, 40, 120):
            c = g.tree_recall_length(4, 4, n)
            self.assertLessEqual(c, min(n, 64) + 1e-9)

    def test_size_counts_sum_to_recall_length_and_conserve_rows(self):
        counts = g.tree_size_counts(3, 4, 30)
        self.assertAlmostEqual(sum(counts), g.tree_recall_length(3, 4, 30))
        # Every row sits in exactly one emitted node, so sizes weighted by count add up to n.
        self.assertAlmostEqual(sum(s * c for s, c in enumerate(counts)), 30.0)

    def test_size_counts_small_case(self):
        # 2 rows, 2 children, depth 2: with 2/3 one node of size 2, with 1/3 two nodes of size 1.
        counts = g.tree_size_counts(2, 2, 2)
        self.assertAlmostEqual(counts[1], 2 / 3)
        self.assertAlmostEqual(counts[2], 2 / 3)

    def test_matches_simulation(self):
        rng = random.Random(7)

        def simulate(k, d, n):
            out = 0

            def rec(m, level):
                nonlocal out
                if m == 0:
                    return
                if m == 1 or level == d:
                    out += 1
                    return
                bars = sorted(rng.sample(range(m + k - 1), k - 1))
                sizes, prev = [], -1
                for b in bars:
                    sizes.append(b - prev - 1)
                    prev = b
                sizes.append(m + k - 2 - prev)
                if max(sizes) == m:
                    out += 1
                    return
                for s in sizes:
                    rec(s, level + 1)

            rec(n, 1)
            return out

        runs = 20000
        mean = sum(simulate(4, 4, 30) for _ in range(runs)) / runs
        # Standard error is about 0.03 here; 0.15 is five of them.
        self.assertAlmostEqual(mean, g.tree_recall_length(4, 4, 30), delta=0.15)


class Spans(unittest.TestCase):
    def test_relation(self):
        self.assertEqual(g.relation((0, 3), (1, 2)), "nested")
        self.assertEqual(g.relation((1, 2), (0, 3)), "nested")
        self.assertEqual(g.relation((2, 4), (2, 4)), "nested")
        self.assertEqual(g.relation((0, 3), (2, 5)), "crossing")
        self.assertEqual(g.relation((0, 1), (2, 3)), "disjoint")
        self.assertEqual(g.relation((0, 3), (3, 3)), "nested")

    def test_bad_span_is_refused(self):
        with self.assertRaises(ValueError):
            g.length((3, 2))

    def test_crosses(self):
        b = frozenset({4})
        self.assertTrue(g.crosses((4, 5), b))
        self.assertTrue(g.crosses((2, 9), b))
        self.assertFalse(g.crosses((0, 4), b))
        self.assertFalse(g.crosses((5, 9), b))
        self.assertFalse(g.crosses((4, 4), b))

    def test_null_cross_probability(self):
        b = frozenset({4})
        # 10 rows, one boundary after row 4. Length 2: 9 starts, only start 4 crosses.
        self.assertAlmostEqual(g.null_cross_probability(2, 10, b), 1 / 9)
        # Length 3: 8 starts, starts 3 and 4 cross.
        self.assertAlmostEqual(g.null_cross_probability(3, 10, b), 2 / 8)
        self.assertEqual(g.null_cross_probability(10, 10, b), 1.0)
        self.assertEqual(g.null_cross_probability(1, 10, b), 0.0)

    def test_boundary_respect_counts(self):
        b = frozenset({4})
        # Three spans of length 2 inside scenes, one single row (ignored), one must-cross span.
        result = g.boundary_respect([(0, 1), (2, 3), (6, 7), (9, 9), (0, 9)], 10, b)
        self.assertEqual(result["spans"], 4)
        self.assertEqual(result["informative"], 3)
        self.assertEqual(result["observed"], 1)
        self.assertAlmostEqual(result["expected"], 3 * (1 / 9) + 1.0)
        self.assertAlmostEqual(result["variance"], 3 * (1 / 9) * (8 / 9))

    def test_null_pair_crossing(self):
        # Equal lengths 2: offsets -1, 0, +1 overlap; only 0 nests. Crossing = 2/3.
        self.assertAlmostEqual(g.null_pair_crossing(2, 2), 2 / 3)
        # Lengths 2 and 5: 6 overlapping offsets, 4 of them nest. Crossing = 2/6.
        self.assertAlmostEqual(g.null_pair_crossing(5, 2), 1 / 3)
        self.assertEqual(g.null_pair_crossing(1, 7), 0.0)

    def test_pair_counts(self):
        groups = {
            "a": [(0, 3), (10, 11), (20, 20)],
            "b": [(1, 2), (2, 5), (30, 31), (20, 20)],
        }
        # (0,3)-(1,2) nested; (0,3)-(2,5) crossing; nothing else overlaps with length >= 2.
        result = g.pair_counts(groups)
        self.assertEqual(result["pairs"], 2)
        self.assertEqual(result["nested"], 1)
        self.assertEqual(result["crossing"], 1)
        # Null: lengths (4,2) -> 2/5; lengths (4,4) -> 6/7.
        self.assertAlmostEqual(result["expectedCrossing"], 2 / 5 + 6 / 7)

    def test_pairs_within_one_participant_are_not_counted(self):
        self.assertEqual(g.pair_counts({"a": [(0, 3), (2, 5)]})["pairs"], 0)

    def test_boundary_profile(self):
        # 4 rows, spans (0,1) and (2,3). Boundary 0 is bridged by its only toucher: 0.
        # Boundary 1 is touched by both and bridged by neither: 1. Boundary 2 mirrors boundary 0.
        self.assertEqual(g.boundary_profile([(0, 1), (2, 3)], 4), [0.0, 1.0, 0.0])

    def test_boundary_profile_unmeasured_is_none(self):
        # Only rows 0-1 are touched: boundary 0 bridged, boundary 1 touched and not bridged,
        # boundary 2 and 3 touched by nothing.
        self.assertEqual(g.boundary_profile([(0, 1)], 5), [0.0, 1.0, None, None])

    def test_boundary_profile_single_rows(self):
        # One-row spans bridge nothing: every boundary they touch gets 1.
        self.assertEqual(g.boundary_profile([(1, 1)], 3), [1.0, 1.0])


class Statistics(unittest.TestCase):
    def test_spearman(self):
        self.assertAlmostEqual(g.spearman([1, 2, 3], [1, 2, 3]), 1.0)
        self.assertAlmostEqual(g.spearman([1, 2, 3], [3, 2, 1]), -1.0)
        # Midranks of x are 1.5, 1.5, 3. Covariance 1.5, variances 1.5 and 2: r = 1.5 / sqrt(3).
        self.assertAlmostEqual(g.spearman([1, 1, 2], [1, 2, 3]), 1.5 / 3**0.5)

    def test_spearman_unmeasurable(self):
        self.assertIsNone(g.spearman([1, 2], [2, 1]))
        self.assertIsNone(g.spearman([1, 1, 1], [1, 2, 3]))

    def test_loglog_slope(self):
        self.assertAlmostEqual(g.loglog_slope([1, 2, 4, 8], [1, 4, 16, 64]), 2.0)
        self.assertAlmostEqual(g.loglog_slope([1, 2, 4], [5, 5, 5]), 0.0)
        self.assertIsNone(g.loglog_slope([1, 2], [1, 2]))
        self.assertIsNone(g.loglog_slope([3, 3, 3], [1, 2, 3]))
        self.assertIsNone(g.loglog_slope([1, 2, 3], [0, 1, 2]))

    def test_stop_rule(self):
        self.assertTrue(g.stop_rule_trips([1, 1, 1, 2]))
        self.assertFalse(g.stop_rule_trips([1, 2, 3, 4]))
        # Exactly half is not "most".
        self.assertFalse(g.stop_rule_trips([1, 1, 2, 3]))
        self.assertIsNone(g.stop_rule_trips([]))
        self.assertAlmostEqual(g.share_at_grain([1, 1, 1, 2]), 0.75)

    def test_kappa_2x2(self):
        # 50 items: agree on 35 (0.7). First says yes on 25 (0.5), second on 30 (0.6).
        # Chance = 0.5 * 0.6 + 0.5 * 0.4 = 0.5. Kappa = (0.7 - 0.5) / 0.5 = 0.4.
        self.assertAlmostEqual(g.kappa_2x2(20, 5, 10, 15), 0.4)
        self.assertAlmostEqual(g.kappa_2x2(10, 0, 0, 10), 1.0)
        # Everyone says yes to everything: chance agreement is complete, kappa is undefined.
        self.assertIsNone(g.kappa_2x2(7, 0, 0, 0))
        self.assertIsNone(g.kappa_2x2(0, 0, 0, 0))

    def test_percentile(self):
        self.assertEqual(g.percentile([1, 2, 3, 4, 5], 50), 3)
        self.assertAlmostEqual(g.percentile([0, 10], 25), 2.5)

    def test_participant_bootstrap(self):
        # A statistic that does not depend on the draw has a zero-width interval.
        result = g.participant_bootstrap(
            ["a", "b", "c"], lambda draw: 2.0, reps=50, seed=1
        )
        self.assertEqual((result["lo"], result["hi"], result["usable"]), (2.0, 2.0, 50))
        self.assertIsNone(
            g.participant_bootstrap(["a", "b"], lambda draw: None, reps=10, seed=1)
        )


class TreeContent(unittest.TestCase):
    def films(self, per_participant):
        return {"f": (12, per_participant)}

    def test_identical_participants_agree_perfectly(self):
        spans = [(0, 2), (3, 3), (4, 8), (9, 11)]
        films = self.films({p: spans for p in "abcd"})
        result = g.split_half_agreement(films)
        # Four participants give three distinct even splits.
        self.assertEqual(result["splits"], 3)
        self.assertAlmostEqual(result["meanRho"], 1.0)
        self.assertAlmostEqual(result["stepped"], 1.0)

    def test_opposed_halves_disagree(self):
        # Two participants, so one split. Their profiles over the three boundaries of four rows
        # are [0, 1, 0] and [1, 0, 1]: rank correlation -1.
        films = {"f": (4, {"a": [(0, 1), (2, 3)], "b": [(0, 0), (1, 2), (3, 3)]})}
        result = g.split_half_agreement(films)
        self.assertEqual(result["splits"], 1)
        self.assertAlmostEqual(result["meanRho"], -1.0)
        self.assertIsNone(result["stepped"])

    def test_no_participants_is_unmeasurable(self):
        self.assertIsNone(g.split_half_agreement({"f": (4, {})}))

    def test_replaced_keeps_lengths_and_stays_inside(self):
        films = self.films({"a": [(0, 2), (5, 5)], "b": [(3, 11)]})
        moved = g.replaced(films, random.Random(3))
        rows, by = moved["f"]
        self.assertEqual(rows, 12)
        self.assertEqual([g.length(s) for s in by["a"]], [3, 1])
        self.assertEqual([g.length(s) for s in by["b"]], [9])
        for spans in by.values():
            for lo, hi in spans:
                self.assertTrue(0 <= lo <= hi <= 11)

    def test_null_is_far_below_a_shared_structure(self):
        # Six participants who all cut a 40-row film at the same four places.
        spans = [(0, 7), (8, 15), (16, 23), (24, 31), (32, 39)]
        films = {"f": (40, {p: spans for p in "abcdef"})}
        observed = g.split_half_agreement(films)["meanRho"]
        null = g.split_half_null(films, reps=40, seed=5)
        self.assertAlmostEqual(observed, 1.0)
        self.assertLess(null["p975"], 0.9)


if __name__ == "__main__":
    unittest.main()
