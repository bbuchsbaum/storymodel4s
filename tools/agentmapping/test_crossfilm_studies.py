"""Paired-arm reconciliation and control populations, without any private inputs."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crossfilm as cf  # noqa: E402
import accuracy as ac  # noqa: E402


def record(i, scene):
    return ac.unit("x", "a", i, [scene], [2], [2], "scene", 1.0)


class PairedIntegration(unittest.TestCase):
    def test_dropped_regression_in_every_arm_does_not_silently_change_rank(self):
        targets = {("x", "a", 1): 1, ("x", "a", 2): 1}
        arms = {
            p: [record(1, 2), record(2, 2 if p == "incumbent" else 1)]
            for p in cf.POLICIES
        }
        audits = {p: {k: {"second": False} for k in targets} for p in cf.score.VARIANTS}
        complete = cf.selection_rows("sherlock", arms, audits, targets)
        self.assertEqual([r.delta("full") for r in complete], [0, -1])
        with self.assertRaisesRegex(ac.AccuracyError, "omitted"):
            cf.selection_rows(
                "sherlock", {p: rows[:1] for p, rows in arms.items()}, audits, targets
            )

    def test_duplicate_and_changed_reference_are_refused(self):
        targets = {("x", "a", 1): 1}
        arms = {p: [record(1, 2)] for p in cf.POLICIES}
        audits = {p: {k: {"second": False} for k in targets} for p in cf.score.VARIANTS}
        arms["full"].append(record(1, 3))
        with self.assertRaisesRegex(ac.AccuracyError, "duplicated"):
            cf.selection_rows("sherlock", arms, audits, targets)
        arms["full"] = [dict(record(1, 2), exact_targets=[3])]
        with self.assertRaisesRegex(ac.AccuracyError, "endpoints"):
            cf.selection_rows("sherlock", arms, audits, targets)

    def test_control_regression_does_not_credit_a_scene_in_the_right_film(self):
        gold = [
            dict(participant="x", session="a", row=i, cls=c, film=1 if i == 1 else None)
            for i, c in enumerate(["nonfilm", "film_only", "film_search"])
        ]
        docs = {}
        for policy in cf.POLICIES:
            docs[policy] = {}
            for u in gold:
                prediction = (
                    {"kind": "none"} if u["row"] != 1 else {"kind": "film", "film": 1}
                )
                if policy == "full":
                    prediction = {"kind": "scene", "scene": 11}
                docs[policy]["x", "a", u["row"]] = {
                    "referent": dict(prediction, status="answered")
                }
        out = cf.controls(gold, {11: 1}, {11}, docs)
        self.assertEqual(out["film_only"]["full"]["regressions"], 1)
        self.assertEqual(out["nonfilm"]["full"]["false_scenes"], 1)
        self.assertNotIn("correct", out["film_search"]["full"])

    def test_field_ablation_freezes_opening_weights_even_when_referent_changes(self):
        first = [record(i, 1) for i in range(2)]
        full = [record(0, 2), record(1, 1)]
        docs = {
            "first": {("x", "a", i): dict(alts=[[1, 1]]) for i in range(2)},
            "full": {("x", "a", i): dict(alts=[[2, 1]]) for i in range(2)},
        }
        disabled = cf.ablate(full, first, docs, "full", "narrative", "referent")
        self.assertEqual(disabled["exact"]["hits"], 1)
        self.assertEqual(disabled["participant_average"], 0.5)
        self.assertEqual(disabled["change_from_first"], 0.5)
        self.assertEqual(disabled["coverage"]["0.50"]["exact"]["hits"], 0)
        self.assertEqual(
            cf.ablate(full, first, docs, "full", "referent", "referent")["exact"][
                "hits"
            ],
            0,
        )

    def test_ablation_weights_people_equally_when_unit_counts_differ(self):
        first = [record(i, 1) for i in range(2)] + [dict(record(0, 1), participant="y")]
        full = [*first[:2], dict(record(0, 2), participant="y")]
        docs = {"first": {cf.row_key(r): dict(alts=[]) for r in first}}
        result = cf.ablate(full, first, docs, "full", "narrative", "referent")
        self.assertEqual(result["exact"]["rate"], 1 / 3)
        self.assertEqual(result["change_from_first"], 1 / 2)

    def test_replaying_a_smaller_set_cannot_alter_a_shared_second_decision(self):
        def review(policy):
            row = dict(
                u=1,
                row=1,
                opening=None,
                initialFilmNumbers={},
                mentions=[],
                initialEvidenceIncomplete=True,
                uncertain=True,
                shift=False,
                different=False,
                candidates=[2, 1],
                second=policy != "first",
            )
            row["fields"] = {
                f: dict(
                    initial=dict(kind="scene", scene=1),
                    reason="confirmed" if row["second"] else "not-requested",
                )
                for f in cf.FIELDS
            }
            return row

        arms = {p: dict(review=[review(p)]) for p in cf.score.VARIANTS}
        cf.validate_decisions(arms)
        item = arms["uncertain"]["review"][0]
        item["second"] = False
        with self.assertRaisesRegex(ac.AccuracyError, "trigger"):
            cf.validate_decisions(arms)
        item["second"] = True
        item["fields"]["referent"]["reason"] = "changed"
        with self.assertRaisesRegex(ac.AccuracyError, "shared comparison"):
            cf.validate_decisions(arms)
        item["candidates"] = [1, 2]
        with self.assertRaisesRegex(ac.AccuracyError, "first reading"):
            cf.validate_decisions(arms)

    def test_live_wall_time_is_not_client_time_or_offline_replay_time(self):
        replay = dict(
            requestsSha256="w",
            calls=2,
            client_seconds=10,
            mode="replay",
            elapsed_seconds=0.125,
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(
                cf.live_elapsed(root, "first", replay)["invocation_seconds"]
            )
            log = root / "first.log"
            cf.driver.write(log, dict(replay, mode="live", elapsed_seconds=6))
            self.assertEqual(
                cf.live_elapsed(root, "first", replay),
                dict(invocation_seconds=6, resumed=None),
            )
            log.write_text(
                '{"mode":"live","elapsed_seconds":6,"resumed":true,"requestsSha256":"w","calls":2,"client_seconds":10}'
            )
            self.assertEqual(
                cf.live_elapsed(root, "first", replay),
                dict(invocation_seconds=6, resumed=True),
            )
            log.rename(root / "first-continued.log")
            log.write_text("interrupted")
            self.assertEqual(
                cf.live_elapsed(root, "first", replay),
                dict(invocation_seconds=6, resumed=True),
            )
            with self.assertRaisesRegex(ac.AccuracyError, "timing"):
                cf.live_elapsed(root, "first", dict(replay, requestsSha256="different"))

    def test_reported_move_is_not_an_inferred_reference_boundary(self):
        base = [record(0, 2), record(1, 1), record(2, 1)]
        final = [record(0, 3), record(1, 2), record(2, 1)]
        for arm in (base, final):
            arm[1] = dict(arm[1], span_targets=[2, 3], span_scenes=2)
        first = {
            cf.row_key(r): dict(shift=i == 0, different=i != 2)
            for i, r in enumerate(base)
        }
        slices = cf.groups_by_target("sherlock", base, final, first)
        self.assertEqual(slices["single_move"]["regressions"], 1)
        self.assertEqual(slices["multi_no_move"]["corrections"], 1)
        self.assertEqual(slices["multi_move"]["units"], 0)
        self.assertEqual(slices["different"]["units"], 2)
        self.assertEqual(slices["same_or_unknown"]["units"], 1)

    def test_duplicate_old_answer_does_not_move_to_another_unit(self):
        rows, _, issues = cf.baseline(
            "sherlock",
            dict(units=[dict(u=0, row=0), dict(u=1, row=1)]),
            [dict(units=[0, 1], key="k")],
            {
                "k": (
                    [
                        dict(u=0, narrative=8),
                        dict(u=0, narrative=9),
                        dict(u=2, narrative=1),
                        dict(u=1, narrative=None),
                    ],
                    [],
                )
            },
        )
        self.assertEqual(issues["outside"], 1)
        self.assertEqual(issues["repeated"], 1)
        self.assertEqual(rows[0]["narrative"]["status"], "failed")
        self.assertEqual(rows[1]["narrative"]["kind"], "none")

    def test_a_wrong_first_answer_is_distinct_from_a_missing_second_call(self):
        with self.assertRaisesRegex(ac.AccuracyError, "different number"):
            cf.check_receipts([], [{"key": "x"}], {})
        receipt = {"keys": [dict(key="k", resultSha256="0" * 64)]}
        with self.assertRaisesRegex(ac.AccuracyError, "did not use"):
            cf.check_receipts(
                [receipt], [{"key": "x"}], {"x": ([], [("k", {"result": "{}"})])}
            )
