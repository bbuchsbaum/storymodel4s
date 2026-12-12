"""Use invented cells, scenes and unit keys for paired scoring and fold checks."""
from copy import deepcopy
from fractions import Fraction
import unittest

import conservative_score as score
import conservative_screen as screen
from test_conservative import sample, response

rule = score.rule
ac = score.ac


def cell(study="sherlock", person=1, film=1, n=20, delta=1):
    return dict(
        study=study,
        person=person,
        film=film,
        units=n,
        current=n // 2,
        pairs=abs(delta),
        supported=abs(delta),
        changed=abs(delta),
        fixed=max(0, delta),
        lost=max(0, -delta),
        wrong_to_wrong=0,
        right_to_right=0,
    )


def synthetic():
    rows = [cell(person=p, n=145 + (p == 1) * 3) for p in range(1, 6)]
    ff = [
        cell("filmfestival", p, (p + i) % 10 + 1, 22)
        for p in range(1, 9)
        for i in range(8 + (p <= 2))
    ]
    ff[0]["units"] += 31
    return rows + ff


class Screen(unittest.TestCase):
    def test_passing_everywhere_reselects_on_each_training_fold(self):
        result = screen.screen(synthetic())
        self.assertTrue(result["passed"])
        self.assertEqual(len(result["omit_film"]["folds"]), 10)
        self.assertEqual(result["omit_film"]["changed_choice"], 0)
        self.assertEqual(len(result["omit_person"]["filmfestival"]["folds"]), 8)
        self.assertEqual(len(result["omit_person"]["sherlock"]["folds"]), 5)
        self.assertAlmostEqual(result["omit_film"]["mean"], result["full"]["film_mean"])

    def test_omitted_title_cannot_elect_its_own_rule(self):
        rows = synthetic()
        for r in rows:
            if r["study"] == "filmfestival" and r["film"] > 2:
                r.update(fixed=0, changed=0)
        result = screen.screen(rows)
        self.assertTrue(result["full"]["selected"])
        self.assertEqual(result["omit_film"]["changed_choice"], 2)
        self.assertEqual(result["omit_film"]["mean"], 0)
        self.assertFalse(result["passed"])

    def test_omission_removes_the_whole_person_and_preserves_the_other_study(self):
        rows = synthetic()
        for r in rows:
            if r["study"] == "filmfestival" and r["person"] != 1:
                r.update(fixed=0, changed=0)
        result = screen.screen(rows)
        self.assertTrue(result["full"]["selected"])
        self.assertEqual(result["omit_person"]["filmfestival"]["changed_choice"], 1)
        self.assertEqual(result["omit_person"]["filmfestival"]["mean"], 0)
        self.assertEqual(result["omit_person"]["sherlock"]["changed_choice"], 0)

    def test_loss_after_dropping_best_film_fails_despite_pooled_gain(self):
        rows = [
            cell(),
            cell("filmfestival", 1, 1, 20, 5),
            cell("filmfestival", 1, 2, 10, -1),
        ]
        self.assertGreater(screen.choose(rows)["changes"]["filmfestival"], 0)
        self.assertEqual(screen.choose(rows)["without_best"], -0.1)
        self.assertFalse(screen.choose(rows)["selected"])

    def test_mean_first_per_person_and_tie_stays_current(self):
        rows = [cell(n=30), cell(person=2, n=15), cell(person=3, n=10, delta=-1)]
        self.assertEqual(screen.mean(screen.gains(rows)), Fraction(0))
        rows.extend([cell("filmfestival", 1, 1), cell("filmfestival", 1, 2)])
        self.assertFalse(screen.choose(rows)["selected"])

    def test_rejects_a_missing_cell_repeat_session_and_impossible_counts(self):
        rows = synthetic()
        with self.assertRaisesRegex(ValueError, "population"):
            screen.screen(rows[:-1])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            screen.screen(rows + [rows[-1]])
        for change in (
            dict(changed=2),
            dict(fixed=True),
            dict(supported=0),
            dict(current=21),
            dict(study="repeat"),
        ):
            with self.assertRaisesRegex(ValueError, "invalid"):
                screen.validate([dict(cell(), **change)])


class Decisions(unittest.TestCase):
    def setUp(self):
        c = sample()
        self.trial = score.trial_io.Trial({}, {0: c}, {})
        proposal = rule.judge(c, rule.FIELDS, [response()])
        self.decisions = {0: rule.resolve(c, proposal, proposal)}
        score.reconcile(self.trial, self.decisions)

    def test_no_unit_or_field_can_be_silently_dropped(self):
        with self.assertRaisesRegex(ac.AccuracyError, "inventory"):
            score.reconcile(self.trial, {})
        del self.decisions[0]["referent"]
        with self.assertRaisesRegex(ac.AccuracyError, "missing field"):
            score.reconcile(self.trial, self.decisions)

    def test_one_check_cannot_override_a_missing_or_negative_second_check(self):
        for change, message in (
            (dict(challenge=None), "incomplete challenge"),
            (dict(challenge=dict(reason="supports-current")), "override"),
            (dict(pair=(3, 7)), "different candidate pair"),
        ):
            copy = deepcopy(self.decisions)
            copy[0]["referent"].update(change)
            with self.assertRaisesRegex(ac.AccuracyError, message):
                score.reconcile(self.trial, copy)

    def test_paired_counts_include_unchanged_units_and_preserve_correct_to_correct(
        self,
    ):
        def scored(i, prediction):
            return ac.unit("P", "S", i, [prediction], [3, 12], [3, 12], "scene", 0.8)

        a, b = scored(1, 3), scored(1, 12)
        protected = scored(2, 3)
        ds = {
            ("P", "S", 1): self.decisions[0]["referent"],
            ("P", "S", 2): dict(pair=None, challenge=None, changed=False),
        }
        pairs = [a, protected], [protected, b]
        report = score.compare_rows(*pairs, ds)
        self.assertEqual(report["units"], 2)
        self.assertEqual(report["right_to_right"], 1)
        self.assertEqual(report["corrections"], 0)
        self.assertEqual(
            score.cells("sherlock", *pairs, dict.fromkeys(ds, 1), ds),
            [dict(cell(n=2), current=2, fixed=0, right_to_right=1)],
        )
        with self.assertRaisesRegex(ac.AccuracyError, "protected"):
            score.compare_rows(pairs[0], [scored(2, 12), b], ds)

    def test_changed_scene_must_be_the_scored_scene(self):
        a, b = [ac.unit("P", "S", 1, [p], [12], [12], "scene", 0.8) for p in (3, 7)]
        ds = {("P", "S", 1): self.decisions[0]["referent"]}
        with self.assertRaisesRegex(ac.AccuracyError, "differs from decision"):
            score.compare_rows([a], [b], ds)
