"""Tests for loaders.py on hand-built records. No project data is read.

Run: bash tools/ci/python-tool-tests.sh tools/case-studies/recall-granularity

The invented study: one media part "p1" holding a non-target cartoon (collection 9, rows 1-2,
scene 1) and a target film (collection 1, rows 3-8, scenes 2, 2, 3, 3, 3, 4), then part "p2"
holding a second target film (collection 2, rows 9-10, scene 5).
"""

import json
import os
import tempfile
import unittest
from unittest import mock

import loaders
import run
from measures import Unit


def source():
    scene_of = {1: 1, 2: 1, 3: 2, 4: 2, 5: 3, 6: 3, 7: 3, 8: 4, 9: 5, 10: 5}
    part_of = {r: "p1" if r <= 8 else "p2" for r in scene_of}
    collection_of = {1: 9, 2: 1, 3: 1, 4: 1, 5: 2}
    return {
        "collections": [
            {"collection": 9, "isTarget": False},
            {"collection": 1, "isTarget": True},
            {"collection": 2, "isTarget": True},
        ],
        "scenes": [
            {"scene": s, "collection": c, "isTarget": c != 9}
            for s, c in collection_of.items()
        ],
        "rows": [
            {
                "row": r,
                "scene": scene_of[r],
                "part": part_of[r],
                "isTarget": scene_of[r] != 1,
                "startTick": 10 * (r - 1 if r <= 8 else r - 9),
                "endTick": 10 * (r if r <= 8 else r - 8),
                "text": "never read",
            }
            for r in sorted(scene_of)
        ],
    }


def bundle(units):
    return {
        "provenance": {
            "participant": "P1",
            "session": "s1",
            "model": "m",
            "protocol": "x/v1",
        },
        "source": source(),
        "units": [
            {
                "u": i,
                "row": i + 1,
                "extras": {"rows": rows},
                "referent": {"judgement": {"kind": kind}},
            }
            for i, (rows, kind) in enumerate(units, 1)
        ],
    }


class Films(unittest.TestCase):
    def test_composition_from_source(self):
        c = loaders.composition_from_source(source(), ticks_per_second=10)
        self.assertEqual(sorted(c.fine), ["p1/film-01", "p2/film-02"])
        film = c.fine["p1/film-01"]
        # Rows 3-8 are positions 0-5; scenes 2, 2, 3, 3, 3, 4; ticks 20 to 80 at 10 a second.
        self.assertEqual((film.rows, film.scene_of_row), (6, (2, 2, 3, 3, 3, 4)))
        self.assertEqual(film.duration_s, 6.0)
        self.assertEqual(film.scene_boundaries(), frozenset({1, 4}))
        self.assertEqual(c.scene["p1/film-01"].rows, 3)
        self.assertIsNone(c.scene["p1/film-01"].scene_of_row)
        self.assertEqual(c.row_at[3], ("p1/film-01", 0))
        self.assertEqual(c.row_at[8], ("p1/film-01", 5))
        self.assertEqual(c.row_at[9], ("p2/film-02", 0))
        self.assertEqual(c.scene_at[4], ("p1/film-01", 2))
        self.assertEqual(c.dropped_rows, frozenset({1, 2}))
        self.assertEqual(c.dropped_scenes, frozenset({1}))
        self.assertNotIn(1, c.row_at)

    def test_split_scene_is_refused(self):
        s = source()
        s["rows"][3]["scene"] = 4  # row 4 now reads 2, 4, 3, 3, 3, 4 inside the film
        with self.assertRaises(loaders.LoadError):
            loaders.composition_from_source(s, 10)

    def test_gap_in_row_numbers_is_refused(self):
        s = source()
        del s["rows"][4]
        with self.assertRaises(loaders.LoadError):
            loaders.composition_from_source(s, 10)

    def test_signature_ignores_text_and_sees_structure(self):
        a, b = source(), source()
        b["rows"][0]["text"] = "different"
        self.assertEqual(loaders.source_signature(a), loaders.source_signature(b))
        b["rows"][4]["scene"] = 2
        self.assertNotEqual(loaders.source_signature(a), loaders.source_signature(b))

    def test_sherlock_composition(self):
        # Five segments; the start time restarts at the fourth, so parts are 1-3 and 4-5.
        rows = [(1, 1, 0.0), (2, None, 4.0), (3, 2, 9.0), (4, 3, 0.0), (5, None, 6.0)]
        c = loaders.sherlock_composition(rows, [4.0, 9.0, 15.0, 6.0, 11.0])
        self.assertEqual(sorted(c.fine), ["media-part-a", "media-part-b"])
        a, b = c.fine["media-part-a"], c.fine["media-part-b"]
        self.assertEqual((a.rows, a.scene_of_row, a.duration_s), (3, (1, 1, 2), 15.0))
        self.assertEqual((b.rows, b.scene_of_row, b.duration_s), (2, (3, 3), 11.0))
        self.assertEqual(c.row_at[4], ("media-part-b", 0))
        self.assertEqual(c.scene_at[2], ("media-part-a", 1))

    def test_same_films(self):
        c = loaders.composition_from_source(source(), 10)
        d = loaders.composition_from_source(source(), 10)
        self.assertTrue(loaders.same_films(c.fine, d.fine))
        other = source()
        other["rows"][7]["scene"] = 3  # scene 4 disappears from the film
        other["scenes"] = [s for s in other["scenes"] if s["scene"] != 4]
        self.assertFalse(
            loaders.same_films(c.fine, loaders.composition_from_source(other, 10).fine)
        )
        self.assertFalse(
            loaders.same_films(
                c.fine, loaders.composition_from_source(source(), 5).fine
            )
        )


