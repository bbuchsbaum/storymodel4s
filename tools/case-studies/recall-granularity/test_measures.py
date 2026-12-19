"""Known-answer tests for measures.py on a hand-built cell.

Run: bash tools/ci/python-tool-tests.sh tools/case-studies/recall-granularity

The cell: one film of 10 rows, scenes 0-4 and 5-9, so one scene boundary after row 4.
Participant a: rows (0,1), (2), (5,6,7), and one unit with no story reference.
Participant b: rows (0,1,2,3), (4,5), and (6,9), the last with a gap inside its hull.
"""

import unittest

import granularity as g
import measures as m

FILM = m.Film("f", 10, (0, 0, 0, 0, 0, 1, 1, 1, 1, 1), 100.0)
UNITS = [
    m.Unit("a", "s1", 0, "f", (0, 1)),
    m.Unit("a", "s1", 1, "f", (2,)),
    m.Unit("a", "s1", 2, "f", (5, 6, 7)),
    m.Unit("a", "s1", 3, None, ()),
    m.Unit("b", "s1", 0, "f", (0, 1, 2, 3)),
    m.Unit("b", "s1", 1, "f", (4, 5)),
    m.Unit("b", "s1", 2, "f", (6, 9)),
]
FILMS = {"f": FILM}


class Shapes(unittest.TestCase):
    def test_unit_properties(self):
        u = m.Unit("b", "s1", 2, "f", (6, 9))
        self.assertEqual((u.span, u.hull, u.support), ((6, 9), 4, 2))
        empty = m.Unit("a", "s1", 3, None, ())
        self.assertEqual((empty.span, empty.hull, empty.support), (None, 0, 0))

    def test_unit_refusals(self):
        with self.assertRaises(ValueError):
            m.Unit("a", "s", 0, None, (1,))
        with self.assertRaises(ValueError):
            m.Unit("a", "s", 0, "f", ())
        with self.assertRaises(ValueError):
            m.Unit("a", "s", 0, "f", (3, 3))
        with self.assertRaises(ValueError):
            m.Unit("a", "s", 0, "f", (4, 2))

    def test_film_refusals_and_boundaries(self):
        self.assertEqual(FILM.scene_boundaries(), frozenset({4}))
        with self.assertRaises(ValueError):
            m.Film("f", 3, (0, 0), None)
        with self.assertRaises(ValueError):
            m.Film("f", 3, None, None).scene_boundaries()

    def test_unknown_film_and_row_outside_film_are_refused(self):
        with self.assertRaises(ValueError):
            m.measure_all(FILMS, [m.Unit("a", "s", 0, "g", (0,))])
        with self.assertRaises(ValueError):
            m.measure_all(FILMS, [m.Unit("a", "s", 0, "f", (9, 10))])


class Length(unittest.TestCase):
    def test_counts(self):
        r = m.measure_length(FILMS, UNITS)
        self.assertEqual(
            r["sessions"]["a/s1"], {"units": 4, "unitsWithStoryReference": 3}
        )
        self.assertEqual(
            r["sessions"]["b/s1"], {"units": 3, "unitsWithStoryReference": 3}
        )
        f = r["films"]["f"]
        # a covers rows {0,1,2,5,6,7} = 6; b covers {0,1,2,3,4,5,6,9} = 8.
        self.assertEqual(f["participants"], 2)
        self.assertEqual(f["meanUnits"], 3)
        self.assertEqual(f["maxUnits"], 3)
        self.assertEqual(f["meanRowsCovered"], 7)
        self.assertAlmostEqual(f["meanShareCovered"], 0.7)
        self.assertEqual(r["participantFilms"], 2)
        self.assertEqual(r["participantFilmsAboveTreeCeiling"], 0)
        self.assertIsNone(r["participantBootstrap"])
        # One film cannot give a slope.
        self.assertIsNone(r["slopeUnitsOnRowsCovered"])

    def test_slope_across_films(self):
        # Three films where one participant emits one unit per covered row: slope 1.
        films = {
            n: m.Film(n, r, None, None) for n, r in (("x", 4), ("y", 8), ("z", 16))
        }
        units = [
            m.Unit("a", "s", i, n, (i,))
            for n, r in (("x", 4), ("y", 8), ("z", 16))
            for i in range(r)
        ]
        self.assertAlmostEqual(
            m.measure_length(films, units)["slopeUnitsOnRowsCovered"], 1.0
        )

    def test_slope_interval_and_ceiling_count(self):
        # Two participants who each emit one unit per row in films of 20, 40 and 80 rows.
        # Units equal rows covered in every film, so the slope is 1 in every resample.
        sizes = (("x", 20), ("y", 40), ("z", 80))
        films = {n: m.Film(n, r, None, None) for n, r in sizes}
        units = [
            m.Unit(p, "s", i, n, (i,)) for p in "ab" for n, r in sizes for i in range(r)
        ]
        r = m.measure_length(films, units, reps=30, seed=3)
        self.assertAlmostEqual(r["participantBootstrap"]["slope"]["lo"], 1.0)
        self.assertAlmostEqual(r["participantBootstrap"]["slope"]["hi"], 1.0)
        # The tree saturates, so its slope is below 1 and the difference is positive.
        self.assertLess(r["treeSlopeUnitsOnRowsCovered"], 1.0)
        self.assertGreater(r["participantBootstrap"]["slopeMinusTree"]["lo"], 0.0)
        # Only the 80-row film has more than 64 units, once for each participant.
        self.assertEqual(
            (r["participantFilms"], r["participantFilmsAboveTreeCeiling"]), (6, 2)
        )


