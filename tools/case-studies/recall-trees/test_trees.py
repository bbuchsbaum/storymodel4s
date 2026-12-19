"""Known-answer tests for the recall-tree measures, on hand-built trees. No data root needed.

Run: bash tools/ci/python-tool-tests.sh tools/case-studies/recall-trees

The labelled recall used throughout has six utterances coded A1 A1 A2 B B B. The pooled tree is
therefore root > A(1-3) > {A1(1-2), A2(3)} and root > B(4-6), with B's lone episode collapsed.
"""

import os
import random
import tempfile
import unittest

import compare
import matched
import trees as t

RUNS = [(1, 2, "A1"), (3, 3, "A2"), (4, 6, "B")]
OUTLINE = """\
1-3 | first part
  1-2 | dream
  3-3 | waking
4-6 | second part
"""


class Spearman(unittest.TestCase):
    def test_monotone_and_reversed(self):
        self.assertAlmostEqual(t.spearman([1, 2, 3, 4], [10, 20, 30, 400]), 1.0)
        self.assertAlmostEqual(t.spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)

    def test_ties_use_mid_ranks(self):
        # ranks x = 1,2,3 ; y = 1.5,1.5,3 -> r = 0.866...
        self.assertAlmostEqual(t.spearman([1, 2, 3], [5, 5, 9]), 3**0.5 / 2)

    def test_constant_is_nan_not_a_number(self):
        r = t.spearman([1, 2, 3], [7, 7, 7])
        self.assertNotEqual(r, r)


class Parsing(unittest.TestCase):
    def test_parse_runs(self):
        self.assertEqual(t.parse_runs("1-2 A1|3 A2| 4-6 B"), RUNS)

    def test_check_runs_finds_gap_overlap_and_short_end(self):
        self.assertIsNone(t.check_runs(RUNS, 6))
        self.assertIn("gap/overlap", t.check_runs([(1, 2, "A"), (4, 6, "B")], 6))
        self.assertIn("gap/overlap", t.check_runs([(1, 3, "A"), (3, 6, "B")], 6))
        self.assertIn("ends at 6", t.check_runs(RUNS, 7))

    def test_parse_labels_reads_only_the_named_section(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "out.txt")
            with open(p, "w") as f:
                f.write("# CODEBOOK\nS9: 1 Z\n# LABELS\nS1: 1-2 A1|3 A2|4-6 B\n")
            self.assertEqual(t.parse_labels(p, "# LABELS"), {"S1": RUNS})

    def test_outline_parses_to_a_valid_tree_and_errors_are_found(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "tree.txt")
            with open(p, "w") as f:
                f.write(OUTLINE)
            top = t.parse_outline(p)
            self.assertEqual([(n["s"], n["e"]) for n in top], [(1, 3), (4, 6)])
            self.assertEqual([(n["s"], n["e"]) for n in top[0]["c"]], [(1, 2), (3, 3)])
            self.assertEqual(t.check_tree(top, 6), [])
            self.assertTrue(t.check_tree(top, 7))  # does not cover 7
            top[0]["c"][1]["s"] = 4  # child gap inside the first part
            self.assertTrue(t.check_tree(top, 6))

    def test_an_outline_that_parses_to_nothing_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "tree.txt")
            with open(p, "w") as f:
                f.write("1\u201312 | en dash, not a hyphen\n")
            top = t.parse_outline(p)
            self.assertEqual(top, [])
            self.assertTrue(t.check_tree(top, 12))
            self.assertEqual(t.check_tree(top, 12, allow_flat=True), [])

    def test_an_empty_node_is_rejected(self):
        top = [{"s": 1, "e": 3, "c": []}, {"s": 4, "e": 3, "c": []}, {"s": 4, "e": 6, "c": []}]
        self.assertTrue(t.check_tree(top, 6))


