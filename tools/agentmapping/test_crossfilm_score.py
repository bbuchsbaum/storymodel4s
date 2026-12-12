"""No study data is needed for these counterexamples."""
import unittest
from dataclasses import replace

import crossfilm_score as s
import accuracy as ac
import ff_tuning_bounds as ff


def observation(
    study, person, film, position, scores=(0, 1, 1, 1), session="a", second=()
):
    return s.Paired(
        study,
        person,
        session,
        position,
        film,
        dict(zip((s.BASE, *s.VARIANTS), map(bool, scores))),
        frozenset(second),
    )


def fixture():
    return [
        observation(study, p, f, f)
        for study in s.STUDIES
        for p in ("a", "b")
        for f in ([1] if study == "sherlock" else [1, 2, 3, 4])
    ]


def screen(rows):
    return s.transfer(rows, {x: ["a", "b"] for x in s.STUDIES}, [1, 2, 3, 4])


def record(i, target, scene, near=()):
    return ac.unit(
        "x",
        "a",
        i,
        [] if scene is None else [scene],
        target,
        target,
        "none" if scene is None else "scene",
        None,
        neighbours=near,
    )


class Comparison(unittest.TestCase):
    def test_errors_by_reference_film_do_not_count_within_one_hits(self):
        records = [
            record(1, [1], 2, [1]),
            record(2, [1, 2], 1),
            record(3, [2], 3),
            record(4, [1], None),
            record(5, [4], 1),
        ]
        profile = ff.error_profile(
            records, {1: 7, 2: 7, 3: 7, 4: 8}, {("x", "a", i) for i in [1, 2]}
        )
        self.assertEqual(
            profile["total"],
            dict(
                single=4,
                multi=1,
                single_miss=4,
                multi_miss=0,
                adjacent=1,
                adjacent_below_08=1,
                no_scene=1,
                wrong_film=1,
                far_same_film=1,
                correct_below_08=1,
            ),
        )
        self.assertEqual(profile["by_film"][8]["wrong_film"], 1)

    def test_one_onset_in_a_two_scene_span_remains_a_multi_scene_miss(self):
        item = ac.unit("x", "a", 1, [2], [1], [1, 2], "scene", None, neighbours=[1])
        out = ff.error_profile([item], {1: 1, 2: 1}, set())["total"]
        self.assertEqual((out["multi_miss"], out["single"], out["adjacent"]), (1, 0, 1))

    def test_paired_wrong_to_wrong_and_right_to_right_exclude_unchanged(self):
        a = [record(i, [2, 3], n) for i, n in enumerate([1, 2, 3, 4, 5])]
        b = [record(i, [2, 3], n) for i, n in enumerate([2, 3, None, 1, 5])]
        self.assertEqual(
            ac.paired_changes(zip(a, b)),
            dict(
                units=5,
                incumbent_hits=2,
                challenger_hits=2,
                corrections=1,
                regressions=1,
                wrong_to_wrong=1,
                right_to_right=1,
            ),
        )

    def test_unrecovered_decisions_exclude_unreachable_and_unsent_misses(self):
        # Fix an adjacent error, lose a correct answer to a neighbour, confirm a
        # reachable miss, reject another, and change a distant miss to another
        # wrong answer. Omit an unreachable and an unsent miss from the reasons.
        def rows(scenes):
            near = {3: [7], 7: [3, 9], 9: [7, 12], 12: [9]}
            return [record(i, [7], n, near[n]) for i, n in enumerate(scenes)]

        first = rows([3, 7, 3, 3, 12, 3, 3])
        final = rows([7, 3, 3, 3, 9, 3, 3])
        reasons = (
            "changed",
            "changed",
            "confirmed",
            "row-mismatch",
            "changed",
            "confirmed",
        )
        rivals = [[3, 7]] * 4 + [[7, 9, 12], [3, 9]]
        sent = {("x", "a", i): v for i, v in enumerate(rivals)}
        result = s.stages(first, final, sent, dict(zip(sent, reasons)))
        self.assertEqual(
            result["adjacent"],
            dict(
                initial_misses=5, sent=4, reachable=3, recovered=1, lost_to_neighbour=1
            ),
        )
        self.assertEqual(
            result["unrecovered_reasons"],
            {"confirmed": 1, "row-mismatch": 1, "changed": 1},
        )

    def test_candidate_denominator_is_errors_actually_sent(self):
        a = [record(i, [2], n) for i, n in enumerate([1, 2, 3, 4])]
        b = [record(i, [2], n) for i, n in enumerate([2, 3, 1, 4])]
        sent = {("x", "a", i): v for i, v in enumerate([[1, 2], [2, 3], [3, 1]])}
        result = s.stages(a, b, sent, {k: "changed" for k in sent})
        self.assertEqual(
            [
                result[k]
                for k in (
                    "eligible",
                    "sent",
                    "correct_at_risk",
                    "initial_errors_sent",
                    "absent_from_candidates",
                )
            ],
            [4, 3, 1, 2, 1],
        )
        self.assertEqual(result["changes_on_sent"]["wrong_to_wrong"], 1)
        self.assertEqual(result["initial_errors_not_sent"], 1)
        self.assertEqual(result["initial_errors_reachable"], 1)
        self.assertEqual(result["reachable_not_recovered"], 0)
        self.assertEqual(result["recovered"], 1)
        with self.assertRaisesRegex(ac.AccuracyError, "outside candidate"):
            s.stages(
                a, b, {**sent, ("x", "a", 0): [1, 3]}, {k: "changed" for k in sent}
            )
        with self.assertRaisesRegex(ac.AccuracyError, "without a matching"):
            s.stages(a, b, {}, {})
        with self.assertRaises(ac.AccuracyError):
            s.stages(a, b[1:], sent, {k: "changed" for k in sent})