class LengthSlopes(unittest.TestCase):
    # One participant. Films x, y, z have 10, 100 and 1000 rows and last 3, 24 and 192
    # seconds. The participant covers 4, 16 and 64 rows of them in 2, 4 and 8 units.
    SIZES = (("x", 10, 3.0, 2, 2), ("y", 100, 24.0, 4, 4), ("z", 1000, 192.0, 8, 8))

    def cell(self, sizes=None):
        sizes = sizes or self.SIZES
        films = {n: m.Film(n, rows, None, sec) for n, rows, sec, _, _ in sizes}
        units = [
            m.Unit("a", "s", i, n, tuple(range(i * width, (i + 1) * width)))
            for n, _, _, count, width in sizes
            for i in range(count)
        ]
        return films, units

    def test_three_slopes(self):
        r = m.measure_length(*self.cell())
        # Units double while rows covered quadruple: log 2 / log 4.
        self.assertAlmostEqual(r["slopeUnitsOnRowsCovered"], 0.5)
        # Units double while film rows grow tenfold: log 2 / log 10.
        self.assertAlmostEqual(r["slopeUnitsOnFilmRows"], 0.30103, places=5)
        # Units double while seconds grow eightfold: log 2 / log 8.
        self.assertAlmostEqual(r["slopeUnitsOnDuration"], 1 / 3)
        self.assertIsNone(r["slopeReason"])

    def test_tree_units_come_from_rows_covered(self):
        r = m.measure_length(*self.cell())
        # The tree is asked about the rows a participant covered, not the film's rows:
        # 4 covered rows of film x, where the film itself has 10.
        self.assertAlmostEqual(
            r["films"]["x"]["treeMeanUnits"], g.tree_recall_length(4, 4, 4)
        )
        self.assertGreater(
            g.tree_recall_length(4, 4, 10) - g.tree_recall_length(4, 4, 4), 1.0
        )
        self.assertAlmostEqual(
            r["films"]["z"]["treeMeanUnits"], g.tree_recall_length(4, 4, 64)
        )

    def test_tree_slope_and_its_difference(self):
        # Films of 1000, 100 and 64 rows, of which the participant covers 4, 16 and 64.
        sizes = (("x", 1000, None, 2, 2), ("y", 100, None, 4, 4), ("z", 64, None, 8, 8))
        r = m.measure_length(*self.cell(sizes), reps=20, seed=1)
        expected = g.loglog_slope(
            [4, 16, 64], [g.tree_recall_length(4, 4, n) for n in (4, 16, 64)]
        )
        self.assertAlmostEqual(r["treeSlopeUnitsOnRowsCovered"], expected)
        # The tree saturates, so its slope is below 1; it is 0.74 here. Asked about the
        # films' rows instead of the rows covered, it would come out negative.
        self.assertAlmostEqual(expected, 0.7409, places=4)
        wrong = g.loglog_slope(
            [4, 16, 64], [g.tree_recall_length(4, 4, n) for n in (1000, 100, 64)]
        )
        self.assertLess(wrong, 0.0)
        # One participant, so every resample is that participant and the interval is a point:
        # the observed slope of 0.5 minus the tree's.
        gap = r["participantBootstrap"]["slopeMinusTree"]
        self.assertAlmostEqual(gap["lo"], 0.5 - expected)
        self.assertAlmostEqual(gap["hi"], 0.5 - expected)

    def test_the_ceiling_itself_is_not_above_it(self):
        films = {"f": m.Film("f", 100, None, None)}
        units = [m.Unit("a", "s", i, "f", (i,)) for i in range(64)]
        units += [m.Unit("b", "s", i, "f", (i,)) for i in range(65)]
        r = m.measure_length(films, units)
        self.assertEqual(
            (r["participantFilms"], r["participantFilmsAboveTreeCeiling"]), (2, 1)
        )

    def test_units_per_participant_film(self):
        films = {"f": m.Film("f", 10, None, None)}
        units = [
            m.Unit("a", "s", 0, "f", (0,), "precise"),
            m.Unit("a", "s", 1, "f", (1,), "precise"),
            m.Unit("a", "s", 2, "f", (2,), "commentary"),
            m.Unit("b", "s", 0, "f", (0,), "summary"),
            m.Unit("b", "s", 1, None, (), "commentary"),
        ]
        per = m.measure_length(films, units)["unitsPerParticipantFilm"]
        # Largest first, no participant id; the unit without a story reference is not counted.
        self.assertEqual(
            per,
            [
                {"units": 3, "byLabel": {"commentary": 1, "precise": 2}},
                {"units": 1, "byLabel": {"summary": 1}},
            ],
        )
        unlabelled = m.measure_length(FILMS, UNITS)["unitsPerParticipantFilm"]
        self.assertEqual(unlabelled, [{"units": 3, "byLabel": None}] * 2)

    def test_above_ceiling_on_chosen_labels(self):
        per = [
            {"units": 80, "byLabel": {"precise": 60, "summary": 10, "commentary": 10}},
            {"units": 70, "byLabel": {"precise": 40, "summary": 20, "commentary": 10}},
            {"units": 66, "byLabel": {"precise": 65}},
            {"units": 64, "byLabel": {"precise": 64}},
        ]
        r = m.above_ceiling(per, ("precise", "summary"))
        # 70, 60, 65 and 64 units: two are above 64, and 64 itself is not.
        self.assertEqual((r["participantFilms"], r["aboveTreeCeiling"]), (4, 2))
        self.assertEqual((r["fewestUnits"], r["mostUnits"]), (60, 70))
        self.assertEqual(r["labels"], ["precise", "summary"])
        self.assertFalse(
            m.above_ceiling([{"units": 3, "byLabel": None}], ("x",))["measured"]
        )
        self.assertFalse(m.above_ceiling([], ("x",))["measured"])

    def test_no_slope_under_three_films(self):
        films, units = self.cell()
        r = m.measure_length(films, [u for u in units if u.film != "z"])
        self.assertIsNone(r["slopeUnitsOnRowsCovered"])
        self.assertIsNone(r["slopeUnitsOnFilmRows"])
        self.assertIn("fewer than three films", r["slopeReason"])

    def test_no_duration_slope_without_durations(self):
        films, units = self.cell()
        films["y"] = m.Film("y", 100, None, None)
        self.assertIsNone(m.measure_length(films, units)["slopeUnitsOnDuration"])