class LabelsToTree(unittest.TestCase):
    def test_pooled_tree_shape(self):
        top = t.labels_to_tree(RUNS)
        self.assertEqual(
            [(n["s"], n["e"], n["code"]) for n in top], [(1, 3, "A"), (4, 6, "B")]
        )
        self.assertEqual([(n["s"], n["e"]) for n in top[0]["c"]], [(1, 2), (3, 3)])
        self.assertEqual(top[1]["c"], [])  # an act with one episode is that episode
        self.assertEqual(t.check_tree(top, 6), [])

    def test_runs_of_one_episode_merge(self):
        top = t.labels_to_tree([(1, 2, "A1"), (3, 4, "A1"), (5, 5, "A2")])
        self.assertEqual([(n["s"], n["e"]) for n in top[0]["c"]], [(1, 4), (5, 5)])

    def test_act_revisited_after_another_act_is_a_new_node(self):
        top = t.labels_to_tree([(1, 1, "A1"), (2, 2, "B1"), (3, 3, "A2")])
        self.assertEqual([n["code"] for n in top], ["A", "B", "A"])


class Distances(unittest.TestCase):
    def test_distance_is_size_of_smallest_common_node(self):
        top = t.labels_to_tree(RUNS)
        d = t.tree_metric(top, 6, "size")
        self.assertEqual(d(1, 2), 2)  # A1
        self.assertEqual(d(2, 3), 3)  # A
        self.assertEqual(d(3, 4), 6)  # root
        self.assertEqual(d(4, 6), 3)  # B
        # inside a leaf group no node separates neighbours: strength 1, below every real break
        self.assertEqual(t.boundary_profile(top, 6), [1, 3, 6, 1, 1])

    def test_level_metric_ranks_by_depth_not_size(self):
        # A1 1-3 | A2 4-6 | B1 7-30. Depths: A, B at 1; A1, A2 at 2 (deepest 2). B is one leaf group.
        top = t.labels_to_tree([(1, 3, "A1"), (4, 6, "A2"), (7, 30, "B1")])
        size, level = t.tree_metric(top, 30, "size"), t.tree_metric(top, 30, "level")
        self.assertEqual(size(7, 30), 24)  # same episode, yet "farther" than ...
        self.assertEqual(size(1, 4), 6)  # ... two episodes of act A under size
        self.assertEqual(level(7, 30), 1)  # same leaf group: closest
        self.assertEqual(level(1, 2), 1)
        self.assertEqual(level(1, 4), 2 + 2 - 1)  # common node A at depth 1
        self.assertEqual(level(1, 30), 2 + 2 - 0)  # root
        self.assertLess(level(7, 30), level(1, 4))
        self.assertLess(level(1, 4), level(1, 30))

    def test_level_metric_is_an_ultrametric(self):
        top = t.random_tree(60, rng=random.Random(11))
        d = t.tree_metric(top, 60, "level")
        rng = random.Random(2)
        for _ in range(2000):
            i, j, k = rng.sample(range(1, 61), 3)
            self.assertLessEqual(d(i, k), max(d(i, j), d(j, k)))
            self.assertEqual(d(i, j), d(j, i))

    def test_flat_tree_and_unknown_metric(self):
        self.assertEqual(t.tree_metric([], 5, "level")(1, 5), 1)
        self.assertEqual(t.tree_metric([], 5, "size")(1, 5), 5)
        with self.assertRaises(ValueError):
            t.tree_metric([], 5, "height")

    def test_a_large_flat_group_does_not_outrank_real_breaks(self):
        # A1 1-3 | A2 4-6 | B1 7-30: the real breaks are after 3 (inside A) and 6 (top level)
        top = t.labels_to_tree([(1, 3, "A1"), (4, 6, "A2"), (7, 30, "B1")])
        prof = t.boundary_profile(top, 30)
        self.assertEqual(prof[2], 6)
        self.assertEqual(prof[5], 30)
        self.assertEqual(sorted(set(prof[i] for i in range(29) if i not in (2, 5))), [1])

    def test_a_flat_tree_has_no_breaks(self):
        self.assertEqual(t.boundary_profile([], 4), [1, 1, 1])

    def test_all_pairs_caps_and_is_deterministic(self):
        self.assertEqual(len(t.all_pairs(10)), 45)
        self.assertEqual(len(t.all_pairs(400, cap=1000)), 1000)
        self.assertEqual(t.all_pairs(400, cap=1000), t.all_pairs(400, cap=1000))

    def test_random_trees_are_valid(self):
        rng = random.Random(0)
        for n in [2, 3, 7, 40, 200]:
            for _ in range(20):
                top = t.random_tree(n, rng=rng)
                self.assertEqual(t.check_tree(top, n, allow_flat=True), [], n)


