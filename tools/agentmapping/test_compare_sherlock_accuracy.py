"""Tests for the Sherlock accuracy scorer (compare_sherlock.py score | compare-runs).

Every input is invented: a two-participant coding rule, gold table, support, span tables and
map_llm-format run files. No recall text exists anywhere in them.

Run from the repository root: python3 tools/agentmapping/test_compare_sherlock_accuracy.py
"""

import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import accuracy  # noqa: E402
import compare_sherlock  # noqa: E402

NAMES = {
    "NN03": "NN03_AAA_000001_final",
    "NN04": "NN04_BBB_000002_final",
    "NN05": "NN05_CCC_000003_final",
}
# Gold, TR 1 s. Subject 3 (NN03): scene 1 [0,10], 2 [10,20], 3 [20,30]. Subject 4 (NN04): 5 [0,10].
GOLD = [(3, 1, 0, 10), (3, 2, 10, 20), (3, 3, 20, 30), (4, 5, 0, 10), (99, 7, 0, 5)]
# participant: [(position, gold scene or None, exclusion, onset s, last word onset s)]
SUPPORT = {
    "NN03": [
        (0, 1, None, 1, 5),
        (1, 1, None, 8, 12),
        (2, 3, None, 22, 24),
        (3, None, "outside-coded-intervals", 40, 41),
    ],
    "NN04": [(0, 5, None, 1, 2), (1, 5, None, 3, 4)],
    "NN05": [(0, None, "no-gold-source", 1, 2)],
}
# The incumbent's narrative answers by participant and position.
INCUMBENT = {"NN03": {0: 1, 1: 2, 2: 2, 3: 9}, "NN04": {0: 9, 1: None}}


def unit_id(position):
    return f"story:abc123:u{position}"


class CrossFilmBundle(unittest.TestCase):
    def test_short_identity_is_exact_and_does_not_accept_a_prefix(self):
        self.assertEqual(compare_sherlock.short_name("NN03"), "NN03")
        self.assertIsNone(compare_sherlock.short_name("NN031"))

    def test_ordered_mentions_are_not_alternatives_or_a_missing_opening(self):
        row = {
            "u": 0,
            "row": 0,
            "extras": {"alts": [[1, 0.9], [5, 0.1]], "path": [1, 2, 1]},
            "narrative": {
                "stated": {"status": "answered", "kind": "scene", "scene": 1}
            },
        }
        doc = {
            "schema": compare_sherlock.study_bundle.SCHEMA,
            "units": [row],
            "provenance": {"session": "recall", "protocol": "cross-film/v1"},
        }

        def read():
            return compare_sherlock.run_units(doc, "narrative")[0][1]

        self.assertEqual(read()["scenes"], (1, 2))
        row["extras"]["path"] = [2]
        with self.assertRaises(accuracy.AccuracyError):
            read()
        row["narrative"]["stated"] = {"status": "answered", "kind": "none"}
        self.assertEqual(read(), {"status": "null"})


class Fixture:
    def __init__(self, root):
        self.root = pathlib.Path(root)
        self.rule = self.write(
            "rule.json",
            json.dumps(
                {
                    "trSeconds": 1.0,
                    "participants": [
                        {"participant": 3, "goldSubject": 3, "eligibility": "eligible"},
                        {"participant": 4, "goldSubject": 4, "eligibility": "eligible"},
                        {
                            "participant": 5,
                            "goldSubject": None,
                            "eligibility": "no-gold-source",
                        },
                    ],
                }
            ),
        )
        self.gold = self.write(
            "gold.csv",
            "Subject,Scene,Onset,Offset\n"
            + "".join(f"{s},{scene},{lo},{hi}\n" for s, scene, lo, hi in GOLD),
        )
        rows = [
            {
                "participant": NAMES[p],
                "id": unit_id(pos),
                "goldScene": gold,
                "exclusion": ex,
            }
            for p, units in SUPPORT.items()
            for pos, gold, ex, _, _ in units
        ]
        self.support = self.write(
            "support.json", json.dumps({"partition": "development", "rows": rows})
        )
        self.spans = self.root / "spans"
        self.spans.mkdir()
        for p, units in SUPPORT.items():
            table = (
                "unit\tunitId\trecallOnsetSeconds\trecallLastWordOnsetSeconds\n"
                + "".join(
                    f"{pos}\t{unit_id(pos)}\t{lo}\t{hi}\n"
                    for pos, _, _, lo, hi in units
                )
            )
            (self.spans / f"recall-map-{NAMES[p]}.tsv").write_text(
                table, encoding="utf-8"
            )
        scored, unscored = ["NN03", "NN04"], {"NN05": "no gold"}
        self.cohort_doc = {
            "schema": accuracy.COHORT_SCHEMA,
            "dataset": "sherlock",
            "name": "test",
            "participants": ["NN03", "NN04", "NN05"],
            "unscored": unscored,
            "sessions": {p: ["recall"] for p in scored},
            "split": {
                "rule": accuracy.SPLIT_RULE,
                "salt": "t",
                **accuracy.draw_split("t", scored, list(unscored)),
            },
        }
        self.cohort = self.write("cohort.json", json.dumps(self.cohort_doc))

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def run(self, name, answers, alts=None, extra_units=None, drop=None):
        directory = self.root / name
        directory.mkdir()
        for p, by_position in answers.items():
            units = [
                {
                    "index": pos,
                    "id": unit_id(pos),
                    "narrative": scene,
                    "referent": scene,
                    "alts": (alts or {}).get((p, pos)),
                    "conf": 0.5,
                }
                for pos, scene in sorted(by_position.items())
                if (p, pos) != drop
            ] + [u for q, u in (extra_units or []) if q == p]
            doc = {"participant": NAMES[p], "missing": [], "units": units}
            (directory / f"{NAMES[p]}.json").write_text(
                json.dumps(doc), encoding="utf-8"
            )
        return str(directory)

    def score(self, directory, side="all", ranking="alternative-probability"):
        return compare_sherlock.score_run(
            directory,
            accuracy.check_cohort(self.cohort_doc),
            side,
            "narrative",
            ranking,
            self.support,
            self.gold,
            str(self.spans),
            self.rule,
        )