class Extent(unittest.TestCase):
    def test_distribution_and_gaps(self):
        r = m.measure_extent(FILMS, UNITS)
        self.assertEqual(r["units"], 6)
        # Hulls 2, 1, 3, 4, 2, 4.
        self.assertAlmostEqual(r["hull"]["1"], 1 / 6)
        self.assertAlmostEqual(r["hull"]["2"], 2 / 6)
        self.assertAlmostEqual(r["hull"]["3-5"], 3 / 6)
        self.assertAlmostEqual(r["meanHull"], 16 / 6)
        self.assertEqual(r["maxHull"], 4)
        # Supports 2, 1, 3, 4, 2, 2.
        self.assertAlmostEqual(r["support"]["2"], 3 / 6)
        self.assertAlmostEqual(r["support"]["3-5"], 2 / 6)
        # Five units are two rows or longer; only (6,9) has a gap.
        self.assertEqual(r["unitsTwoRowsOrMore"], 5)
        self.assertEqual(r["withGapsAmongThose"], 1)
        self.assertAlmostEqual(r["shareWithGaps"], 0.2)

    def test_no_labels_gives_no_breakdown(self):
        self.assertIsNone(m.measure_extent(FILMS, UNITS)["byLabel"])

    def test_extent_by_label(self):
        units = [
            m.Unit("a", "s", 0, "f", (0, 1, 2, 3), "summary"),
            m.Unit("a", "s", 1, "f", (4, 5, 6, 7, 8, 9), "summary"),
            m.Unit("a", "s", 2, "f", (2,), "precise"),
            m.Unit("a", "s", 3, "f", (3, 4), "precise"),
            m.Unit("a", "s", 4, "f", (5,), "precise"),
            m.Unit("a", "s", 5, None, (), "commentary"),
        ]
        by = m.measure_extent(FILMS, units)["byLabel"]
        # A label with no story-referring unit does not appear.
        self.assertEqual(sorted(by), ["precise", "summary"])
        self.assertEqual(by["summary"]["units"], 2)
        self.assertEqual(by["summary"]["meanHull"], 5)
        self.assertEqual(by["summary"]["medianHull"], 5)
        self.assertEqual(by["precise"]["units"], 3)
        self.assertAlmostEqual(by["precise"]["meanHull"], 4 / 3)
        self.assertEqual(by["precise"]["medianHull"], 1)
        self.assertAlmostEqual(by["precise"]["shareOneRow"], 2 / 3)

    def test_stop_rule_on_this_cell(self):
        rule = m.stop_rule(UNITS)
        self.assertEqual(rule["unitsWithStoryReference"], 6)
        self.assertEqual(rule["oneRow"], 1)
        self.assertAlmostEqual(rule["shareOneRow"], 1 / 6)
        self.assertFalse(rule["trips"])


