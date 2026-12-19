"""Known-answer tests for nodes.py on invented recalls. No data root needed.

Run: bash tools/ci/python-tool-tests.sh tools/case-studies/recall-trees
"""

import math
import random
import unittest

import nodes as nd


def utt(i, ms, me, words):
    return {"i": i, "ms": ms, "me": me, "text": " ".join(["w"] * words)}


# Three people, episodes A1 (film 0-99), A2 (100-299), B1 (300-399). Text is filler words.
LEAVES = {
    "p": [
        utt(1, 0, 99, 10),
        utt(2, 100, 299, 5),
        utt(3, 300, 399, 5),
        utt(4, None, None, 4),
    ],
    "q": [utt(1, 100, 299, 6), utt(2, 0, 99, 6), utt(3, 300, 399, 8)],
    "r": [utt(1, 0, 99, 2), utt(2, 0, 99, 2), utt(3, 300, 399, 4)],
}
RUNS = {
    "p": [(1, 1, "A1"), (2, 2, "A2"), (3, 3, "B1"), (4, 4, "X")],
    "q": [(1, 1, "A2"), (2, 2, "A1"), (3, 3, "B1")],
    "r": [(1, 1, "A1"), (2, 2, "A1"), (3, 3, "B1")],
}
EPISODES = ["A1", "A2", "B1"]


class Helpers(unittest.TestCase):
    def test_codebook_codes_keep_order_and_drop_x(self):
        lines = [
            "# head",
            "A  act",
            "A1   ep",
            "A2   ep",
            "B  act",
            "X  non-story",
            "",
            "B1 ep",
        ]
        self.assertEqual(nd.codebook_codes(lines), ["A", "A1", "A2", "B", "B1"])

    def test_merged_joins_across_asides_but_not_other_codes(self):
        runs = [(1, 2, "A1"), (3, 3, "X"), (4, 4, "A1"), (5, 5, "A"), (6, 6, "A1")]
        self.assertEqual(
            nd.merged(runs), [("A1", [(1, 2), (4, 4)]), ("A", [(5, 5)]), ("A1", [(6, 6)])]
        )

    def test_quantile_trims_symmetrically(self):
        v = list(range(11))  # 0..10
        self.assertEqual((nd.quantile(v, 0.1), nd.quantile(v, 0.9)), (1, 9))
        for n in (6, 16, 26, 7):  # q*(n-1) ending in .5 is where round() goes lopsided
            v = list(range(n))
            lo, hi = nd.quantile(v, 0.1), nd.quantile(v, 0.9)
            self.assertEqual(lo, n - 1 - hi, n)

    def test_extent_needs_enough_utterances_and_people(self):
        self.assertIsNone(nd.span_extent([("a", 0, 9), ("b", 0, 9)]))  # 2 utterances
        self.assertIsNone(nd.span_extent([("a", 0, 9)] * 3))  # 1 person
        spans = [("a", 1, 10), ("b", 11, 20), ("b", 21, 30)]
        self.assertAlmostEqual(nd.span_extent(spans), 30 / nd.FILM_SEGMENTS)

    def test_load_scenes(self):
        import os
        import tempfile

        head = "Segment Number\tStart Time (s) \tEnd Time (s) \tScene Segments\n"
        body = "1\t0\t10\t1. A\n2\t10\t15\t\n3\t15\t40\t2. B\n"
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "seg.tsv")
            with open(p, "w") as f:
                f.write(head + body)
            scene_of, seconds, film = nd.load_scenes(p)
            self.assertEqual(scene_of, {1: 1, 2: 1, 3: 2})
            self.assertEqual(seconds, {1: 15.0, 2: 25.0})
            self.assertEqual(film, 40.0)
            with open(p, "w") as f:
                f.write(head + "1\t0\t10\t\n2\t10\t15\t1. A\n")
            with self.assertRaises(ValueError):
                nd.load_scenes(p)

    def test_scene_extent_uses_scene_durations_not_spread(self):
        # Segments 1-10 are scene 1 (100 s), 11-20 scene 2 (50 s), 21-30 scene 3 (850 s).
        scene_of = {g: 1 if g <= 10 else 2 if g <= 20 else 3 for g in range(1, 31)}
        f = nd.scene_extent_fn(scene_of, {1: 100.0, 2: 50.0, 3: 850.0}, 1000.0)
        # Narrow and wide spans inside scene 1 give the same extent: the scene's length.
        self.assertAlmostEqual(f([("a", 2, 3), ("b", 4, 4), ("b", 5, 5)]), 0.1)
        self.assertAlmostEqual(f([("a", 1, 10), ("b", 1, 10), ("b", 1, 10)]), 0.1)
        # A scene with under 20% of the midpoints is left out (1 of 6 in scene 3).
        spans = [("a", 5, 5)] * 3 + [("b", 15, 15)] * 2 + [("b", 25, 25)]
        self.assertAlmostEqual(f(spans), 0.15)
        self.assertIsNone(f([("a", 5, 5)] * 3))  # one person: too thin

    def test_kendall_tau(self):
        self.assertEqual(nd.kendall_tau([1, 2, 3], [5, 6, 7]), 1.0)
        self.assertEqual(nd.kendall_tau([1, 2, 3], [7, 6, 5]), -1.0)
        self.assertAlmostEqual(nd.kendall_tau([1, 2, 3], [5, 7, 6]), 1 / 3)
        self.assertIsNone(nd.kendall_tau([1], [1]))


