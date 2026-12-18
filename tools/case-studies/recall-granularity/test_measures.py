"""Known-answer tests for measures.py on a hand-built cell.

Run: bash tools/ci/python-tool-tests.sh tools/case-studies/recall-granularity

The cell: one film of 10 rows, scenes 0-4 and 5-9, so one scene boundary after row 4.
Participant a: rows (0,1), (2), (5,6,7), and one unit with no story reference.
Participant b: rows (0,1,2,3), (4,5), and (6,9), the last with a gap inside its hull.
"""

import unittest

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

    def test_one_participant_is_not_measurable(self):
        r = m.measure_tree(
            FILMS, [u for u in UNITS if u.participant == "a"], reps=5, seed=1
        )
        self.assertFalse(r["measured"])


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
        for key in ("extent", "boundaries", "tree"):
            self.assertFalse(r[key]["measured"])
            self.assertTrue(r[key]["reason"].startswith("stop rule"))

    def test_no_references_at_all(self):
        r = m.measure_all(FILMS, [m.Unit("a", "s", 0, None, ())], reps=5, seed=1)
        self.assertIsNone(r["stopRule"]["trips"])
        self.assertFalse(r["extent"]["measured"])


if __name__ == "__main__":
    unittest.main()