class Boundaries(unittest.TestCase):
    def test_counts_against_uniform_placement(self):
        r = m.measure_boundaries(FILMS, UNITS, reps=20, seed=1)
        self.assertTrue(r["measured"])
        self.assertEqual(r["spans"], 5)
        self.assertEqual(r["informative"], 5)
        # Only (4,5) crosses the boundary after row 4.
        self.assertEqual(r["observed"], 1)
        # Null: length 2 -> 1/9 (twice); length 3 -> 2/8; length 4 -> 3/7 (twice).
        self.assertAlmostEqual(r["expected"], 2 / 9 + 2 / 8 + 6 / 7)
        self.assertAlmostEqual(r["observedOverExpected"], 1 / (2 / 9 + 2 / 8 + 6 / 7))
        # Every span here could go either way, so the informative ratio is the same.
        self.assertAlmostEqual(
            r["informativeObservedOverExpected"], 1 / (2 / 9 + 2 / 8 + 6 / 7)
        )

    def test_must_cross_spans_leave_the_informative_ratio(self):
        units = [
            m.Unit("a", "s", 0, "f", (4, 5)),
            m.Unit("a", "s", 1, "f", tuple(range(10))),
            m.Unit("b", "s", 0, "f", (0, 1)),
        ]
        r = m.measure_boundaries(FILMS, units, reps=20, seed=1)
        # Three spans, one of which must cross. All: 2 crossings over 1/9 + 1 + 1/9.
        self.assertAlmostEqual(r["observedOverExpected"], 2 / (2 / 9 + 1))
        # Without it: 1 crossing over 2/9.
        self.assertAlmostEqual(r["informativeObservedOverExpected"], 4.5)

    def test_interval_follows_the_draw(self):
        # Participant a's three spans all cross the boundary; b's three never do. A span of
        # two rows crosses it from 1 of 9 places. A draw of a twice gives 6 / (6 / 9) = 9, of
        # b twice gives 0, and of one each gives 4.5.
        units = [m.Unit("a", "s", i, "f", (4, 5)) for i in range(3)] + [
            m.Unit("b", "s", i, "f", (0, 1)) for i in range(3)
        ]
        r = m.measure_boundaries(FILMS, units, reps=400, seed=1)
        self.assertAlmostEqual(r["observedOverExpected"], 4.5)
        self.assertAlmostEqual(r["participantBootstrap"]["lo"], 0.0)
        self.assertAlmostEqual(r["participantBootstrap"]["hi"], 9.0)

    def test_scene_grain_is_not_measurable(self):
        films = {"f": m.Film("f", 10, None, None)}
        r = m.measure_boundaries(films, UNITS, reps=5, seed=1)
        self.assertFalse(r["measured"])
        self.assertIn("grain is the scene", r["reason"])


