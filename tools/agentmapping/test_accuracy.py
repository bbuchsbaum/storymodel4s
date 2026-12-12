"""Tests for the shared accuracy measures, on invented units only.

Run from the repository root: python3 tools/agentmapping/test_accuracy.py
"""

import copy
import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import accuracy  # noqa: E402

COHORTS = pathlib.Path(__file__).resolve().parent / "cohorts"


def u(
    participant,
    position,
    predicted,
    exact,
    span=None,
    score=None,
    kind="scene",
    session="s",
    neighbours=None,
):
    predicted = tuple(predicted)
    if neighbours is None:
        neighbours = (predicted[0] - 1, predicted[0] + 1) if predicted else ()
    return accuracy.unit(
        participant,
        session,
        position,
        predicted,
        exact,
        span if span is not None else exact,
        kind,
        score,
        neighbours=neighbours,
    )


def cohort(participants, unscored=None, salt="test-salt", dataset="test"):
    unscored = unscored or {}
    scored = [p for p in participants if p not in unscored]
    return {
        "schema": accuracy.COHORT_SCHEMA,
        "dataset": dataset,
        "name": "test",
        "participants": list(participants),
        "unscored": unscored,
        "sessions": {p: ["s"] for p in scored},
        "split": {
            "rule": accuracy.SPLIT_RULE,
            "salt": salt,
            **accuracy.draw_split(salt, scored, list(unscored)),
        },
    }


class Measures(unittest.TestCase):
    def test_exact_within_one_and_span_aware_tell_the_hypotheses_apart(self):
        # Gold onset 10; the unit's span also covers 11. Four answers, four different profiles.
        on_onset = u("a", 0, (10,), {10}, {10, 11})
        in_span = u("a", 1, (11,), {10}, {10, 11})
        adjacent_outside = u("a", 2, (9,), {10}, {10, 11})
        far = u("a", 3, (14,), {10}, {10, 11})
        flags = [r["flags"] for r in (on_onset, in_span, adjacent_outside, far)]
        self.assertEqual([f["exact"] for f in flags], [True, False, False, False])
        self.assertEqual([f["within_one"] for f in flags], [True, True, True, False])
        self.assertEqual([f["span_aware"] for f in flags], [True, True, False, False])

    def test_within_one_uses_the_given_neighbours_not_arithmetic(self):
        # FilmFestival neighbours skip invalid scenes: 7's neighbours may be 5 and 9.
        hit = u("a", 0, (7,), {5}, neighbours=(5, 9))
        miss = u("a", 1, (6,), {5}, neighbours=())
        self.assertTrue(hit["flags"]["within_one"])
        self.assertFalse(miss["flags"]["within_one"])

    def test_a_broad_scene_set_earns_overlap_only_beside_its_excess(self):
        broad = u("a", 0, (10, 11, 12, 13), {10}, {10, 11})
        narrow = u("a", 1, (10, 11), {10}, {10, 11})
        self.assertTrue(broad["flags"]["set_overlap"])
        self.assertFalse(broad["flags"]["set_equal"])
        self.assertEqual(broad["excess"], 2)
        self.assertEqual(broad["gold_covered"], 1.0)
        self.assertTrue(narrow["flags"]["set_equal"])
        self.assertEqual(narrow["excess"], 0)
        summary = accuracy.summarise([broad, narrow], "confidence")
        self.assertEqual(summary["scene_set"]["excess_scenes"]["total"], 2)
        self.assertEqual(summary["scene_set"]["excess_scenes"]["units_with_excess"], 1)

    def test_the_onset_of_a_scene_set_decides_exact(self):
        late_onset = u("a", 0, (11, 10), {10}, {10, 11})
        self.assertFalse(late_onset["flags"]["exact"])
        self.assertTrue(late_onset["flags"]["span_aware"])

    def test_a_failed_unit_is_wrong_on_every_measure_and_counted(self):
        failed = accuracy.unit(
            "a", "s", 0, (), {10}, {10}, "failed", None, reason="omitted"
        )
        self.assertFalse(any(failed["flags"].values()))
        summary = accuracy.summarise([failed, u("a", 1, (10,), {10})], "confidence")
        self.assertEqual(summary["failure_reasons"], {"omitted": 1})
        self.assertEqual(
            summary["measures"]["exact"]["pooled"], {"n": 2, "hits": 1, "rate": 0.5}
        )

    def test_participant_average_is_not_the_pooled_rate(self):
        records = [u("a", i, (1,), {1}) for i in range(3)] + [u("b", 0, (2,), {1})]
        exact = accuracy.summarise(records, "confidence")["measures"]["exact"]
        self.assertEqual(exact["pooled"]["rate"], 0.75)
        self.assertEqual(exact["participant_average"], 0.5)
        self.assertEqual(exact["by_participant"]["b"]["hits"], 0)

    def test_targets_must_be_nested_and_non_empty(self):
        with self.assertRaises(accuracy.AccuracyError):
            accuracy.unit("a", "s", 0, (1,), {1}, {2}, "scene", None)
        with self.assertRaises(accuracy.AccuracyError):
            accuracy.unit("a", "s", 0, (1,), set(), set(), "scene", None)


