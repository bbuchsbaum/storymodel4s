"""Tests for the FilmFestival accuracy mode (ff_score.py accuracy | compare-accuracy).

The reference, dictionary and predictions are the invented ones of test_ff_score.py.

Run from the repository root: python3 tools/filmfestival/test_ff_accuracy.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ff_score  # noqa: E402
from ff_score import accuracy  # noqa: E402
from test_ff_score import NONE, Base, film, scene  # noqa: E402

# Every row of p1 run-01 (rows 4-7 are film-only, non-film, cartoon and in-film search).
P1 = {1: scene(4), 2: scene(4), 3: scene(6), 4: film(1), 5: NONE, 6: NONE, 7: film(2)}


def doc(participant, session, answers, field="referent"):
    return {
        "participant": participant,
        "session": session,
        "units": [
            {"row": row, field: answer} for row, answer in sorted(answers.items())
        ],
    }


class Accuracy(Base):
    def test_both_commands_guard_the_checking_side_before_reading_files(self):
        import contextlib
        import io

        for cmd in ("accuracy", "compare-accuracy"):
            argv = [
                "--cohort",
                "missing",
                "--gold",
                "g",
                "--codes",
                "c",
                "--annotation",
                "a",
                "--output",
                "o",
            ]
            argv += (
                ["--manifest", "m", "p"]
                if cmd == "accuracy"
                else [
                    "--incumbent-manifest",
                    "i",
                    "--challenger-manifest",
                    "b",
                    "p",
                    "q",
                ]
            )
            self.assertEqual(
                ff_score.accuracy_parser(cmd).parse_args(argv).side, "tuning"
            )
            for side in ("checking", "all"):
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(
                        ff_score.accuracy_main(cmd, argv + ["--side", side]), 2
                    )
                self.assertIn("--acknowledge-checking", err.getvalue())

    def test_select_before_opening_replies_or_bundles(self):
        import json
        from unittest.mock import patch

        directory = os.path.join(self.dir.name, "pred")
        expected = {"p1": ["run-01"]}
        self.write("pred/p2_run-01.json", "{")
        self.write("pred/p2_run-02.bundle.json", "{")
        path = self.write("pred/p1_run-01.json", json.dumps(doc("p1", "run-01", P1)))

        def selected():
            return ff_score.selected_replies(
                directory, expected, self.film_of, self.valid
            )

        self.assertEqual(list(selected()), ["p1_run-01.json"])
        self.write("pred/p1_run-01.json", json.dumps(doc("p2", "run-01", P1)))
        with self.assertRaisesRegex(ff_score.ScoreError, "declared session"):
            selected()
        os.rename(path, path.replace(".json", ".bundle.json"))
        bundle = {
            "provenance": dict(
                participant="p1",
                session="run-01",
                protocol="p",
                condition="annotation",
                model="m",
                manifestSha256="x",
            ),
            "units": [],
        }
        with patch.object(ff_score.study_bundle, "load", return_value=bundle) as loader:
            self.assertEqual(list(selected()), ["p1_run-01.bundle.json"])
            self.assertTrue(
                all(
                    call.args[0].endswith("p1_run-01.bundle.json")
                    for call in loader.call_args_list
                )
            )

    def test_reference_filter_precedes_decoding(self):
        rows = [
            ("p1", "run-01", 1, 1, "3", "3"),
            ("p2", "run-01", 1, "invalid", "?", "?"),
        ]
        result = ff_score.ff_gold.load_gold(
            *self.files(rows), expected_rows=2, sessions={("p1", "run-01")}
        )
        self.assertEqual([r["participant"] for r in result], ["p1"])

    def test_oracle_bound_weights_every_participant_even_if_no_targets(self):
        from ff_tuning_bounds import bounds

        records, _ = self.records(
            [doc("p1", "run-01", P1), doc("p3", "run-01", {1: scene(6)})],
            {"p1": ["run-01"], "p3": ["run-01"]},
        )
        k = ("p1", "run-01", 1)
        self.assertEqual(
            bounds(records, {k}, {k: {3}})["max_mean_gain_points"], 16.6667
        )
        self.assertEqual(bounds(records, {k}, {k: {4}})["reachable"], 0)
        self.assertEqual(
            bounds(records, {k, ("p3", "run-01", 1)})["max_mean_gain_points"], 66.6667
        )

    def records(self, docs, expected, ranking="confidence"):
        named = {f"{d['participant']}_{d['session']}.json": d for d in docs}
        return ff_score.accuracy_records(
            self.gold, self.film_of, self.valid, named, "referent", expected, ranking
        )

    def test_exact_and_within_one_on_scene_specific_utterances(self):
        records, report = self.records(
            [doc("p1", "run-01", P1), doc("p3", "run-01", {1: scene(7)})],
            {"p1": ["run-01"], "p3": ["run-01"]},
        )
        summary = accuracy.summarise(records, "confidence")
        m = summary["measures"]
        # p1: 4 against {3} is beside it; 4 against {3, 4} is exact; 6 against {5, 7} is beside
        # 7 (5 is a title card, not a valid neighbour). p3: 7 against {7}.
        self.assertEqual(m["exact"]["by_participant"]["p1"]["hits"], 1)
        self.assertEqual(m["within_one"]["by_participant"]["p1"]["hits"], 3)
        self.assertEqual(m["exact"]["pooled"], {"n": 4, "hits": 2, "rate": 0.5})
        self.assertAlmostEqual(m["exact"]["participant_average"], (1 / 3 + 1) / 2)
        # Span-aware equals exact: the reference already is the utterance's scene set.
        self.assertEqual(m["span_aware"]["pooled"], m["exact"]["pooled"])
        self.assertEqual(
            report["exclusions"],
            {"p1": {"cartoon": 1, "film_only": 1, "film_search": 1, "nonfilm": 1}},
        )

    def test_a_session_outside_the_declaration_is_listed_and_not_scored(self):
        records, report = self.records(
            [doc("p2", "run-01", {1: scene(6)}), doc("p2", "run-02", {1: scene(18)})],
            {"p2": ["run-01"]},
        )
        self.assertEqual({r["session"] for r in records}, {"run-01"})
        self.assertEqual(report["files"]["outside_declared_sessions"], ["p2 run-02"])

    def test_an_omitted_utterance_refuses_the_run(self):
        answers = dict(P1)
        del answers[5]  # a non-film row: still an expected row
        with self.assertRaisesRegex(accuracy.AccuracyError, "1 omitted"):
            self.records([doc("p1", "run-01", answers)], {"p1": ["run-01"]})

    def test_a_duplicated_utterance_refuses_the_run(self):
        d = doc("p1", "run-01", P1)
        d["units"].append({"row": 1, "referent": scene(3)})
        with self.assertRaisesRegex(accuracy.AccuracyError, "1 duplicated"):
            self.records([d], {"p1": ["run-01"]})

    def test_a_missing_session_file_refuses_the_run(self):
        with self.assertRaisesRegex(
            accuracy.AccuracyError, "participant-session files"
        ):
            self.records(
                [doc("p1", "run-01", P1)], {"p1": ["run-01"], "p3": ["run-01"]}
            )

    def test_a_declared_session_without_reference_coding_is_refused(self):
        with self.assertRaisesRegex(ff_score.ScoreError, "does not code"):
            self.records(
                [doc("p3", "run-01", {1: scene(7)}), doc("p3", "run-02", {})],
                {"p3": ["run-01", "run-02"]},
            )

    def test_a_failed_answer_is_scored_wrong_and_counted(self):
        failed = {"status": "failed", "reason": "unparsable-chunk"}
        records, _ = self.records(
            [doc("p3", "run-01", {1: failed})], {"p3": ["run-01"]}
        )
        summary = accuracy.summarise(records, "confidence")
        self.assertEqual(summary["failure_reasons"], {"unparsable-chunk": 1})
        self.assertEqual(summary["measures"]["exact"]["pooled"]["hits"], 0)

    def test_a_time_answer_is_refused_in_accuracy_mode(self):
        timed = dict(scene(7), time="0:10", near=[7])
        with self.assertRaises(ff_score.ScoreError):
            self.records([doc("p3", "run-01", {1: timed})], {"p3": ["run-01"]})

    def test_the_ranking_score_comes_from_the_reply_alternatives(self):
        d = doc("p3", "run-01", {1: scene(7)})
        d["units"][0]["alts"] = [[6, 0.7], [7, 0.3]]
        records, _ = self.records([d], {"p3": ["run-01"]}, "alternative-probability")
        self.assertEqual(records[0]["score"], 0.3)

    def test_a_comparison_counts_the_participant_who_got_worse(self):
        expected = {"p1": ["run-01"], "p3": ["run-01"]}
        incumbent, _ = self.records(
            [doc("p1", "run-01", P1), doc("p3", "run-01", {1: scene(7)})], expected
        )
        better_p1 = {**P1, 1: scene(3)}
        challenger, _ = self.records(
            [doc("p1", "run-01", better_p1), doc("p3", "run-01", {1: scene(6)})],
            expected,
        )
        report = accuracy.compare(incumbent, challenger, "confidence")
        self.assertEqual(report["worse_participants"], ["p3"])
        self.assertEqual(report["participants_better"], 1)
        self.assertAlmostEqual(
            report["measures"]["exact"]["by_participant"]["p1"]["change"], 1 / 3
        )


if __name__ == "__main__":
    unittest.main()