class Units(unittest.TestCase):
    def setUp(self):
        self.c = loaders.composition_from_source(source(), 10)

    def test_mapper_units(self):
        b = bundle(
            [
                ([4, 3], "scene"),  # one film, positions 0-1
                ([], "none"),  # nothing cited
                ([1], "scene"),  # the cartoon
                ([8, 9], "scene"),  # two films
                ([3, 8, 8], "scene"),  # a gap inside the hull, a repeat dropped
            ]
        )
        units, notes = loaders.mapper_units(b, "P1", self.c)
        self.assertEqual(
            units,
            [
                Unit("P1", "s1", 2, "p1/film-01", (0, 1)),
                Unit("P1", "s1", 3, None, ()),
                Unit("P1", "s1", 6, "p1/film-01", (0, 5)),
            ],
        )
        self.assertEqual(notes["units"], 5)
        self.assertEqual(notes["noCitedRows"], 1)
        self.assertEqual(notes["nonTargetFilm"], 1)
        self.assertEqual(notes["acrossFilms"], 1)
        self.assertEqual(notes["mostRowsCitedByOneUnit"], 2)
        self.assertEqual(notes["referent:scene"], 4)
        self.assertEqual(notes["referentNoneWithStoryReference"], 0)

    def test_a_unit_judged_none_that_cites_rows_is_counted(self):
        # The third cites rows of two films and is left out, so it is not counted here.
        b = bundle([([3], "none"), ([], "none"), ([8, 9], "none"), ([4], "scene")])
        units, notes = loaders.mapper_units(b, "P1", self.c)
        self.assertEqual(notes["referent:none"], 3)
        self.assertEqual(notes["acrossFilms"], 1)
        self.assertEqual(notes["referentNoneWithStoryReference"], 1)
        # It still enters as a unit with a story reference, which the count above discloses.
        self.assertEqual(units[0], Unit("P1", "s1", 2, "p1/film-01", (0,)))

    def test_unknown_row_is_refused(self):
        with self.assertRaises(loaders.LoadError):
            loaders.mapper_units(bundle([([99], "scene")]), "P1", self.c)

    def test_musz_units(self):
        c = loaders.sherlock_composition(
            [(1, 1, 0.0), (2, None, 4.0), (3, 2, 9.0), (4, 3, 0.0), (5, None, 6.0)],
            [4.0, 9.0, 15.0, 6.0, 11.0],
        )
        utterances = {
            "S3": [
                {"order": 1, "segments": (1, 3), "type": "summary"},
                {"order": 2, "segments": None, "type": "commentary"},
                {"order": 3, "segments": (5, 4), "type": "precise"},  # reversed
                {
                    "order": 4,
                    "segments": (3, 4),
                    "type": "summary",
                },  # across the two parts
            ]
        }
        units, notes = loaders.musz_units(utterances, {"S3": "NN03"}, c)
        self.assertEqual(
            units,
            [
                Unit("NN03", "recall", 1, "media-part-a", (0, 1, 2), "summary"),
                Unit("NN03", "recall", 2, None, (), "commentary"),
                Unit("NN03", "recall", 3, "media-part-b", (0, 1), "precise"),
            ],
        )
        self.assertEqual(notes["utterances"], 4)
        self.assertEqual(notes["uncoded"], 1)
        self.assertEqual(notes["reversedRanges"], 1)
        self.assertEqual(notes["acrossFilms"], 1)
        self.assertEqual(notes["types"], {"summary": 2, "commentary": 1, "precise": 1})
        # The summary that runs across both parts is not placed.
        self.assertEqual(notes["typesWithStoryReference"], {"summary": 1, "precise": 1})

    def test_an_unknown_recall_type_is_not_passed_on(self):
        c = loaders.sherlock_composition(
            [(1, 1, 0.0), (2, None, 4.0), (3, 2, 9.0), (4, 3, 0.0), (5, None, 6.0)],
            [4.0, 9.0, 15.0, 6.0, 11.0],
        )
        utterances = {
            "S3": [
                {"order": 1, "segments": (1, 2), "type": "words typed into the cell"},
                {"order": 2, "segments": None, "type": "missing"},
                {"order": 3, "segments": None, "type": "more words"},
            ]
        }
        units, notes = loaders.musz_units(utterances, {"S3": "NN03"}, c)
        self.assertEqual([u.label for u in units], ["other", "missing", "other"])
        self.assertEqual(notes["types"], {"other": 2, "missing": 1})
        self.assertEqual(notes["typesWithStoryReference"], {"other": 1})

    def test_gold_scene_units_reads_only_named_participants(self):
        lines = [
            "participant\trun\tgold_row\tmovie\tscenes\ttext\n",
            "P1\tr1\t2\t1\t2 3\twords\n",
            "P1\tr1\t3\t1\t\twords\n",
            "P1\tr1\t4\t9\t1\twords\n",
            "P1\tr1\t5\t1\t4 5\twords\n",
            "P1\tr1\t6\t1\t2 4\twords\n",
            # A line of another participant that would raise if its fields were parsed.
            "P2\tr1\tnot-a-number\t1\tnot numbers\twords\n",
        ]
        units, notes = loaders.gold_scene_units(lines, ["P1"], self.c)
        self.assertEqual(
            units,
            [
                Unit("P1", "r1", 2, "p1/film-01", (0, 1)),
                Unit("P1", "r1", 3, None, ()),
                Unit("P1", "r1", 6, "p1/film-01", (0, 2)),
            ],
        )
        self.assertEqual(
            notes, {"rows": 5, "noScene": 1, "nonTargetFilm": 1, "acrossFilms": 1}
        )

    def test_gold_table_without_a_needed_column_is_refused(self):
        with self.assertRaises(loaders.LoadError):
            loaders.gold_scene_units(["participant\trun\tgold_row\n"], ["P1"], self.c)