class Scores(unittest.TestCase):
    def test_chosen_probability_reads_the_alternatives(self):
        self.assertEqual(accuracy.chosen_probability(3, [[3, 0.6], [4, 0.4]]), 0.6)
        self.assertEqual(accuracy.chosen_probability(5, [[3, 0.6], [4, 0.4]]), 0.0)
        self.assertIsNone(accuracy.chosen_probability(3, None))
        self.assertIsNone(accuracy.chosen_probability(3, [[3, "high"]]))
        self.assertIsNone(accuracy.chosen_probability(None, [[3, 0.6]]))

    def test_confidence_outside_the_unit_interval_is_no_score(self):
        self.assertIsNone(accuracy.ranking_score("confidence", 3, None, 1.5))
        self.assertIsNone(accuracy.ranking_score("confidence", 3, None, float("nan")))
        self.assertEqual(accuracy.ranking_score("confidence", 3, None, 0.7), 0.7)


class Coverage(unittest.TestCase):
    def test_ties_are_broken_by_recall_order_then_participant(self):
        # Four units tie at 0.9. Recall order keeps positions 0 and 1 at 50% coverage, both
        # wrong: 0 hits. Participant first would keep a0 and a2 (1 hit); input order would keep
        # b3 and a2 (2 hits).
        records = [
            u("b", 3, (1,), {1}, score=0.9),
            u("a", 2, (1,), {1}, score=0.9),
            u("b", 1, (2,), {1}, score=0.9),
            u("a", 0, (2,), {1}, score=0.9),
        ]
        cut = accuracy.coverage(records, (0.5,))["0.50"]
        self.assertEqual(cut["kept"], 2)
        self.assertEqual(cut["exact"]["hits"], 0)
        ordered = sorted(records, key=accuracy.rank_key)
        self.assertEqual(
            [(r["participant"], r["position"]) for r in ordered],
            [("a", 0), ("b", 1), ("a", 2), ("b", 3)],
        )

    def test_units_without_a_score_rank_last(self):
        records = [u("a", 0, (1,), {1}, score=None), u("a", 1, (2,), {1}, score=0.1)]
        ordered = sorted(records, key=accuracy.rank_key)
        self.assertEqual([r["position"] for r in ordered], [1, 0])

    def test_a_higher_score_ranks_first_and_floor_sets_the_cut(self):
        records = [u("a", i, (1 if i % 2 else 2,), {1}, score=i / 10) for i in range(5)]
        cut = accuracy.coverage(records, (0.5, 0.8))
        self.assertEqual(cut["0.50"]["kept"], 2)  # floor(2.5)
        self.assertEqual(cut["0.80"]["kept"], 4)
        self.assertEqual(cut["0.50"]["lowest_kept_score"], 0.3)
        self.assertEqual(
            cut["0.50"]["exact"]["hits"], 1
        )  # positions 4 (wrong) and 3 (right)

    def test_score_bands_close_the_last_band(self):
        records = [
            u("a", 0, (1,), {1}, score=1.0),
            u("a", 1, (1,), {1}, score=0.9),
            u("a", 2, (2,), {1}, score=0.89),
        ]
        bands = {b["band"]: b["exact"] for b in accuracy.bands(records)}
        self.assertEqual(bands["[0.9,1.0]"]["n"], 2)
        self.assertEqual(bands["[0.8,0.9)"], {"n": 1, "hits": 0, "rate": 0.0})