class Transfer(unittest.TestCase):
    def test_count_receipt_omits_names_without_splitting_people(self):
        rows = fixture()
        rows[0] = replace(
            rows[0],
            hits=dict(incumbent=True, first=False, uncertain=True, full=False),
            second=frozenset({"full"}),
        )
        original = s.count_rows(rows)
        renamed = [
            replace(r, person={"a": "zulu", "b": "alpha"}[r.person])
            for r in reversed(rows)
        ]
        self.assertEqual(original, s.count_rows(renamed))
        self.assertEqual(len(original), 10)
        self.assertEqual({r["person"] for r in original}, {1, 2})
        self.assertEqual(sum(r["full_broke"] for r in original), 1)
        self.assertEqual(sum(r["first_fixed"] for r in original), 9)
        self.assertEqual(sum(r["full_reads"] for r in original), 1)
        self.assertTrue(
            all("position" not in r and "session" not in r for r in original)
        )

    def test_tie_prefers_fewer_reads_then_order(self):
        rows = fixture()
        self.assertEqual(screen(rows)["candidate_for_review"], "first")
        for i, r in enumerate(rows):
            scores = dict(r.hits, first=False)
            rows[i] = replace(r, hits=scores, second=frozenset({"full"}))
        self.assertEqual(s.select(rows)["choice"], "uncertain")
        rows = [replace(r, second=frozenset()) for r in rows]
        self.assertEqual(s.select(rows)["choice"], "uncertain")

    def test_weaker_study_wins_over_larger_pooled_gain(self):
        rows = fixture()
        rows = [
            replace(
                r,
                hits=dict(
                    r.hits,
                    first=(r.study != "sherlock" or r.person == "a"),
                    full=False,
                    uncertain=(r.study == "sherlock" or r.film != 1),
                ),
            )
            for r in rows
        ]
        self.assertEqual(s.select(rows)["choice"], "uncertain")

    def test_one_title_cannot_carry_the_choice(self):
        rows = [
            replace(r, hits={k: False for k in r.hits}) if r.film != 1 else r
            for r in fixture()
        ]
        self.assertEqual(screen(rows)["selection"]["choice"], s.BASE)
        self.assertEqual(screen(rows)["omit_film"]["summary"]["mean"], 0)

    def test_omit_title_from_all_people_and_sessions(self):
        rows = fixture()
        extra = observation(
            "filmfestival", "b", 4, 2, session="repeat", second={"full"}
        )
        old = screen(rows + [extra])
        changed = [
            replace(
                r,
                hits=dict(r.hits, incumbent=True, first=False),
                second=frozenset({"full"}),
            )
            if r.film == 4
            else r
            for r in rows + [extra]
        ]
        new = screen(changed)
        fold = new["omit_film"]["folds"][4]
        self.assertEqual(fold["variants"], old["omit_film"]["folds"][4]["variants"])
        self.assertEqual(fold["variants"]["full"]["second_reads"], 0)
        self.assertEqual(fold["change"], -1)
        self.assertEqual(fold["n"], 3)
        self.assertEqual(new["omit_film"]["changed_choice"], 1)

    def test_omit_person_drops_both_sessions_but_keeps_other_study_namesake(self):
        rows = fixture() + [observation("filmfestival", "b", 3, 99, session="repeat")]
        rows = [
            replace(r, second=frozenset({"full"})) if r.person == "b" else r
            for r in rows
        ]
        result = screen(rows)
        fold = result["omit_person"]["filmfestival"]["folds"]["b"]
        self.assertEqual(fold["variants"]["full"]["second_reads"], 1)
        self.assertEqual(fold["n"], 5)

    def test_equal_people_in_each_title_and_equal_titles_despite_different_sizes(self):
        rows = fixture() + [
            observation("filmfestival", "a", 2, i + 20, (1, 0, 0, 0)) for i in range(3)
        ]
        result = screen(rows)["policy_films"]["first"]
        self.assertEqual(result["films"][2]["change"], 0.25)
        self.assertEqual(result["summary"]["mean"], 0.8125)

    def test_missing_cell_is_visible_and_missing_entire_film_blocks(self):
        rows = [
            r
            for r in fixture()
            if r.film != 4 and not (r.film == 3 and r.person == "a")
        ]
        out = screen(rows)
        self.assertEqual(out["omit_film"]["folds"][3]["missing"], ["a"])
        self.assertIsNone(out["omit_film"]["folds"][4]["change"])
        self.assertFalse(out["screen_passed"])
        self.assertEqual(out["candidate_for_review"], s.BASE)

    def test_duplicated_rows_cannot_weight_selection(self):
        rows = fixture()
        with self.assertRaises(ac.AccuracyError):
            screen(rows + rows[:1])