class Files(unittest.TestCase):
    def test_bundles_are_chosen_by_name_and_others_never_opened(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "P1_s1.bundle.json"), "w") as handle:
                json.dump(bundle([([3], "scene")]), handle)
            # Not valid JSON: opening it would raise.
            with open(os.path.join(d, "P2_s1.bundle.json"), "w") as handle:
                handle.write("{")
            with open(os.path.join(d, "P1_notes.txt"), "w") as handle:
                handle.write("{")
            self.assertEqual(
                loaders.bundle_paths(d, ["P1"]),
                {"P1": [os.path.join(d, "P1_s1.bundle.json")]},
            )
            inputs = {}
            read = loaders.read_bundles(d, ["P1"], inputs)
            self.assertEqual([p for p, _ in read], ["P1"])
            self.assertEqual(list(inputs), [os.path.join(d, "P1_s1.bundle.json")])

    def test_bundle_of_another_participant_under_a_kept_name_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            other = bundle([([3], "scene")])
            other["provenance"]["participant"] = "P7"
            with open(os.path.join(d, "P1_s1.bundle.json"), "w") as handle:
                json.dump(other, handle)
            with self.assertRaises(loaders.LoadError):
                loaders.read_bundles(d, ["P1"], {})

    def test_tuning_side_refuses_a_checking_participant(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "cohort.json")
            real = os.path.join(
                os.path.dirname(os.path.abspath(loaders.__file__)),
                "..",
                "..",
                "agentmapping",
                "cohorts",
                "sherlock-development.json",
            )
            with open(real, encoding="utf-8") as handle:
                cohort = json.load(handle)
            self.assertEqual(
                loaders.tuning_side(real),
                ["NN03", "NN05", "NN06", "NN07", "NN13", "NN16"],
            )
            cohort["split"]["tuning"] = cohort["split"]["tuning"] + ["NN04"]
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(cohort, handle)
            # The cohort check refuses first: the split no longer matches its rule.
            with self.assertRaises(loaders.accuracy.AccuracyError):
                loaders.tuning_side(path)

    def test_tuning_side_has_its_own_guard(self):
        # A cohort that got past the cohort check with a checking or a reserved id on its
        # tuning side is still refused here.
        for tuning, checking in (
            (["NN03", "NN04"], ["NN04"]),
            (["NN03", "NN01"], []),
        ):
            cohort = {"split": {"tuning": tuning, "checking": checking}}
            with mock.patch.object(
                loaders.accuracy, "load_cohort", return_value=cohort
            ):
                with self.assertRaises(loaders.LoadError):
                    loaders.tuning_side("unused")
        good = {"split": {"tuning": ["NN05", "NN03"], "checking": ["NN04"]}}
        with mock.patch.object(loaders.accuracy, "load_cohort", return_value=good):
            self.assertEqual(loaders.tuning_side("unused"), ["NN03", "NN05"])