class ExactlyOnce(unittest.TestCase):
    def test_a_complete_set_passes(self):
        result = accuracy.reconcile({("a", 0), ("a", 1)}, [("a", 1), ("a", 0)])
        self.assertTrue(result["complete"])
        accuracy.require_complete(result)

    def test_omitted_duplicated_and_unexpected_rows_are_each_reported(self):
        result = accuracy.reconcile(
            {("a", 0), ("a", 1), ("a", 2)}, [("a", 0), ("a", 0), ("a", 1), ("b", 9)]
        )
        self.assertFalse(result["complete"])
        self.assertEqual(result["omitted"], [("a", 2)])
        self.assertEqual(result["duplicated"], [("a", 0)])
        self.assertEqual(result["unexpected"], [("b", 9)])
        with self.assertRaisesRegex(accuracy.AccuracyError, "1 omitted, 1 duplicated"):
            accuracy.require_complete(result)

    def test_a_duplicate_alone_is_refused(self):
        result = accuracy.reconcile({("a", 0)}, [("a", 0), ("a", 0)])
        with self.assertRaisesRegex(accuracy.AccuracyError, "duplicated"):
            accuracy.require_complete(result)

    def test_an_omission_alone_is_refused(self):
        result = accuracy.reconcile({("a", 0), ("a", 1)}, [("a", 0)])
        with self.assertRaisesRegex(accuracy.AccuracyError, "omitted"):
            accuracy.require_complete(result)


class Comparison(unittest.TestCase):
    def test_equal_target_counts_do_not_prove_identical_targets(self):
        for b in [u("a", 0, (1,), {2}, {1, 2}), u("a", 0, (1,), {1}, {1, 3})]:
            with self.assertRaisesRegex(accuracy.AccuracyError, "targets"):
                accuracy.compare([u("a", 0, (1,), {1}, {1, 2})], [b], "confidence")

    def test_no_coverage_is_unmeasured_and_ties_are_counted(self):
        rows = [u("a", i, (1,), {1}, score=0.9) for i in range(4)]
        cut = accuracy.coverage(rows)["0.50"]
        self.assertEqual((cut["tied_at_cut"], cut["tied_kept"]), (4, 2))
        comparison = accuracy.compare(rows[:1], rows[:1], "confidence")
        self.assertIsNone(comparison["coverage"]["0.50"]["change"])
        self.assertIn(
            "coverage 0.50: exact n/a", accuracy.comparison_headline(comparison)
        )

    def runs(self):
        incumbent = [
            u("a", 0, (1,), {1}),
            u("a", 1, (1,), {1}),
            u("b", 0, (1,), {1}),
            u("b", 1, (2,), {1}),
            u("c", 0, (2,), {1}),
        ]
        challenger = [
            u("a", 0, (1,), {1}),
            u("a", 1, (2,), {1}),  # a gets worse
            u("b", 0, (1,), {1}),
            u("b", 1, (1,), {1}),  # b gets better
            u("c", 0, (2,), {1}),  # c unchanged
        ]
        return incumbent, challenger

    def test_a_worsened_participant_is_counted_and_named(self):
        report = accuracy.compare(*self.runs(), "confidence")
        self.assertEqual(report["participants_worse"], 1)
        self.assertEqual(report["worse_participants"], ["a"])
        self.assertEqual(report["participants_better"], 1)
        self.assertEqual(report["participants_unchanged"], 1)
        per = report["measures"]["exact"]["by_participant"]
        self.assertEqual(per["a"]["change"], -0.5)
        self.assertEqual(per["b"]["change"], 0.5)
        self.assertEqual(report["measures"]["exact"]["pooled"]["change"], 0.0)

    def test_runs_over_different_units_are_refused(self):
        incumbent, challenger = self.runs()
        with self.assertRaises(accuracy.AccuracyError):
            accuracy.compare(incumbent, challenger[:-1], "confidence")

    def test_decision_aids_are_labelled_and_deterministic(self):
        first = accuracy.compare(*self.runs(), "confidence")["decision_aids"]
        second = accuracy.compare(*self.runs(), "confidence")["decision_aids"]
        self.assertEqual(first, second)
        self.assertIn("decision aid", first["note"])
        self.assertEqual(
            first["exact_sign_test"], {"better": 1, "worse": 1, "p_two_sided": 1.0}
        )

    def test_sign_test_is_exact(self):
        self.assertAlmostEqual(accuracy.sign_test(5, 0), 2 / 32)
        self.assertAlmostEqual(accuracy.sign_test(4, 1), 2 * 6 / 32)
        self.assertIsNone(accuracy.sign_test(0, 0))