class Tree(unittest.TestCase):
    def test_pairs(self):
        r = m.measure_tree(FILMS, UNITS, reps=10, seed=1)
        # (0,1) in (0,3): nested. (5,7) with (4,5): crossing. (5,7) with (6,9): crossing.
        self.assertEqual(
            (r["pairs"], r["nested"], r["crossing"]["measured"]), (3, 1, True)
        )
        self.assertAlmostEqual(r["crossing"]["shareCrossing"], 2 / 3)
        # Null: lengths (2,4) -> 2/5; (3,2) -> 2/4; (3,4) -> 4/6.
        self.assertAlmostEqual(r["expectedCrossing"], 2 / 5 + 2 / 4 + 4 / 6)
        # Leaving out either of two participants leaves no pair.
        self.assertIsNone(r["crossing"]["leaveOneParticipantOut"])

    def test_leave_one_out_with_three_participants(self):
        units = [
            m.Unit("a", "s", 0, "f", (0, 1, 2, 3)),
            m.Unit("b", "s", 0, "f", (2, 3, 4, 5)),
            m.Unit("c", "s", 0, "f", (0, 1, 2, 3, 4, 5)),
        ]
        r = m.measure_tree(FILMS, units, reps=10, seed=1)
        # a and b cross; c holds both. Null: lengths (4,4) -> 6/7; (4,6) -> 6/9, twice.
        self.assertEqual((r["pairs"], r["nested"]), (3, 2))
        self.assertAlmostEqual(
            r["crossing"]["observedOverExpected"], 1 / (6 / 7 + 4 / 3)
        )
        # Without a or without b no pair crosses; without c the one pair left crosses.
        loo = r["crossing"]["leaveOneParticipantOut"]
        self.assertAlmostEqual(loo["min"], 0.0)
        self.assertAlmostEqual(loo["max"], 7 / 6)

    def test_crossing_under_free_placement(self):
        # Two participants with one two-row span each in a film of three rows. Each span has
        # two places. Two of the four joint placements put them on the same rows (nested) and
        # two make them cross, and the null expects 2 / 3 of a crossing for such a pair. So
        # the ratio is 0 or 1.5, each half the time.
        films = {"f": m.Film("f", 3, None, None)}
        units = [m.Unit("a", "s", 0, "f", (0, 1)), m.Unit("b", "s", 0, "f", (1, 2))]
        null = m.measure_tree(films, units, reps=400, seed=1)["crossing"][
            "placementNull"
        ]
        self.assertEqual((null["p025"], null["p975"], null["usable"]), (0.0, 1.5, 400))
        self.assertAlmostEqual(null["mean"], 0.75, delta=0.15)

    def test_one_participant_is_not_measurable(self):
        r = m.measure_tree(
            FILMS, [u for u in UNITS if u.participant == "a"], reps=5, seed=1
        )
        self.assertFalse(r["measured"])