class StopRuleReadings(unittest.TestCase):
    def test_groupings(self):
        def cell(study, source, grain, one, units):
            rule = {"oneRow": one, "unitsWithStoryReference": units}
            return {
                "study": study,
                "source": source,
                "grain": grain,
                "results": {"stopRule": rule},
            }

        readings = run.stop_rule_readings(
            [
                cell("s", "human-fine", "annotation segment", 6, 10),
                cell("s", "mapper-fine", "annotation row", 1, 10),
                cell("f", "human-scene", "scene", 9, 10),
                cell("f", "mapper-fine", "annotation row", 4, 10),
            ]
        )
        # The three cells finer than the scene: 11 of 30.
        fine = readings["cells finer than the scene"]
        self.assertEqual((fine["oneRow"], fine["unitsWithStoryReference"]), (11, 30))
        self.assertFalse(fine["trips"])
        # 20 of 40 is not more than half; the human sources are 15 of 20.
        self.assertEqual(readings["all records"]["oneRow"], 20)
        self.assertFalse(readings["all records"]["trips"])
        self.assertEqual(readings["source human"]["shareOneRow"], 0.75)
        self.assertTrue(readings["source human"]["trips"])
        self.assertFalse(readings["source mapper"]["trips"])
        self.assertFalse(readings["study s"]["trips"])
        self.assertTrue(readings["study f"]["trips"])
        self.assertEqual(readings["study f"]["unitsWithStoryReference"], 20)

    def test_no_units_is_unmeasured(self):
        rule = {"oneRow": 0, "unitsWithStoryReference": 0}
        cells = [
            {
                "study": "s",
                "source": "human-fine",
                "grain": "scene",
                "results": {"stopRule": rule},
            }
        ]
        reading = run.stop_rule_readings(cells)["all records"]
        self.assertIsNone(reading["trips"])
        self.assertIsNone(reading["shareOneRow"])
        self.assertNotIn("cells finer than the scene", run.stop_rule_readings(cells))


class Agreement(unittest.TestCase):
    def test_multi_scene_agreement(self):
        c = loaders.composition_from_source(source(), 10)
        film = "p1/film-01"
        human = loaders.Cell(
            "filmfestival",
            "human-scene",
            "scene",
            c.scene,
            [
                Unit("P1", "s1", 1, film, (0, 1)),  # two scenes
                Unit("P1", "s1", 2, film, (0,)),  # one scene
                Unit("P1", "s1", 3, film, (1, 2)),  # two scenes
                Unit("P1", "s1", 4, film, (2,)),  # one scene
                Unit("P1", "s1", 5, None, ()),
                Unit("P1", "s1", 6, film, (0,)),
                Unit("P1", "s1", 7, film, (0,)),
            ],
        )
        mapper = loaders.Cell(
            "filmfestival",
            "mapper-fine",
            "annotation row",
            c.fine,
            [
                Unit("P1", "s1", 1, film, (1, 2)),  # rows in scenes 2 and 3: two scenes
                Unit("P1", "s1", 2, film, (0, 1)),  # both rows in scene 2: one scene
                Unit("P1", "s1", 3, film, (2, 3)),  # both rows in scene 3: one scene
                Unit("P1", "s1", 4, film, (4, 5)),  # scenes 3 and 4: two scenes
                Unit("P1", "s1", 5, film, (0,)),
                Unit("P1", "s1", 6, "p2/film-02", (0,)),
            ],
        )
        a = run.multi_scene_agreement(human, mapper)
        self.assertEqual(
            (a["both"], a["neither"], a["humanOnly"], a["mapperOnly"]), (1, 1, 1, 1)
        )
        self.assertEqual(a["joined"], 4)
        self.assertEqual(a["oneHasNoReference"], 1)
        self.assertEqual(a["differentFilm"], 1)
        self.assertEqual(a["notInMapper"], 1)
        # Agreement 0.5 with both coders at 0.5 yes: chance 0.5, kappa 0.
        self.assertAlmostEqual(a["kappa"], 0.0)


if __name__ == "__main__":
    unittest.main()