class Table(unittest.TestCase):
    def setUp(self):
        nd.MIN_UTTS, nd.MIN_PEOPLE = 1, 1  # tiny fixture: one span is enough
        self.t = nd.node_table(RUNS, LEAVES, EPISODES, ["p", "q", "r"], nd.span_extent)

    def tearDown(self):
        nd.MIN_UTTS, nd.MIN_PEOPLE = 3, 2

    def test_recall_words_and_share(self):
        p = self.t["p"]
        self.assertTrue(p["A1"]["recalled"])
        self.assertEqual(p["A1"]["words"], 10)
        self.assertAlmostEqual(p["A1"]["share"], 10 / 20)  # X words are not story words
        self.assertFalse(self.t["r"]["A2"]["recalled"])
        self.assertEqual(self.t["r"]["A1"]["utterances"], 2)
        self.assertEqual(self.t["r"]["A1"]["runs"], 1)  # adjacent runs merge

    def test_extent_is_leave_one_out(self):
        # A2 spans come from p and q only; for p the extent uses q's span alone, and for r both
        self.assertAlmostEqual(self.t["p"]["A2"]["extent"], 0.2)
        self.assertAlmostEqual(self.t["r"]["A2"]["extent"], 0.2)
        # r's A1 utterances never set r's own extent: others say 0-99
        self.assertAlmostEqual(self.t["r"]["A1"]["extent"], 0.1)

    def test_share_denominator_is_episode_words_only(self):
        runs = {"p": [(1, 1, "A1"), (2, 2, "A"), (3, 3, "B1"), (4, 4, "X")]}
        t = nd.node_table(runs, {"p": LEAVES["p"]}, EPISODES, ["p"], nd.span_extent)
        self.assertAlmostEqual(t["p"]["A1"]["share"], 10 / 15)  # bare act A and X excluded

    def test_an_aside_is_not_a_revisit(self):
        runs = {"p": [(1, 1, "A1"), (2, 2, "X"), (3, 3, "A1"), (4, 4, "B1")]}
        t = nd.node_table(runs, {"p": LEAVES["p"]}, EPISODES, ["p"], nd.span_extent)
        self.assertEqual(t["p"]["A1"]["runs"], 1)
        self.assertEqual(t["p"]["A1"]["utterances"], 2)  # the aside is not A1 speech

    def test_ratio(self):
        p = self.t["p"]["A1"]
        self.assertAlmostEqual(p["ratio"], math.log(0.5 / 0.1))
        self.assertIsNone(self.t["r"]["A2"]["ratio"])

    def test_order(self):
        self.assertEqual(nd.order_tau(self.t["p"], EPISODES), 1.0)
        self.assertAlmostEqual(nd.order_tau(self.t["q"], EPISODES), 1 / 3)


class Consistency(unittest.TestCase):
    def table(self, people, values):
        return {
            s: {
                c: {"recalled": True, "share": v, "ratio": v}
                for c, v in zip([f"E{k}" for k in range(len(values[s]))], values[s])
            }
            for s in people
        }

    def test_identical_profiles_beat_the_null(self):
        people = ["a", "b", "c", "d"]
        prof = [float(k) for k in range(12)]
        t = self.table(people, {s: prof for s in people})
        r = nd.pairwise_consistency(t, "ratio", people, random.Random(0), shuffles=200)
        self.assertAlmostEqual(r["observed"], 1.0)
        self.assertLess(r["null_mean"], 0.3)
        self.assertLess(r["p"], 0.01)

    def test_unrelated_profiles_do_not(self):
        rng = random.Random(1)
        people = ["a", "b", "c", "d"]
        t = self.table(people, {s: [rng.random() for _ in range(12)] for s in people})
        r = nd.pairwise_consistency(t, "ratio", people, random.Random(0), shuffles=200)
        self.assertGreater(r["p"], 0.05)

    def test_ratio_is_circular_and_residual_is_calibrated(self):
        # Shares are pure noise; film extents vary 50-fold and are the same for everyone. Over 60
        # invented studies, "ratio" finds agreement nearly always; "residual" at about the
        # nominal 5% rate.
        def study(seed):
            rng = random.Random(seed)
            people = [f"s{k}" for k in range(6)]
            exts = [10 * 1.3**k for k in range(16)]
            t = {}
            for s in people:
                t[s] = {}
                for k, e in enumerate(exts):
                    share = math.exp(rng.gauss(0, 0.7)) / 100
                    t[s][f"E{k}"] = {
                        "recalled": True,
                        "share": share,
                        "extent": e,
                        "ratio": math.log(share / (e / nd.FILM_SEGMENTS)),
                    }
            nd.add_residuals(t, people)
            return [
                nd.pairwise_consistency(t, key, people, random.Random(seed + 99), shuffles=60)["p"]
                for key in ("ratio", "resid")
            ]

        ps = [study(seed) for seed in range(60)]
        self.assertGreater(sum(r < 0.05 for r, _ in ps) / 60, 0.9)
        self.assertLess(sum(q < 0.05 for _, q in ps) / 60, 0.15)

    def test_residuals_remove_a_proportional_extent_effect(self):
        t = {"a": {f"E{k}": {"recalled": True, "share": 0.001 * e, "extent": e} for k, e in enumerate([5, 10, 40, 80])}}
        slopes = nd.add_residuals(t, ["a"])
        self.assertAlmostEqual(slopes["a"], 1.0)
        for r in t["a"].values():
            self.assertAlmostEqual(r["resid"], 0.0)

    def test_recall_consistency(self):
        eps = [f"E{k}" for k in range(10)]
        people = ["a", "b", "c", "d"]
        same = {s: {c: {"recalled": c in eps[:5]} for c in eps} for s in people}
        r = nd.recall_consistency(same, eps, people, random.Random(0), shuffles=200)
        self.assertEqual(r["observed"], 4.0)  # five episodes by all four, five by none
        self.assertLess(r["p"], 0.01)


if __name__ == "__main__":
    unittest.main()