class TreeReference(unittest.TestCase):
    def test_tree_reference_is_boundary_blind_and_unshared(self):
        # Six participants, one 120-row film with a scene boundary every 10 rows. Units drawn
        # from independent random trees cross scene boundaries as often as placement predicts,
        # cross one another as often as placement predicts, and share no boundary profile.
        film = m.Film("f", 120, tuple(r // 10 for r in range(120)), None)
        units = [m.Unit(p, "s", 0, "f", (0,)) for p in "abcdef"]
        ref = m.tree_reference({"f": film}, units, sims=200, seed=7)
        self.assertTrue(ref["measured"])
        self.assertEqual(ref["boundaryObservedOverExpected"]["usable"], 200)
        self.assertAlmostEqual(
            ref["boundaryObservedOverExpected"]["mean"], 1.0, delta=0.05
        )
        self.assertAlmostEqual(ref["crossingOverExpected"]["mean"], 1.0, delta=0.05)
        self.assertAlmostEqual(ref["splitHalfRho"]["mean"], 0.0, delta=0.05)

    def test_tree_reference_without_scenes_or_draws(self):
        film = m.Film("f", 30, None, None)
        units = [m.Unit(p, "s", 0, "f", (0,)) for p in "ab"]
        ref = m.tree_reference({"f": film}, units, sims=20, seed=1)
        self.assertIsNone(ref["boundaryObservedOverExpected"])
        self.assertIsNotNone(ref["crossingOverExpected"])
        self.assertFalse(
            m.tree_reference({"f": film}, units, sims=0, seed=1)["measured"]
        )

    def test_summary(self):
        # 0, 1, ..., 100: mean 50, and the 2.5th and 97.5th percentiles are 2.5 and 97.5.
        s = m._summary([float(v) for v in range(101)], 101)
        self.assertEqual(
            (s["mean"], s["p025"], s["p975"], s["usable"]), (50.0, 2.5, 97.5, 101)
        )
        # Fewer than half of the draws usable: unmeasured. Exactly half: measured.
        self.assertIsNone(m._summary([1.0] * 4, 10))
        self.assertIsNotNone(m._summary([1.0] * 5, 10))
        self.assertIsNone(m._summary([], 0))

    def test_each_participant_gets_a_tree_only_where_they_have_a_unit(self):
        # a is only in film x and b only in film y, so no film holds two participants and
        # nothing can cross.
        films = {"x": m.Film("x", 40, None, None), "y": m.Film("y", 40, None, None)}
        units = [m.Unit("a", "s", 0, "x", (0,)), m.Unit("b", "s", 0, "y", (0,))]
        ref = m.tree_reference(films, units, sims=30, seed=2)
        self.assertIsNone(ref["crossingOverExpected"])
        self.assertIsNone(ref["splitHalfRho"])

    def test_each_tree_is_drawn_over_its_own_film(self):
        # One participant in a film of 60 rows and one in a film of 10. The mean number of
        # emitted units per tree is the mean of the exact values for 60 and for 10 rows.
        films = {"x": m.Film("x", 60, None, None), "y": m.Film("y", 10, None, None)}
        units = [m.Unit("a", "s", 0, "x", (0,)), m.Unit("b", "s", 0, "y", (0,))]
        ref = m.tree_reference(films, units, sims=2000, seed=4)
        exact = (g.tree_recall_length(4, 4, 60) + g.tree_recall_length(4, 4, 10)) / 2
        self.assertAlmostEqual(
            ref["unitsPerParticipantFilm"]["mean"], exact, delta=0.15
        )
        # Drawing both over 60 rows, or both over 10, would be off by several units.
        self.assertGreater(
            g.tree_recall_length(4, 4, 60) - g.tree_recall_length(4, 4, 10), 5.0
        )

    def test_boundary_ratio_pools_every_film(self):
        # Film y has one scene, so no span in it can cross a boundary and it adds nothing to
        # the expected count. The ratio still exists because film x contributes.
        films = {
            "x": m.Film("x", 40, tuple(r // 5 for r in range(40)), None),
            "y": m.Film("y", 40, (0,) * 40, None),
        }
        units = [m.Unit(p, "s", 0, f, (0,)) for p in "ab" for f in "xy"]
        ref = m.tree_reference(films, units, sims=50, seed=3)
        self.assertEqual(ref["boundaryObservedOverExpected"]["usable"], 50)


class All(unittest.TestCase):
    def test_runs_every_measure_when_the_rule_holds(self):
        r = m.measure_all(FILMS, UNITS, reps=10, seed=1)
        self.assertFalse(r["stopRule"]["trips"])
        for key in ("length", "extent", "boundaries", "tree"):
            self.assertTrue(r[key]["measured"], key)

    def test_stop_rule_skips_measures_two_to_four(self):
        units = [m.Unit("a", "s", i, "f", (i,)) for i in range(6)]
        units.append(m.Unit("a", "s", 6, "f", (7, 8)))
        r = m.measure_all(FILMS, units, reps=10, seed=1)
        self.assertTrue(r["stopRule"]["trips"])
        self.assertTrue(r["length"]["measured"])
        for key in ("extent", "boundaries", "tree", "treeReference"):
            self.assertFalse(r[key]["measured"])
            self.assertTrue(r[key]["reason"].startswith("stop rule"))

    def test_no_references_at_all(self):
        r = m.measure_all(FILMS, [m.Unit("a", "s", 0, None, ())], reps=5, seed=1)
        self.assertIsNone(r["stopRule"]["trips"])
        self.assertFalse(r["extent"]["measured"])


if __name__ == "__main__":
    unittest.main()