class Split(unittest.TestCase):
    def test_the_split_is_deterministic_and_balanced(self):
        people = [f"p{i:02d}" for i in range(11)]
        first = accuracy.draw_split("salt-x", people)
        again = accuracy.draw_split("salt-x", list(reversed(people)))
        self.assertEqual(first, again)
        self.assertEqual((len(first["checking"]), len(first["tuning"])), (5, 6))
        self.assertEqual(set(first["checking"]) | set(first["tuning"]), set(people))
        self.assertFalse(set(first["checking"]) & set(first["tuning"]))

    def test_the_split_follows_the_documented_hash(self):
        import hashlib

        people = ["x", "y", "z", "w"]
        ranked = sorted(
            people, key=lambda p: hashlib.sha256(f"s:{p}".encode()).hexdigest()
        )
        self.assertEqual(
            accuracy.draw_split("s", people)["checking"], sorted(ranked[:2])
        )

    def test_unscored_participants_go_to_the_tuning_side(self):
        split = accuracy.draw_split("s", ["a", "b"], ["c"])
        self.assertIn("c", split["tuning"])
        self.assertNotIn("c", split["checking"])

    def test_a_cohort_whose_recorded_split_differs_from_its_rule_is_refused(self):
        good = cohort(["a", "b", "c", "d"])
        accuracy.check_cohort(good)
        bad = copy.deepcopy(good)
        bad["split"]["checking"], bad["split"]["tuning"] = (
            bad["split"]["tuning"],
            bad["split"]["checking"],
        )
        with self.assertRaisesRegex(
            accuracy.AccuracyError, "not the one its rule draws"
        ):
            accuracy.check_cohort(bad)

    def test_a_reserved_sherlock_participant_is_refused(self):
        with self.assertRaisesRegex(accuracy.AccuracyError, "reserved"):
            accuracy.check_cohort(cohort(["NN03", "NN09"], dataset="sherlock"))

    def test_sides_select_their_participants(self):
        c = cohort(["a", "b", "c", "d"], unscored={"d": "no gold"})
        accuracy.check_cohort(c)
        self.assertEqual(set(accuracy.expected_sessions(c, "all")), {"a", "b", "c"})
        self.assertEqual(
            sorted(accuracy.expected_sessions(c, "checking")), c["split"]["checking"]
        )
        tuning = set(accuracy.expected_sessions(c, "tuning"))
        self.assertEqual(tuning, set(c["split"]["tuning"]) - {"d"})

    def test_the_committed_cohorts_load_and_match_their_rule(self):
        for name in ("sherlock-development.json", "filmfestival-development.json"):
            loaded = accuracy.load_cohort(COHORTS / name)
            self.assertEqual(
                loaded["split"]["salt"], "storymodel4s-accuracy-split-20261211"
            )
        sherlock = accuracy.load_cohort(COHORTS / "sherlock-development.json")
        self.assertFalse(accuracy.RESERVED_SHERLOCK & set(sherlock["participants"]))
        self.assertEqual(sherlock["unscored"].keys(), {"NN05"})

    def test_a_cohort_is_written_and_read_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "c.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(cohort(["a", "b"]), handle)
            self.assertEqual(accuracy.load_cohort(path)["participants"], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