class SherlockAccuracy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.f = Fixture(self.tmp.name)

    def test_default_side_and_checking_acknowledgement(self):
        output = pathlib.Path(self.tmp.name) / "receipt.json"
        args = [
            "score",
            "--cohort",
            self.f.cohort,
            "--support",
            self.f.support,
            "--gold",
            self.f.gold,
            "--spans",
            str(self.f.spans),
            "--rule",
            self.f.rule,
            "--output",
            str(output),
            self.f.run("inc", INCUMBENT),
        ]
        for side in ("all", "checking"):
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(compare_sherlock.main(args + ["--side", side]), 2)
            self.assertIn("--acknowledge-checking", err.getvalue())
            self.assertFalse(output.exists())
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(compare_sherlock.main(args), 0)
        self.assertIn("side: tuning", out.getvalue())
        self.assertEqual(json.loads(output.read_text())["cohort"]["side"], "tuning")

    def test_checking_file_stays_closed_in_tuning_score_and_comparison(self):
        directory = self.f.run("inc", INCUMBENT)
        checking = self.f.cohort_doc["split"]["checking"][0]
        (pathlib.Path(directory) / f"{NAMES[checking]}.json").write_text("{")
        for command in ("score", "compare-runs"):
            report = self.f.root / f"{command}.json"
            args = [
                command,
                "--cohort",
                self.f.cohort,
                "--support",
                self.f.support,
                "--gold",
                self.f.gold,
                "--spans",
                str(self.f.spans),
                "--rule",
                self.f.rule,
                "--output",
                str(report),
                directory,
            ]
            if command == "compare-runs":
                args.append(directory)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(compare_sherlock.main(args), 0)
            self.assertNotIn(
                checking,
                json.loads(report.read_text())["measures"]["exact"]["by_participant"],
            )

    def test_span_identity_even_when_position_matches(self):
        path = self.f.spans / f"recall-map-{NAMES['NN03']}.tsv"
        path.write_text(path.read_text().replace("abc123:u0", "def456:u0"))
        with self.assertRaisesRegex(accuracy.AccuracyError, "span identity"):
            self.f.score(self.f.run("inc", INCUMBENT))

    def test_stage_trace_is_bound_to_table_bytes(self):
        path = self.f.spans / f"recall-map-{NAMES['NN03']}.tsv"
        path.write_text(
            "".join(
                line.split("\t")[0] + "\t" + line.split("\t", 2)[2]
                for line in path.read_text().splitlines(True)
            )
        )
        trace = {
            "reportSha256": compare_sherlock.sha256_file(path),
            "units": [{"unit": i, "unitId": unit_id(i)} for i in range(4)],
        }
        sidecar = pathlib.Path(str(path) + ".stages.json")
        sidecar.write_text(json.dumps(trace))
        directory = self.f.run("inc", INCUMBENT)
        self.assertEqual(len(self.f.score(directory)[0]), 5)
        path.write_text(path.read_text() + "\n")
        with self.assertRaisesRegex(accuracy.AccuracyError, "span table digest"):
            self.f.score(directory)

    def test_onset_gold_is_never_added_to_an_unrelated_span(self):
        path = self.f.spans / f"recall-map-{NAMES['NN03']}.tsv"
        path.write_text(path.read_text().replace("u0\t1\t5", "u0\t14\t15"))
        with self.assertRaisesRegex(accuracy.AccuracyError, "onset gold outside"):
            self.f.score(self.f.run("inc", INCUMBENT))

    def test_scene_path_counts_revisits_once_and_rejects_wrong_opening(self):
        directory = self.f.run("inc", INCUMBENT)
        file = pathlib.Path(directory) / f"{NAMES['NN03']}.json"
        doc = json.loads(file.read_text())
        row = doc["units"][1]
        row["path"] = [2, 1, 2, 5]
        file.write_text(json.dumps(doc))
        record = self.f.score(directory)[0][1]
        self.assertEqual(record["predicted"], [2, 1, 5])
        self.assertEqual(record["excess"], 1)
        self.assertFalse(record["flags"]["exact"])
        row["path"] = [1, 2]
        file.write_text(json.dumps(doc))
        with self.assertRaisesRegex(accuracy.AccuracyError, "scene path"):
            self.f.score(directory)

    def test_bundle_readers_keep_original_unit_numbers(self):
        from test_compare_sherlock import V1_FIXTURE, v2_unit

        legacy = compare_sherlock.read_bundle.load(V1_FIXTURE)
        records = compare_sherlock.run_units(legacy, "narrative")
        self.assertEqual([r[0] for r in records], [u["index"] for u in legacy["units"]])
        v2 = {
            "schema": compare_sherlock.study_bundle.SCHEMA,
            "provenance": {"session": "recall"},
            "units": [v2_unit(0)],
        }
        self.assertEqual(
            compare_sherlock.run_units(v2, "narrative")[0][:2],
            (0, {"status": "choice", "scene": 3}),
        )
        v2["units"][0]["row"] = 1
        with self.assertRaisesRegex(accuracy.AccuracyError, "has row"):
            compare_sherlock.run_units(v2, "narrative")

    def test_the_three_measures_on_a_hand_built_run(self):
        records, report = self.f.score(self.f.run("inc", INCUMBENT))
        summary = accuracy.summarise(records, "alternative-probability")
        m = summary["measures"]
        # NN03: unit 0 exact; unit 1 answers 2, inside the span [8,12] that covers 1 and 2;
        # unit 2 answers 2 against gold 3, adjacent but outside its span. NN04: 9 and none.
        self.assertEqual(m["exact"]["by_participant"]["NN03"]["hits"], 1)
        self.assertEqual(m["span_aware"]["by_participant"]["NN03"]["hits"], 2)
        self.assertEqual(m["within_one"]["by_participant"]["NN03"]["hits"], 3)
        self.assertEqual(m["exact"]["pooled"], {"n": 5, "hits": 1, "rate": 0.2})
        self.assertAlmostEqual(m["exact"]["participant_average"], (1 / 3 + 0) / 2)
        self.assertEqual(summary["prediction_kinds"], {"none": 1, "scene": 4})
        self.assertEqual(summary["scene_set"]["multi_scene_units"], 1)
        self.assertEqual(report["exclusions"], {"NN03": {"outside-coded-intervals": 1}})
        self.assertEqual(report["eligible_units"], 5)

    def test_a_reserved_participants_file_is_never_opened(self):
        directory = self.f.run("inc", INCUMBENT)
        # Not JSON: opening it would refuse the run.
        (pathlib.Path(directory) / "NN09_ZZZ_000009_final.json").write_text(
            "{", "utf-8"
        )
        _, report = self.f.score(directory)
        self.assertEqual(report["files"]["reserved_not_opened"], 1)
        self.assertNotIn("NN09", json.dumps(report))

    def test_an_unscored_participants_file_is_listed_not_read(self):
        directory = self.f.run("inc", INCUMBENT)
        (pathlib.Path(directory) / f"{NAMES['NN05']}.json").write_text("{", "utf-8")
        _, report = self.f.score(directory)
        self.assertEqual(report["files"]["outside_cohort"], ["NN05"])

    def test_an_omitted_unit_refuses_the_run(self):
        directory = self.f.run("inc", INCUMBENT, drop=("NN03", 1))
        with self.assertRaisesRegex(accuracy.AccuracyError, "1 omitted"):
            self.f.score(directory)

    def test_an_omitted_excluded_unit_also_refuses_the_run(self):
        directory = self.f.run("inc", INCUMBENT, drop=("NN03", 3))
        with self.assertRaisesRegex(accuracy.AccuracyError, "omitted"):
            self.f.score(directory)

    def test_a_duplicated_unit_refuses_the_run(self):
        repeat = {"index": 0, "id": unit_id(0), "narrative": 1, "referent": 1}
        directory = self.f.run("inc", INCUMBENT, extra_units=[("NN03", repeat)])
        with self.assertRaisesRegex(accuracy.AccuracyError, "1 duplicated"):
            self.f.score(directory)

    def test_an_unexpected_unit_refuses_the_run(self):
        stray = {"index": 50, "id": unit_id(50), "narrative": 1, "referent": 1}
        directory = self.f.run("inc", INCUMBENT, extra_units=[("NN04", stray)])
        with self.assertRaisesRegex(accuracy.AccuracyError, "1 unexpected"):
            self.f.score(directory)

    def test_a_missing_participant_file_refuses_the_run(self):
        directory = self.f.run("inc", {"NN03": INCUMBENT["NN03"]})
        with self.assertRaisesRegex(accuracy.AccuracyError, "participant files"):
            self.f.score(directory)

    def test_two_files_for_one_participant_refuse_the_run(self):
        directory = pathlib.Path(self.f.run("inc", INCUMBENT))
        copy = (directory / f"{NAMES['NN04']}.json").read_text("utf-8")
        (directory / "NN04_BBB_000002_final.copy.json").write_text(copy, "utf-8")
        with self.assertRaisesRegex(accuracy.AccuracyError, "duplicated"):
            self.f.score(str(directory))

    def test_a_missing_reply_is_a_failed_unit_not_a_none(self):
        directory = pathlib.Path(self.f.run("inc", INCUMBENT))
        path = directory / f"{NAMES['NN04']}.json"
        doc = json.loads(path.read_text("utf-8"))
        doc["missing"] = [1]
        path.write_text(json.dumps(doc), "utf-8")
        records, _ = self.f.score(str(directory))
        summary = accuracy.summarise(records, "confidence")
        self.assertEqual(summary["failure_reasons"], {"missing-reply": 1})

    def test_coverage_ranks_by_the_chosen_scenes_alternative_probability(self):
        alts = {
            ("NN03", 0): [[1, 0.9]],
            ("NN03", 1): [[2, 0.2], [1, 0.8]],
            ("NN03", 2): [[2, 0.3]],
            ("NN04", 0): [[9, 0.95]],
        }
        records, _ = self.f.score(self.f.run("inc", INCUMBENT, alts=alts))
        scores = {(r["participant"], r["position"]): r["score"] for r in records}
        self.assertEqual(
            scores[("NN03", 1)], 0.2
        )  # the chosen scene's, not the top one
        self.assertIsNone(scores[("NN04", 1)])  # no scene answer: no score
        cut = accuracy.coverage(records, (0.5,))["0.50"]
        # Kept: NN04 0 (0.95, wrong) and NN03 0 (0.9, right).
        self.assertEqual((cut["kept"], cut["exact"]["hits"]), (2, 1))

    def test_the_tuning_side_scores_only_its_participants(self):
        side = self.f.cohort_doc["split"]["tuning"]
        scored = [p for p in side if p in INCUMBENT]
        answers = {p: INCUMBENT[p] for p in scored}
        records, _ = self.f.score(self.f.run("inc", answers), side="tuning")
        self.assertEqual({r["participant"] for r in records}, set(scored))

    def test_compare_runs_counts_a_worsened_participant(self):
        challenger = {"NN03": {0: 2, 1: 2, 2: 2, 3: 9}, "NN04": {0: 5, 1: 5}}
        inc, chal = self.f.run("inc", INCUMBENT), self.f.run("chal", challenger)
        output = pathlib.Path(self.tmp.name) / "comparison.json"
        args = [
            "compare-runs",
            "--side",
            "all",
            "--acknowledge-checking",
            "--cohort",
            self.f.cohort,
            "--support",
            self.f.support,
            "--gold",
            self.f.gold,
            "--spans",
            str(self.f.spans),
            "--rule",
            self.f.rule,
            "--output",
            str(output),
            inc,
            chal,
        ]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(compare_sherlock.main(args), 0)
        report = json.loads(output.read_text("utf-8"))
        self.assertEqual(report["participants_worse"], 1)
        self.assertEqual(report["worse_participants"], ["NN03"])
        self.assertEqual(
            report["measures"]["exact"]["by_participant"]["NN04"]["change"], 1.0
        )
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(compare_sherlock.main(args), 2)  # the output exists

    def test_a_cohort_naming_a_reserved_participant_is_refused_by_the_command(self):
        doc = dict(self.f.cohort_doc, participants=["NN03", "NN04", "NN05", "NN12"])
        path = self.f.write("bad-cohort.json", json.dumps(doc))
        args = [
            "score",
            "--cohort",
            path,
            "--support",
            self.f.support,
            "--gold",
            self.f.gold,
            "--spans",
            str(self.f.spans),
            "--rule",
            self.f.rule,
            "--output",
            str(pathlib.Path(self.tmp.name) / "r.json"),
            self.f.run("inc", INCUMBENT),
        ]
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(compare_sherlock.main(args), 2)
        self.assertIn("reserved", err.getvalue())


if __name__ == "__main__":
    unittest.main()