class Agreement(unittest.TestCase):
    def test_a_tree_agrees_with_itself_and_its_null_is_lower(self):
        top = t.random_tree(120, rng=random.Random(4))
        r = compare.agree(top, top, 120)
        self.assertAlmostEqual(r["boundary_rho"], 1.0)
        self.assertAlmostEqual(r["pairdist_rho"], 1.0)
        self.assertLess(r["boundary_null"], 0.5)
        self.assertAlmostEqual(r["level_rho"], 1.0)
        self.assertLess(r["level_null"], r["level_rho"])

    def test_level_null_is_scored_with_the_level_metric(self):
        t1 = t.labels_to_tree([(1, 3, "A1"), (4, 6, "A2"), (7, 30, "B1")])
        t2 = t.labels_to_tree([(1, 10, "A1"), (11, 12, "A2"), (13, 30, "B1")])
        n, pairs = 30, t.all_pairs(30)

        def null(metric):
            d1, f, rng, vals = t.pair_dists(t1, n, pairs, "level"), t.tree_metric(t2, n, metric), random.Random(1), []
            for _ in range(5):
                k = rng.randrange(1, n)

                def sg(i, k=k):
                    return (i - 1 + k) % n + 1

                vals.append(t.spearman(d1, [f(sg(i), sg(j)) for i, j in pairs]))
            return sum(vals) / len(vals)

        self.assertNotAlmostEqual(null("level"), null("size"), places=3)
        self.assertAlmostEqual(compare.agree(t1, t2, n, shifts=5)["level_null"], null("level"))

    def test_boundary_null_uses_the_break_rule(self):
        t1 = t.labels_to_tree([(1, 3, "A1"), (4, 6, "A2"), (7, 30, "B1")])
        t2 = t.labels_to_tree([(1, 10, "A1"), (11, 12, "A2"), (13, 30, "B1")])
        n, b1 = 30, t.boundary_profile(t1, 30)

        def null(metric):
            f, rng, vals = t.tree_metric(t2, n, metric), random.Random(1), []
            for _ in range(5):
                k = rng.randrange(1, n)
                def sg(i, k=k):
                    return (i - 1 + k) % n + 1

                vals.append(t.spearman(b1, [f(sg(i), sg(i + 1)) for i in range(1, n)]))
            return sum(vals) / len(vals)

        self.assertNotAlmostEqual(null("break"), null("size"), places=3)  # the fixture discriminates
        self.assertAlmostEqual(compare.agree(t1, t2, n, shifts=5)["boundary_null"], null("break"))

    def test_shape_depth_counts_grouped_levels_only(self):
        self.assertEqual(
            compare.shape(t.labels_to_tree(RUNS)), {"top": 2, "depth": 2, "nodes": 4}
        )
        self.assertEqual(compare.depth([]), 0)
        self.assertEqual(compare.depth([{"s": 1, "e": 3, "c": []}]), 1)

    def test_ari(self):
        self.assertAlmostEqual(compare.ari(list("aabbcc"), list("xxyyzz")), 1.0)
        self.assertLess(compare.ari(list("aaabbb"), list("ababab")), 0.0)

    def test_per_utterance(self):
        self.assertEqual(
            compare.per_utterance(RUNS, 6, str), ["A1", "A1", "A2", "B", "B", "B"]
        )


class Matched(unittest.TestCase):
    def test_strongest_boundaries_first(self):
        top = t.labels_to_tree(RUNS)
        self.assertEqual(matched.ranked_boundaries(top, 6)[:2], [3, 2])
        self.assertEqual(matched.top_level_count(top), 1)
        self.assertEqual(matched.run_count(top), 2)  # A1|A2 and A|B

    def test_episode_k_picks_the_leaf_group_breaks(self):
        top = t.labels_to_tree([(1, 3, "A1"), (4, 6, "A2"), (7, 30, "B1")])
        k = matched.run_count(top)
        self.assertEqual(k, 2)
        self.assertEqual(sorted(matched.ranked_boundaries(top, 30)[:k]), [3, 6])

    def test_f1_with_tolerance(self):
        self.assertEqual(matched.f1([10, 20], [11, 30]), 0.5)
        self.assertEqual(matched.f1([10], [12]), 0.0)
        self.assertEqual(matched.f1([10], [12], tol=2), 1.0)


if __name__ == "__main__":
    unittest.main()
