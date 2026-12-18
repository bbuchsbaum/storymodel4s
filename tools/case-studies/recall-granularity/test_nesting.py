"""Tests of nesting.py and of the pure parts of run_nesting.py, on invented spans only.

Every expected value is worked out in the test or its comment from the definitions in
nesting.py, never read back from the code under test.
"""

from __future__ import annotations

import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import granularity as g  # noqa: E402
import nesting as n  # noqa: E402
import run_nesting  # noqa: E402
from measures import Film, Unit  # noqa: E402


def invented(rng, per=22, people=6, sizes=(120, 140), centres=6):
    """Invented spans that crowd a few stretches of each part, as recall crowds a film."""
    parts = {}
    for index, rows in enumerate(sizes):
        middles = [rng.randrange(10, rows - 10) for _ in range(centres)]
        by = {}
        for person in range(people):
            spans = []
            for _ in range(per):
                length = 2
                while rng.random() < 0.7 and length < 30:
                    length += 1
                lo = middles[rng.randrange(centres)] + rng.randrange(-8, 9)
                lo = min(max(lo, 0), rows - length)
                spans.append((lo, lo + length - 1))
            by[f"P{person}"] = spans
        parts[f"part-{index}"] = (rows, by)
    return parts


class Entering(unittest.TestCase):
    def test_one_row_spans_and_repeats_are_left_out(self):
        self.assertEqual(
            n.entering([(4, 6), (2, 2), (0, 1), (4, 6), (9, 9)]), [(0, 1), (4, 6)]
        )

    def test_a_span_outside_its_part_is_refused(self):
        with self.assertRaises(ValueError):
            n.prepared({"a": (5, {"A": [(3, 5)]})})

    def test_prepared_keeps_every_participant(self):
        self.assertEqual(
            n.prepared({"a": (5, {"A": [(3, 4), (3, 4)], "B": [(1, 1)]})}),
            {"a": (5, {"A": [(3, 4)], "B": []})},
        )


class Against(unittest.TestCase):
    def test_by_hand(self):
        # Against (2, 5), four rows long:
        #   (0, 1) and (6, 7) do not overlap it;
        #   (3, 4) lies inside it, (0, 9) holds it, (2, 5) equals it: nested, 3;
        #   (4, 8) and (5, 6) overlap it and neither holds the other: crossing, 2.
        # Expected crossing for lengths a <= b is (2a - 2) / (a + b - 1):
        #   (3, 4): 2/5, (0, 9): 6/13, (2, 5): 6/7, (4, 8): 6/8, (5, 6): 2/5.
        others = n.Others([(0, 1), (3, 4), (0, 9), (4, 8), (5, 6), (2, 5), (6, 7)])
        nested, crossing, expected = others.against((2, 5))
        self.assertEqual((nested, crossing), (3, 2))
        self.assertAlmostEqual(expected, 2 / 5 + 6 / 13 + 6 / 7 + 6 / 8 + 2 / 5)

    def test_a_long_span_that_starts_far_back_is_found(self):
        # (0, 50) starts 40 rows before (40, 45) and holds it.
        self.assertEqual(n.Others([(0, 50), (60, 61)]).against((40, 45))[:2], (1, 0))

    def test_a_span_that_starts_on_the_last_row_is_found(self):
        # (5, 9) starts on the last row of (2, 5): they share row 5 and cross.
        self.assertEqual(n.Others([(5, 9)]).against((2, 5))[:2], (0, 1))

    def test_it_is_granularity_pair_counts_met_from_both_sides(self):
        rng = random.Random(3)
        groups = {}
        for person in "ABC":
            spans = []
            for _ in range(30):
                lo = rng.randrange(0, 50)
                spans.append((lo, lo + rng.randrange(1, 9)))
            groups[person] = n.entering(spans)
        reference = g.pair_counts(groups)
        total = [0, 0, 0.0]
        for person, spans in groups.items():
            others = n.Others(
                [s for p, ss in groups.items() if p != person for s in ss]
            )
            for span in spans:
                for i, value in enumerate(others.against(span)):
                    total[i] += value
        self.assertGreater(reference["crossing"], 0)
        self.assertEqual(total[0], 2 * reference["nested"])
        self.assertEqual(total[1], 2 * reference["crossing"])
        self.assertAlmostEqual(total[2], 2 * reference["expectedCrossing"])
        self.assertEqual(n.ratio(total)["pairs"], reference["pairs"])
        self.assertAlmostEqual(
            n.ratio(total)["ratio"],
            reference["crossing"] / reference["expectedCrossing"],
        )

    def test_identical(self):
        others = n.Others([(0, 1), (2, 5), (2, 5), (2, 6), (1, 5)])
        self.assertEqual(others.identical((2, 5)), 2)
        self.assertEqual(others.identical((2, 4)), 0)
        self.assertEqual(others.identical((0, 1)), 1)

    def test_pair_kinds(self):
        # Met from both sides: 4 nested of which 2 identical, 6 crossing. Halved: 1 identical,
        # 1 properly nested, 3 crossing. Of the 8 non-identical meetings 6 cross.
        self.assertEqual(
            n.pair_kinds([4, 6, 0.0], 2, halve=True),
            {
                "identical": 1,
                "properlyNested": 1,
                "crossing": 3,
                "crossingShareOfDifferent": 0.75,
            },
        )
        self.assertEqual(
            n.pair_kinds([4, 6, 0.0], 2, halve=False),
            {
                "identical": 2,
                "properlyNested": 2,
                "crossing": 6,
                "crossingShareOfDifferent": 0.75,
            },
        )
        self.assertIsNone(
            n.pair_kinds([2, 0, 0.0], 2, halve=False)["crossingShareOfDifferent"]
        )

    def test_pair_kinds_halves_an_odd_count_exactly(self):
        # A draw moves one participant at a time, so its counts need not be even: 3 nested of
        # which 1 identical, and 2 crossing, are half a pair, one pair and one pair.
        self.assertEqual(
            n.pair_kinds([3, 2, 0.0], 1, halve=True),
            {
                "identical": 0.5,
                "properlyNested": 1,
                "crossing": 1,
                "crossingShareOfDifferent": 0.5,
            },
        )

    def test_ratio_halves_and_one_sided_does_not(self):
        self.assertEqual(
            n.ratio([4, 6, 5.0]),
            {
                "pairs": 5,
                "nested": 2,
                "crossing": 3,
                "expectedCrossing": 2.5,
                "ratio": 1.2,
            },
        )
        self.assertEqual(
            n.one_sided([4, 6, 5.0]),
            {
                "pairs": 10,
                "nested": 4,
                "crossing": 6,
                "expectedCrossing": 5.0,
                "ratio": 1.2,
            },
        )

    def test_no_expected_crossing_is_unmeasured(self):
        self.assertIsNone(n.ratio([0, 0, 0.0])["ratio"])
        self.assertIsNone(n.one_sided([0, 0, 0.0])["ratio"])


VALUES = [0.5, 0.6, 0.25, 0.75, None]
"""Strengths of the five boundaries of a six-row part, worked out in Strength.test_by_hand."""


class Strength(unittest.TestCase):
    def test_by_hand(self):
        # Six rows, boundaries 0..4. A span ends at the boundary before its first row and at
        # the one after its last row, and bridges those in between.
        #   (1, 3): ends at 0 and 3, bridges 1 and 2.
        #   (2, 3): ends at 1 and 3, bridges 2.
        #   (0, 1): starts the part, ends at 1, bridges 0.
        # Boundary 0: one end of two touching, (1+1)/(2+2). Boundary 1: two ends of three,
        # 3/5. Boundary 2: no end of two, 1/4. Boundary 3: two ends of two, 3/4. Boundary 4 is
        # touched by nothing.
        self.assertEqual(n.strength([(1, 3), (2, 3), (0, 1)], 6), VALUES)

    def test_a_span_outside_the_part_is_refused(self):
        with self.assertRaises(ValueError):
            n.strength([(4, 6)], 6)

    def test_a_span_counted_twice_counts_twice(self):
        # Two participants with the same span: boundary 0 has two ends of two, 3/4.
        self.assertEqual(n.strength([(1, 2), (1, 2)], 3), [3 / 4, 1 / 4])

    def test_a_span_can_end_at_the_last_boundary(self):
        # Three rows, boundaries 0 and 1. (0, 1) bridges boundary 0 and ends at boundary 1.
        self.assertEqual(n.strength([(0, 1)], 3), [1 / 3, 2 / 3])


class EdgeOverInterior(unittest.TestCase):
    def test_by_hand(self):
        # (1, 3): edges at boundary 0 (0.5) and 3 (0.75), interior 1 (0.6) and 2 (0.25).
        # 0.5 beats 0.25 only; 0.75 beats both: 3 of 4.
        self.assertEqual(n.edge_over_interior((1, 3), VALUES, 6), 0.75)

    def test_a_tie_counts_one_half(self):
        # (1, 2) in four rows: edges 0.4 and 0.9, interior 0.4: a tie and a win.
        self.assertEqual(n.edge_over_interior((1, 2), [0.4, 0.4, 0.9], 4), 0.75)

    def test_the_ends_of_the_part_are_strongest(self):
        # (0, 1): left edge is the part's start, right edge 0.6, interior 0.9.
        self.assertEqual(n.edge_over_interior((0, 1), [0.9, 0.6, 0.1], 4), 0.5)
        # (2, 3): left edge 0.6, right edge is the part's end, interior 0.1.
        self.assertEqual(n.edge_over_interior((2, 3), [0.9, 0.6, 0.1], 4), 1.0)

    def test_unmeasured_boundaries_are_left_out(self):
        # (3, 5): left edge 0.25, right edge the part's end, interior 0.75 and unmeasured.
        self.assertEqual(n.edge_over_interior((3, 5), VALUES, 6), 0.5)

    def test_nothing_measured_inside_is_unmeasured(self):
        self.assertIsNone(n.edge_over_interior((4, 5), VALUES, 6))

    def test_no_measured_edge_is_unmeasured(self):
        # (1, 2) in four rows with both edges unmeasured.
        self.assertIsNone(n.edge_over_interior((1, 2), [None, 0.3, None], 4))


class IsNode(unittest.TestCase):
    def test_an_edge_weaker_than_the_interior_is_not_a_node(self):
        self.assertIs(n.is_node((1, 3), VALUES, 6), False)

    def test_both_edges_stronger_is_a_node(self):
        self.assertIs(n.is_node((2, 3), VALUES, 6), True)

    def test_a_tie_is_not_a_node(self):
        self.assertIs(n.is_node((1, 2), [0.4, 0.4, 0.9], 4), False)

    def test_an_unmeasured_boundary_leaves_it_undecided(self):
        self.assertIsNone(n.is_node((3, 5), VALUES, 6))
        self.assertIsNone(n.is_node((1, 2), [None, 0.3, 0.9], 4))

    def test_the_whole_part_is_a_node(self):
        self.assertIs(n.is_node((0, 3), [0.9, 0.6, 0.1], 4), True)


OWNED = {"A": [(0, 2)], "B": [(0, 1), (3, 4)], "C": [(2, 4)]}
"""Five rows. Edges: A at 0 and 3; B at 0, 2, 3 and 5; C at 2 and 5."""


class Edges(unittest.TestCase):
    def test_owners(self):
        self.assertEqual(
            n.edge_owners(OWNED, 5),
            [{"A", "B"}, set(), {"B", "C"}, {"A", "B"}, set(), {"B", "C"}],
        )

    def test_shared_with_leaves_the_participant_out(self):
        owners = n.edge_owners(OWNED, 5)
        self.assertEqual(n.shared_with(owners, "A"), [1, 0, 2, 1, 0, 2])
        self.assertEqual(n.shared_with(owners, "B"), [1, 0, 1, 1, 0, 1])
        self.assertEqual(n.shared_with(owners, "C"), [2, 0, 1, 2, 0, 1])

    def test_scenes_before(self):
        # Scene boundaries after rows 1 and 3 sit at edge positions 2 and 4.
        self.assertEqual(n.scenes_before(frozenset({1, 3}), 6), [0, 0, 1, 1, 2, 2, 2])

    def test_a_scene_boundary_outside_the_part_is_refused(self):
        with self.assertRaises(ValueError):
            n.scenes_before(frozenset({5}), 6)


class EligibleStarts(unittest.TestCase):
    def test_free(self):
        self.assertEqual(n.eligible_starts((1, 2), 5), [0, 1, 2, 3])

    def test_flat_needs_both_edges_to_match(self):
        # (0, 1) has edges at 0 and 2, each shared with one other. Start 2 matches at both
        # edges. Start 3 matches on the right only, start 4 on the left only, start 1 neither.
        shared = [1, 0, 1, 0, 1, 1, 0]
        self.assertEqual(n.eligible_starts((0, 1), 6, shared), [0, 2])

    def test_flat_keeps_the_number_not_just_whether(self):
        # A's span (0, 2) has both edges shared with one other. Start 2 has both edges shared
        # with two others, which is not the same.
        self.assertEqual(n.eligible_starts((0, 2), 5, [1, 0, 2, 1, 0, 2]), [0])

    def test_flat_scene_keeps_the_scene_boundaries_inside(self):
        before = n.scenes_before(frozenset({3}), 8)
        # (2, 4) holds the boundary after row 3; so do the three-row spans starting at 2 or 3.
        self.assertEqual(n.eligible_starts((2, 4), 8, None, before), [2, 3])
        # (0, 2) holds none; neither do the spans starting at 0, 1, 4 or 5.
        self.assertEqual(n.eligible_starts((0, 2), 8, None, before), [0, 1, 4, 5])

    def test_flat_scene_needs_both(self):
        before = n.scenes_before(frozenset({3}), 8)
        shared = [0, 0, 0, 0, 0, 0, 0, 0, 0]
        shared[1] = shared[4] = 1
        # Without the edge rule (0, 2) may start at 0, 1, 4 or 5; only start 1 has a shared
        # left edge and a shared right edge, which is what (1, 3) has.
        self.assertEqual(n.eligible_starts((1, 3), 8, shared, before), [1])

    def test_the_own_start_always_qualifies(self):
        rng = random.Random(5)
        for _ in range(50):
            rows = 30
            shared = [rng.randrange(3) for _ in range(rows + 1)]
            before = n.scenes_before(frozenset(rng.sample(range(rows - 1), 5)), rows)
            lo = rng.randrange(rows - 6)
            span = (lo, lo + rng.randrange(1, 6))
            self.assertIn(lo, n.eligible_starts(span, rows, shared, before))

    def test_a_span_longer_than_the_part_is_refused(self):
        with self.assertRaises(ValueError):
            n.eligible_starts((0, 5), 5)


PAIR = {"a": (10, {"A": [(0, 3), (4, 7)], "B": [(2, 5), (4, 7), (8, 9)]})}
"""Worked through in ViewStatistics.test_by_hand."""


class ViewStatistics(unittest.TestCase):
    def test_by_hand(self):
        stats = n.View(PAIR).statistics()
        # A's (0, 3) crosses B's (2, 5). A's (4, 7) crosses (2, 5) and equals (4, 7). Every
        # overlapping pair has lengths 4 and 4, expected crossing 6/7 each.
        self.assertEqual(stats["n1ByParticipant"]["A"]["nested"], 1)
        self.assertEqual(stats["n1ByParticipant"]["A"]["crossing"], 2)
        self.assertAlmostEqual(
            stats["n1ByParticipant"]["A"]["expectedCrossing"], 18 / 7
        )
        self.assertAlmostEqual(stats["n1ByParticipant"]["A"]["ratio"], 7 / 9)
        # B's (8, 9) overlaps nothing; B meets the same three pairs from the other side.
        self.assertEqual(stats["n1ByParticipant"]["B"]["pairs"], 3)
        self.assertEqual(stats["n1"]["pairs"], 3)
        self.assertEqual(stats["n1"]["nested"], 1)
        self.assertEqual(stats["n1"]["crossing"], 2)
        self.assertAlmostEqual(stats["n1"]["ratio"], 7 / 9)
        self.assertEqual(stats["spans"], 5)

    def test_held_out_scores_by_hand(self):
        stats = n.View(PAIR).statistics()
        # Strength from B's spans, boundaries 0..8:
        #   None, 2/3, 1/3, 2/4, 1/4, 2/4, 1/3, 3/4, 1/3.
        # A's (0, 3): edges the part's start and 0.5; interior 2/3 and 1/3 (boundary 0 is
        # unmeasured). The start beats both, 0.5 beats 1/3 only: 3/4.
        # A's (4, 7): edges 0.5 and 0.75; interior 1/4, 0.5, 1/3. 0.5 wins, ties, wins;
        # 0.75 wins three times: 5.5/6.
        self.assertAlmostEqual(stats["n2"]["byParticipant"]["A"], (3 / 4 + 5.5 / 6) / 2)
        # Strength from A's spans: 1/3, 1/3, 1/3, 3/4, 1/3, 1/3, 1/3, 2/3, None.
        # B's (2, 5): edges 1/3 and 1/3; interior 1/3, 3/4, 1/3: two ties and a loss each, 1/3.
        # B's (4, 7): edges 3/4 and 2/3; interior all 1/3: 1.
        # B's (8, 9): its only interior boundary is unmeasured: not scored.
        self.assertAlmostEqual(stats["n2"]["byParticipant"]["B"], (1 / 3 + 1) / 2)
        self.assertEqual(stats["n2"]["spansScored"], {"A": 2, "B": 2})
        self.assertAlmostEqual(
            stats["n2"]["mean"], ((3 / 4 + 5.5 / 6) / 2 + (1 / 3 + 1) / 2) / 2
        )
        # Fully measured: A's (4, 7), not a node (0.5 ties 0.5); B's (2, 5), not a node;
        # B's (4, 7), a node.
        self.assertEqual(
            stats["nodeShare"], {"fullyMeasured": 3, "nodes": 1, "share": 1 / 3}
        )

    def test_pair_kinds_by_hand(self):
        # PAIR: A's (4, 7) and B's (4, 7) are one span twice; the other two pairs cross.
        stats = n.View(PAIR).statistics()
        self.assertEqual(
            stats["pairKinds"],
            {
                "identical": 1,
                "properlyNested": 0,
                "crossing": 2,
                "crossingShareOfDifferent": 1.0,
            },
        )
        self.assertEqual(stats["pairKindsByParticipant"]["A"]["identical"], 1)
        self.assertEqual(stats["pairKindsByParticipant"]["B"]["crossing"], 2)
        # A's (0, 5) against B's (1, 3), (0, 5) and (4, 8): inside, identical, crossing.
        three = {"a": (10, {"A": [(0, 5)], "B": [(1, 3), (0, 5), (4, 8)]})}
        self.assertEqual(
            n.View(three).statistics()["pairKinds"],
            {
                "identical": 1,
                "properlyNested": 1,
                "crossing": 1,
                "crossingShareOfDifferent": 0.5,
            },
        )

    def test_n2_by_part_by_hand(self):
        # Part a, four rows: both hold the whole part, so each scores 1.
        # Part b, six rows. B's (0, 1) and (2, 5) both end at boundary 1 and bridge 0 and 2:
        # strengths 1/3, 3/4, 1/3. A's (1, 2) has edges 0 and 2 and boundary 1 inside: both
        # edges are weaker, score 0. A's (1, 2) gives strengths 2/3, 1/3, 2/3 and nothing
        # beyond. B's (0, 1): the part's start beats boundary 0, boundary 1 does not: 1/2.
        # B's (2, 5): boundary 1 loses to boundary 2, the part's end beats it: 1/2.
        two = {
            "a": (4, {"A": [(0, 3)], "B": [(0, 3)]}),
            "b": (6, {"A": [(1, 2)], "B": [(0, 1), (2, 5)]}),
        }
        stats = n.View(two).statistics()
        self.assertEqual(stats["n2ByPart"]["a"]["mean"], 1.0)
        self.assertEqual(stats["n2ByPart"]["b"]["byParticipant"], {"A": 0.0, "B": 0.5})
        self.assertEqual(stats["n2ByPart"]["b"]["mean"], 0.25)
        # Over both parts A has 1 and 0, B has 1, 1/2 and 1/2.
        self.assertEqual(stats["n2"]["byParticipant"], {"A": 0.5, "B": 2 / 3})

    def test_participants_weigh_equally_whatever_their_span_counts(self):
        # C has one span scored 1; D has three scored 0. The mean of means is 0.5, the mean
        # over spans would be 0.25.
        mean = n._participant_mean({"C": [1.0, 1], "D": [0.0, 3]})
        self.assertEqual(mean["mean"], 0.5)
        self.assertEqual(mean["participantsScored"], 2)

    def test_a_participant_with_nothing_scored_is_left_out_of_the_mean(self):
        mean = n._participant_mean({"C": [0.8, 1], "D": [0.0, 0]})
        self.assertEqual(mean["byParticipant"], {"C": 0.8, "D": None})
        self.assertEqual(mean["mean"], 0.8)
        self.assertIsNone(n._participant_mean({"D": [0.0, 0]})["mean"])

    def test_moved_spans_are_judged_against_the_others_as_recorded(self):
        view = n.View(PAIR)
        stats = view.statistics({("A", "a"): [(4, 7)], ("B", "a"): [(0, 1)]})
        # A's (4, 7) against B as recorded: crosses (2, 5), equals (4, 7).
        self.assertEqual(stats["n1ByParticipant"]["A"]["nested"], 1)
        self.assertEqual(stats["n1ByParticipant"]["A"]["crossing"], 1)
        # B's (0, 1) against A as recorded lies inside (0, 3). Against the moved A it would
        # overlap nothing.
        self.assertEqual(stats["n1ByParticipant"]["B"]["nested"], 1)
        self.assertAlmostEqual(stats["n1ByParticipant"]["B"]["expectedCrossing"], 2 / 5)

    def test_by_part(self):
        two = {"a": PAIR["a"], "b": (6, {"A": [(0, 3)], "B": [(2, 5)]})}
        stats = n.View(two).statistics()
        self.assertEqual(stats["n1ByPart"]["a"]["crossing"], 2)
        self.assertEqual(stats["n1ByPart"]["b"]["crossing"], 1)
        self.assertEqual(stats["n1ByPart"]["b"]["nested"], 0)
        self.assertEqual(stats["n1"]["crossing"], 3)


class Moving(unittest.TestCase):
    def test_spans_go_only_where_the_reference_allows(self):
        # Under the flat reference A's and C's spans have one eligible start each. Each of
        # B's two-row spans, (0, 1) and (3, 4), may start at 0 or at 3.
        view = n.View({"a": (5, OWNED)}, None, ("flat",))
        rng = random.Random(11)
        sizes = set()
        for _ in range(60):
            moved = view.moved("flat", rng)
            self.assertEqual(moved[("A", "a")], [(0, 2)])
            self.assertEqual(moved[("C", "a")], [(2, 4)])
            self.assertTrue(set(moved[("B", "a")]) <= {(0, 1), (3, 4)})
            sizes.add(len(moved[("B", "a")]))
        # Two spans landing on one place count once.
        self.assertEqual(sizes, {1, 2})

    def test_starts_summary(self):
        view = n.View({"a": (5, OWNED)}, None, ("flat",))
        self.assertEqual(
            view.starts_summary("flat"),
            {"spans": 4, "median": 1.5, "shareWithOneStart": 0.5},
        )

    def test_starts_summary_is_a_median(self):
        # Free placement in five rows: the whole part has one start, a two-row span four.
        view = n.View({"a": (5, {"A": [(0, 4)], "B": [(0, 1)], "C": [(2, 3)]})}, None, ("free",))
        self.assertEqual(
            view.starts_summary("free"),
            {"spans": 3, "median": 4, "shareWithOneStart": 1 / 3},
        )

    def test_each_reference_gets_its_own_starts(self):
        # Eight rows, one scene boundary after row 3, and nobody else's edges anywhere, so
        # the flat reference allows every start and the scene reference only the two that
        # keep the boundary inside the span.
        view = n.View(
            {"a": (8, {"A": [(2, 4)], "B": []})},
            {"a": frozenset({3})},
            ("free", "flat", "flat-scene"),
        )
        starts = view.cells[("A", "a")]["starts"]
        self.assertEqual(starts["free"], [[0, 1, 2, 3, 4, 5]])
        self.assertEqual(starts["flat"], [[0, 1, 2, 3, 4, 5]])
        self.assertEqual(starts["flat-scene"], [[2, 3]])

    def test_free_moves_keep_lengths(self):
        view = n.View(PAIR, None, ("free",))
        moved = view.moved("free", random.Random(2))
        for key, spans in moved.items():
            self.assertTrue(all(0 <= lo and hi <= 9 for lo, hi in spans))
            self.assertTrue({g.length(s) for s in spans} <= {2, 4})

    def test_dataset_of_moved_spans(self):
        view = n.View(PAIR, None, ("free",))
        data = view.dataset({("A", "a"): [(1, 2)], ("B", "a"): []})
        self.assertEqual(data, {"a": (10, {"A": [(1, 2)], "B": []})})

    def test_flat_scene_needs_scene_boundaries(self):
        with self.assertRaises(ValueError):
            n.View(PAIR, None, ("flat-scene",))


class Reference(unittest.TestCase):
    def test_nothing_can_move(self):
        # Two whole-part spans: one start each. They are equal, so nothing crosses, and both
        # edges are the part's ends, so the score is 1.
        whole = {"a": (4, {"A": [(0, 3)], "B": [(0, 3)]})}
        ref = n.reference(n.View(whole, None, ("free",)), "free", 30, random.Random(1))
        for person in "AB":
            self.assertEqual(
                ref["byParticipant"][person]["n1"],
                {"mean": 0.0, "p025": 0.0, "p975": 0.0, "usable": 30},
            )
            self.assertEqual(ref["byParticipant"][person]["n2"]["mean"], 1.0)
        self.assertEqual(ref["pooledMean"]["n1"], 0.0)
        self.assertEqual(ref["pooledMean"]["n2"], 1.0)
        # The one pair is identical in every draw, so no draw has a non-identical pair.
        self.assertEqual(
            ref["pooledMean"]["pairKinds"],
            {
                "identical": 1.0,
                "properlyNested": 0.0,
                "crossing": 0.0,
                "crossingShareOfDifferent": None,
            },
        )
        self.assertIsNone(ref["byParticipant"]["A"]["crossingShareOfDifferent"])

    def test_draws_come_from_the_moved_spans(self):
        # Twelve rows, A (0, 5) and B (3, 8), both six rows, seven starts each.
        # A moved against B as recorded: start 3 equals B (ratio 0); every other start
        # overlaps B and crosses it, ratio 1 / (10/11) = 1.1. Mean 6/7 * 1.1.
        # B moved against A as recorded: start 0 equals A; starts 1..5 cross it; start 6
        # overlaps nothing and has no ratio. Mean of the usable draws 5/6 * 1.1.
        view = n.View({"a": (12, {"A": [(0, 5)], "B": [(3, 8)]})}, None, ("free",))
        ref = n.reference(view, "free", 3000, random.Random(4))
        a, b = ref["byParticipant"]["A"]["n1"], ref["byParticipant"]["B"]["n1"]
        self.assertAlmostEqual(a["mean"], 6 / 7 * 1.1, delta=0.03)
        self.assertEqual(a["usable"], 3000)
        self.assertAlmostEqual(b["mean"], 5 / 6 * 1.1, delta=0.03)
        self.assertAlmostEqual(b["usable"] / 3000, 6 / 7, delta=0.03)
        # A draw of A has a non-identical pair unless A lands on B (start 3): 6 of 7 draws,
        # and that pair always crosses. For B it is starts 1..5: 5 of 7 draws.
        a_share = ref["byParticipant"]["A"]["crossingShareOfDifferent"]
        b_share = ref["byParticipant"]["B"]["crossingShareOfDifferent"]
        self.assertEqual((a_share["mean"], b_share["mean"]), (1.0, 1.0))
        self.assertAlmostEqual(a_share["usable"] / 3000, 6 / 7, delta=0.03)
        self.assertAlmostEqual(b_share["usable"] / 3000, 5 / 7, delta=0.03)
        # The recorded spans cross, ratio 1.1, which is the largest value a draw can take.
        self.assertAlmostEqual(view.statistics()["n1"]["ratio"], 1.1)
        self.assertAlmostEqual(a["p975"], 1.1)
        self.assertEqual(a["p025"], 0.0)

    def test_each_pooled_mean_is_the_mean_of_its_own_statistic(self):
        view = n.View(invented(random.Random(21)), None, ("free",))
        rng = random.Random(3)
        draws = [view.statistics(view.moved("free", rng)) for _ in range(5)]
        pooled = n.reference(view, "free", 5, random.Random(3))["pooledMean"]

        def mean(pick):
            return sum(pick(d) for d in draws) / 5

        self.assertEqual(pooled["n1"], mean(lambda d: d["n1"]["ratio"]))
        self.assertEqual(pooled["n2"], mean(lambda d: d["n2"]["mean"]))
        self.assertEqual(pooled["nodeShare"], mean(lambda d: d["nodeShare"]["share"]))
        for part in view.parts:
            self.assertEqual(pooled["n1ByPart"][part], mean(lambda d: d["n1ByPart"][part]["ratio"]))
            self.assertEqual(pooled["n2ByPart"][part], mean(lambda d: d["n2ByPart"][part]["mean"]))
        # The five statistics differ, so a mean taken from the wrong one would show.
        values = [pooled["n1"], pooled["n2"], pooled["nodeShare"]]
        values += list(pooled["n1ByPart"].values()) + list(pooled["n2ByPart"].values())
        self.assertEqual(len(set(values)), 7)

    def test_summary(self):
        values = [float(v) for v in range(101)]
        self.assertEqual(
            n.summary(values, 101),
            {"mean": 50.0, "p025": 2.5, "p975": 97.5, "usable": 101},
        )

    def test_summary_needs_half_its_draws(self):
        self.assertIsNone(n.summary([1.0, None, None], 3))
        self.assertIsNotNone(n.summary([1.0, 2.0, None, None], 4))
        self.assertIsNone(n.summary([], 0))
        self.assertIsNone(n._mean([1.0, None, None], 3))
        self.assertEqual(n._mean([1.0, 3.0, None, None], 4), 2.0)


def chain(start: int, count: int = 10) -> list:
    """``count`` spans that all hold rows ``start`` and ``start + 1``: every two overlap."""
    return [(start, start + k) for k in range(1, count + 1)]


class Measurable(unittest.TestCase):
    def test_enough_participants_and_pairs(self):
        # Two pairs of participants in two far stretches: 100 overlapping pairs in each.
        parts = {
            "a": (
                80,
                {"P1": chain(0), "P2": chain(0), "P3": chain(40), "P4": chain(40)},
            )
        }
        check = n.measurable(n.View(parts))
        self.assertEqual(check["overlappingPairs"], 200)
        self.assertEqual(check["participantsHoldingEnough"], {"a": 4})
        self.assertTrue(check["measurable"])

    def test_too_few_pairs(self):
        # One of P4's ten spans is moved away from everyone: 100 + 90 pairs.
        parts = {
            "a": (
                80,
                {
                    "P1": chain(0),
                    "P2": chain(0),
                    "P3": chain(40),
                    "P4": chain(40, 9) + [(70, 71)],
                },
            )
        }
        check = n.measurable(n.View(parts))
        self.assertEqual(check["overlappingPairs"], 190)
        self.assertEqual(check["participantsHoldingEnough"], {"a": 4})
        self.assertFalse(check["measurable"])
        self.assertEqual(check["reasons"], ["190 overlapping pairs in all"])

    def test_too_few_participants_holding_ten_spans(self):
        # All in one stretch, P4 with nine spans: 3 * 100 + 3 * 90 pairs, three hold enough.
        parts = {
            "a": (
                80,
                {"P1": chain(0), "P2": chain(0), "P3": chain(0), "P4": chain(0, 9)},
            )
        }
        check = n.measurable(n.View(parts))
        self.assertEqual(check["overlappingPairs"], 570)
        self.assertEqual(check["participantsHoldingEnough"], {"a": 3})
        self.assertFalse(check["measurable"])
        self.assertEqual(len(check["reasons"]), 1)

    def test_every_part_must_hold_enough(self):
        people = {"P1": chain(0), "P2": chain(0), "P3": chain(0), "P4": chain(0)}
        thin = {"P1": chain(0), "P2": chain(0), "P3": chain(0), "P4": []}
        check = n.measurable(n.View({"a": (80, people), "b": (80, thin)}))
        self.assertEqual(check["participantsHoldingEnough"], {"a": 4, "b": 3})
        self.assertFalse(check["measurable"])

    def test_judge_stops_on_an_unmeasurable_dataset(self):
        judged = n.judge(PAIR, None, ("free", "flat"), 5, "s")
        self.assertFalse(judged["measured"])
        self.assertNotIn("observed", judged)
        self.assertIn("overlapping pairs", judged["reason"])


class Rule(unittest.TestCase):
    T, F = True, False

    def test_shown_needs_five_on_each_measure(self):
        five = [True] * 5 + [False]
        four = [True] * 4 + [False] * 2
        self.assertEqual(n.outcome(five, five), "shown")
        self.assertEqual(n.outcome(four, [True] * 6), "mixed")
        self.assertEqual(n.outcome([True] * 6, four), "mixed")

    def test_not_shown_allows_one_on_each_measure(self):
        one = [True] + [False] * 5
        two = [True] * 2 + [False] * 4
        self.assertEqual(n.outcome(one, one), "not shown")
        self.assertEqual(n.outcome([False] * 6, [False] * 6), "not shown")
        self.assertEqual(n.outcome(two, one), "mixed")
        self.assertEqual(n.outcome(one, two), "mixed")

    def test_an_untestable_participant_has_not_passed(self):
        self.assertEqual(n.outcome([True] * 5 + [None], [True] * 6), "shown")
        self.assertEqual(n.outcome([True] * 4 + [None, False], [True] * 6), "mixed")

    def test_too_few_testable_participants_conclude_nothing(self):
        self.assertEqual(n.outcome([None] * 6, [False] * 6), "not computable")
        self.assertEqual(
            n.outcome([False] * 6, [None] * 2 + [False] * 4), "not computable"
        )
        self.assertEqual(n.outcome([None] + [False] * 5, [False] * 6), "not shown")

    def test_percentile_tests(self):
        ref = {"p025": 0.4, "p975": 0.9}
        self.assertIs(n._below(0.39, ref), True)
        self.assertIs(n._below(0.4, ref), False)
        self.assertIs(n._above(0.91, ref), True)
        self.assertIs(n._above(0.9, ref), False)
        self.assertIsNone(n._below(None, ref))
        self.assertIsNone(n._below(0.1, None))
        self.assertIsNone(n._above(None, ref))
        self.assertIsNone(n._above(0.95, None))

    def test_each_participant_is_tested_on_their_own_value(self):
        # A's own ratio 0.2 is below A's 2.5th percentile 0.4; the pooled 0.5 is not.
        # B's own 0.9 is not below 0.6; B's own score 0.8 is above B's 97.5th percentile 0.7.
        observed = {
            "n1": {"ratio": 0.5},
            "n1ByParticipant": {"A": {"ratio": 0.2}, "B": {"ratio": 0.9}},
            "n2": {"mean": 0.65, "byParticipant": {"A": 0.5, "B": 0.8}},
        }
        ref = {
            "byParticipant": {
                "A": {"n1": {"p025": 0.4, "p975": 1.0}, "n2": {"p025": 0.3, "p975": 0.6}},
                "B": {"n1": {"p025": 0.6, "p975": 1.0}, "n2": {"p025": 0.3, "p975": 0.7}},
            }
        }
        self.assertEqual(
            n.participant_tests(observed, ref, ["A", "B"]),
            {
                "A": {"n1Below": True, "n2Above": False},
                "B": {"n1Below": False, "n2Above": True},
            },
        )

    def test_a_tight_reference_voids_everything_but_shown(self):
        self.assertEqual(n.settled("not shown", True), "reference too tight")
        self.assertEqual(n.settled("mixed", True), "reference too tight")
        self.assertEqual(n.settled("shown", True), "shown")
        self.assertEqual(n.settled("not shown", False), "not shown")

    def test_too_tight(self):
        self.assertTrue(n.too_tight("flat", 4.5))
        self.assertFalse(n.too_tight("flat", 5.0))
        self.assertTrue(n.too_tight("flat-scene", None))
        self.assertFalse(n.too_tight("free", 1.0))

    def test_over(self):
        self.assertEqual(n._over(0.3, 0.6), 0.5)
        self.assertIsNone(n._over(None, 0.6))
        self.assertIsNone(n._over(0.3, None))
        self.assertIsNone(n._over(0.3, 0.0))


class Trees(unittest.TestCase):
    def test_a_tree_over_n_rows_has_n_minus_one_nodes_and_none_cross(self):
        nodes = n.tree_nodes(40, random.Random(8))
        flat = [node for members in nodes.values() for node in members]
        # A binary tree with 40 leaves has 39 nodes of two rows or more, the root among them.
        self.assertEqual(len(flat), 39)
        self.assertIn((0, 39), flat)
        for length, members in nodes.items():
            self.assertTrue(all(g.length(m) == length for m in members))
        self.assertTrue(all(g.relation(a, b) != "crossing" for a in flat for b in flat))

    def test_one_row_has_no_node(self):
        self.assertEqual(n.tree_nodes(1, random.Random(0)), {})

    def test_node_near_takes_the_nearest_start(self):
        nodes = {2: [(0, 1), (6, 7)], 5: [(10, 14)]}
        self.assertEqual(n.node_near(nodes, (5, 6), random.Random(0)), (6, 7))
        self.assertEqual(n.node_near(nodes, (1, 2), random.Random(0)), (0, 1))

    def test_node_near_falls_back_to_the_nearest_length_shorter_first(self):
        nodes = {2: [(0, 1)], 4: [(0, 3)], 9: [(0, 8)]}
        # No node of three rows: two and four are equally near, and two is taken.
        self.assertEqual(n.node_near(nodes, (0, 2), random.Random(0)), (0, 1))
        # No node of six, five or seven rows: four is two away and taken before nine.
        self.assertEqual(n.node_near(nodes, (0, 5), random.Random(0)), (0, 3))
        # Eight is one away from nine.
        self.assertEqual(n.node_near(nodes, (0, 7), random.Random(0)), (0, 8))

    def test_node_near_draws_among_ties(self):
        nodes = {2: [(0, 1), (6, 7)]}
        seen = {n.node_near(nodes, (3, 4), random.Random(s)) for s in range(30)}
        self.assertEqual(seen, {(0, 1), (6, 7)})

    def test_jitter(self):
        self.assertEqual(n.jitter((5, 9), 20, 0.0, random.Random(0)), (5, 9))
        seen = {n.jitter((5, 9), 20, 1.0, random.Random(s)) for s in range(60)}
        self.assertEqual(seen, {(4, 8), (4, 10), (6, 8), (6, 10)})
        # In a two-row part every move leaves the part or empties the span.
        self.assertEqual(n.jitter((0, 1), 2, 1.0, random.Random(0)), (0, 1))

    def test_jitter_never_leaves_a_span_of_one_row(self):
        # Both edges of (3, 5) move. Moving both inward would leave row 4 alone, so that move
        # is refused and the span stays; the other three moves are made.
        moved = {n.jitter((3, 5), 20, 1.0, random.Random(k)) for k in range(40)}
        self.assertEqual(moved, {(2, 4), (2, 6), (3, 5), (4, 6)})

    def test_spans_of_one_shared_tree_never_cross(self):
        base = invented(random.Random(21))
        shared = n.tree_dataset(base, random.Random(22), shared=True)
        apart = n.tree_dataset(base, random.Random(22), shared=False)
        for part, (rows, by) in shared.items():
            self.assertEqual(g.pair_counts(by)["crossing"], 0)
            self.assertGreater(g.pair_counts(by)["pairs"], 100)
            self.assertEqual(sorted(by), sorted(base[part][1]))
        self.assertGreater(
            sum(g.pair_counts(by)["crossing"] for _, by in apart.values()), 50
        )

    def test_noise_makes_a_shared_tree_cross(self):
        base = invented(random.Random(21))
        noisy = n.tree_dataset(base, random.Random(22), shared=True, noise=0.2)
        self.assertGreater(
            sum(g.pair_counts(by)["crossing"] for _, by in noisy.values()), 0
        )

    def test_edge_weighted_placement(self):
        # Forty rows. Five participants share (10, 14); F has (30, 34). Edge positions 10 and
        # 15 are used by five, 30 and 35 by one. A five-row span has 36 starts, with weights
        # (used at left + 0.5) * (used at right + 0.5):
        #   start 10: 5.5 * 5.5 = 30.25    start 30: 1.5 * 1.5 = 2.25
        #   starts 5 and 15: 0.5 * 5.5 = 2.75 each
        #   starts 25 and 35: 0.5 * 1.5 = 0.75 each
        #   the other 30 starts: 0.25 each, 7.5 together.
        # Total 47; F's span lands on start 10 with probability 30.25 / 47.
        by = {p: [(10, 14)] for p in "ABCDE"}
        by["F"] = [(30, 34)]
        rng = random.Random(6)
        hits = 0
        for _ in range(3000):
            moved = n.edge_weighted_dataset({"a": (40, by)}, rng)
            self.assertEqual(len(moved["a"][1]["F"]), 1)
            hits += int(moved["a"][1]["F"] == [(10, 14)])
        self.assertAlmostEqual(hits / 3000, 30.25 / 47, delta=0.03)

    def test_every_control_keeps_parts_and_participants(self):
        base = invented(random.Random(21))
        for kind in n.CONTROLS:
            data = n.control_dataset(kind, base, random.Random(1))
            self.assertEqual(sorted(data), sorted(base))
            for part in base:
                self.assertEqual(data[part][0], base[part][0])
                self.assertEqual(sorted(data[part][1]), sorted(base[part][1]))
        with self.assertRaises(ValueError):
            n.control_dataset("other", base, random.Random(1))

    def test_flat_controls_are_controls(self):
        self.assertEqual(n.FLAT_CONTROLS, ("flat", "edges", "tree-edges"))
        self.assertTrue(set(n.FLAT_CONTROLS) < set(n.CONTROLS))

    def test_the_flat_control_is_a_draw_of_the_flat_reference(self):
        # As in Moving: A's and C's spans cannot move, B's may start at 0 or 3.
        for seed in range(20):
            data = n.control_dataset("flat", {"a": (5, OWNED)}, random.Random(seed))
            self.assertEqual(data["a"][1]["A"], [(0, 2)])
            self.assertEqual(data["a"][1]["C"], [(2, 4)])
            self.assertTrue(set(data["a"][1]["B"]) <= {(0, 1), (3, 4)})

    def test_the_edge_controls_are_not_trees(self):
        base = invented(random.Random(21))
        for kind in ("edges", "tree-edges"):
            data = n.control_dataset(kind, base, random.Random(9))
            crossing = sum(g.pair_counts(by)["crossing"] for _, by in data.values())
            self.assertGreater(crossing, 50, kind)

    def test_the_noisy_tree_is_a_shared_tree_with_some_edges_moved(self):
        base = invented(random.Random(21))
        exact = n.control_dataset("tree", base, random.Random(9))
        noisy = n.control_dataset("noisy-tree", base, random.Random(9))
        crossing = sum(g.pair_counts(by)["crossing"] for _, by in noisy.values())
        self.assertEqual(sum(g.pair_counts(by)["crossing"] for _, by in exact.values()), 0)
        self.assertGreater(crossing, 0)
        # Far fewer crossings than separate trees give over the same spans.
        apart = n.control_dataset("separate-trees", base, random.Random(9))
        self.assertLess(
            crossing, sum(g.pair_counts(by)["crossing"] for _, by in apart.values()) / 2
        )
        self.assertEqual(n.NOISE, 0.2)


class Judged(unittest.TestCase):
    """The rule on invented datasets whose answer is known by construction."""

    @classmethod
    def setUpClass(cls):
        cls.base = invented(random.Random(21))
        cls.tree = n.judge(
            n.tree_dataset(cls.base, random.Random(31), shared=True),
            None,
            ("free", "flat"),
            80,
            "t",
        )
        cls.apart = n.judge(
            n.tree_dataset(cls.base, random.Random(31), shared=False),
            None,
            ("free", "flat"),
            80,
            "t",
        )

    def test_a_shared_tree_is_shown(self):
        self.assertTrue(self.tree["measured"])
        self.assertEqual(self.tree["observed"]["n1"]["crossing"], 0)
        self.assertEqual(self.tree["rule"]["flat"]["n1Passes"], 6)
        self.assertEqual(self.tree["rule"]["flat"]["n2Passes"], 6)
        self.assertEqual(self.tree["rule"]["flat"]["outcome"], "shown")
        self.assertEqual(self.tree["rule"]["flat"]["n1OverReferenceMean"], 0.0)

    def test_the_crossing_test_on_non_identical_pairs(self):
        tree = self.tree["rule"]["flat"]["afterFirstRun"]
        apart = self.apart["rule"]["flat"]["afterFirstRun"]
        self.assertEqual(tree["participantsBelowOnDifferentPairs"], 6)
        self.assertEqual(sorted(tree["belowOnDifferentPairs"]), self.tree["participants"])
        self.assertLessEqual(apart["participantsBelowOnDifferentPairs"], 1)

    def test_different_pairs_by_hand(self):
        # A's share 0.2 is below A's 2.5th percentile 0.3; B's 0.5 is not below 0.4; C has no
        # non-identical pair.
        observed = {
            "pairKindsByParticipant": {
                "A": {"crossingShareOfDifferent": 0.2},
                "B": {"crossingShareOfDifferent": 0.5},
                "C": {"crossingShareOfDifferent": None},
            }
        }
        ref = {
            "byParticipant": {
                "A": {"crossingShareOfDifferent": {"p025": 0.3, "p975": 0.9}},
                "B": {"crossingShareOfDifferent": {"p025": 0.4, "p975": 0.9}},
                "C": {"crossingShareOfDifferent": {"p025": 0.4, "p975": 0.9}},
            }
        }
        self.assertEqual(
            n.different_pairs(observed, ref, ["A", "B", "C"]),
            {
                "belowOnDifferentPairs": {"A": True, "B": False, "C": None},
                "participantsBelowOnDifferentPairs": 1,
            },
        )

    def test_separate_trees_are_not_shown(self):
        self.assertTrue(self.apart["measured"])
        self.assertEqual(self.apart["rule"]["flat"]["outcome"], "not shown")
        self.assertGreater(self.apart["rule"]["flat"]["n1OverReferenceMean"], 0.8)

    def test_free_is_drawn_and_never_called_tight(self):
        self.assertIn("free", self.tree["references"])
        self.assertFalse(self.tree["rule"]["free"]["referenceTooTight"])
        self.assertEqual(self.tree["references"]["flat"]["reps"], 80)

    def test_shared_edges_alone_pass_against_free_placement_only(self):
        # Edges as shared as a tree's and nothing that nests. Against free placement every
        # participant passes; against the flat reference at most one does. Each reference
        # judges with its own draws.
        data = n.control_dataset("tree-edges", self.base, random.Random(41))
        judged = n.judge(data, None, ("free", "flat"), 80, "e")
        self.assertEqual(judged["rule"]["free"]["n1Passes"], 6)
        self.assertLessEqual(judged["rule"]["flat"]["n1Passes"], 1)
        self.assertLessEqual(judged["rule"]["flat"]["n2Passes"], 1)
        for rule in ("free", "flat"):
            self.assertEqual(
                judged["rule"][rule]["byParticipant"],
                n.participant_tests(
                    judged["observed"], judged["references"][rule], judged["participants"]
                ),
            )

    def test_a_tight_reference_is_said_so(self):
        # With the room a reference must leave set beyond reach, every reference but free is
        # tight: a "not shown" is voided, a "shown" stands.
        from unittest import mock

        with mock.patch.object(n, "MIN_STARTS", 10**6):
            apart = n.judge(
                n.tree_dataset(self.base, random.Random(31), shared=False),
                None,
                ("free", "flat"),
                80,
                "t",
            )
            tree = n.judge(
                n.tree_dataset(self.base, random.Random(31), shared=True),
                None,
                ("free", "flat"),
                80,
                "t",
            )
        self.assertTrue(apart["rule"]["flat"]["referenceTooTight"])
        self.assertEqual(apart["rule"]["flat"]["outcome"], "reference too tight")
        self.assertFalse(apart["rule"]["free"]["referenceTooTight"])
        self.assertTrue(tree["rule"]["flat"]["referenceTooTight"])
        self.assertEqual(tree["rule"]["flat"]["outcome"], "shown")

    def test_the_same_seed_gives_the_same_draws(self):
        again = n.judge(
            n.tree_dataset(self.base, random.Random(31), shared=False),
            None,
            ("free", "flat"),
            80,
            "t",
        )
        self.assertEqual(again["references"], self.apart["references"])
        other = n.judge(
            n.tree_dataset(self.base, random.Random(31), shared=False),
            None,
            ("free", "flat"),
            80,
            "u",
        )
        self.assertNotEqual(other["references"], self.apart["references"])

    def test_controls(self):
        result = n.controls(self.base, 3, 40, "c")
        self.assertEqual(sorted(result), sorted(n.CONTROLS))
        for kind, entry in result.items():
            self.assertEqual(sum(entry["outcomes"].values()), 3)
            self.assertEqual((entry["datasets"], entry["reps"]), (3, 40))
        self.assertEqual(result["tree"]["outcomes"], {"shown": 3})
        self.assertEqual(result["tree"]["meanN1"], 0.0)
        self.assertEqual(
            result["tree"]["meanParticipantsPassing"], {"n1": 6.0, "n2": 6.0}
        )
        self.assertEqual(
            result["tree"]["participantsPassing"], {"n1": [6, 6, 6], "n2": [6, 6, 6]}
        )
        apart = result["separate-trees"]["participantsPassing"]
        self.assertEqual((len(apart["n1"]), len(apart["n2"])), (3, 3))
        self.assertEqual(
            result["separate-trees"]["meanParticipantsPassing"]["n1"],
            sum(apart["n1"]) / 3,
        )
        self.assertLessEqual(max(apart["n1"] + apart["n2"]), 1)
        self.assertNotIn("shown", result["separate-trees"]["outcomes"])
        self.assertGreater(result["separate-trees"]["meanN1"], 0.7)
        # N2 is near 1 on a shared tree and near 1/2 on separate ones, where N1 is 0 and 1.
        self.assertGreater(result["tree"]["meanN2"], 0.9)
        self.assertLess(abs(result["separate-trees"]["meanN2"] - 0.5), 0.1)
        self.assertEqual(result["tree"]["meanPairKinds"]["crossing"], 0.0)
        self.assertGreater(result["tree"]["meanPairKinds"]["identical"], 100)
        self.assertGreater(
            result["separate-trees"]["meanPairKinds"]["crossing"],
            result["separate-trees"]["meanPairKinds"]["identical"],
        )

    def test_controls_are_the_named_datasets_judged_with_their_own_seeds(self):
        mine = n.simulated(
            lambda rng: n.control_dataset("noisy-tree", self.base, rng),
            3,
            40,
            "c:control:noisy-tree",
        )
        self.assertEqual(n.controls(self.base, 3, 40, "c")["noisy-tree"], mine)
        rng = random.Random("c:control:noisy-tree")
        counts = []
        for index in range(3):
            data = n.control_dataset("noisy-tree", self.base, rng)
            judged = n.judge(data, None, ("flat",), 40, f"c:control:noisy-tree:{index}")
            counts.append(judged["rule"]["flat"]["n2Passes"])
        self.assertEqual(mine["participantsPassing"]["n2"], counts)

    def test_mean_pair_kinds_is_a_mean_over_the_datasets(self):
        rng = random.Random("c:control:noisy-tree")
        crossing, identical = [], []
        for _ in range(3):
            data = n.control_dataset("noisy-tree", self.base, rng)
            kinds = n.View(data).statistics()["pairKinds"]
            crossing.append(kinds["crossing"])
            identical.append(kinds["identical"])
        self.assertEqual(len(set(crossing)), 3)
        self.assertEqual(
            n.controls(self.base, 3, 40, "c")["noisy-tree"]["meanPairKinds"],
            {"crossing": sum(crossing) / 3, "identical": sum(identical) / 3},
        )

    def test_edges_moved(self):
        # Without noise no edge moves. With every move tried, a span of two rows away from
        # the part's ends moves in three of the four ways (left, right, outward) and is
        # refused in the fourth (inward, which would leave no row). Each move made shifts both
        # edges, so three quarters of the edges move. A longer span is refused only where its
        # node touches an end of the part, so more of its edges move.
        spans = [(100 + 4 * k, 101 + 4 * k) for k in range(40)]
        short = {"a": (400, {p: list(spans) for p in "ABC"})}
        counted = n.edges_moved(short, (0.0, 1.0), 20, "e")
        self.assertEqual(counted["0.0"]["moved"], 0)
        self.assertEqual(counted["0.0"]["share"], 0.0)
        # Three participants, 40 spans, two edges, 20 datasets.
        self.assertEqual(counted["0.0"]["edges"], 3 * 40 * 2 * 20)
        self.assertEqual(counted["1.0"]["edges"], 3 * 40 * 2 * 20)
        self.assertAlmostEqual(counted["1.0"]["share"], 0.75, delta=0.03)
        self.assertEqual(
            counted["1.0"]["share"], counted["1.0"]["moved"] / counted["1.0"]["edges"]
        )
        long = {"a": (400, {p: [(100, 139), (200, 249)] for p in "ABC"})}
        self.assertGreater(
            n.edges_moved(long, (1.0,), 20, "e")["1.0"]["share"], counted["1.0"]["share"]
        )
        empty = {"a": (4, {"A": []})}
        self.assertIsNone(n.edges_moved(empty, (0.5,), 2, "e")["0.5"]["share"])

    def test_noise_sweep(self):
        swept = n.noise_sweep(self.base, (0.0, 0.9), 3, 40, "c")
        self.assertEqual(sorted(swept), ["0.0", "0.9"])
        # Without noise it is the shared tree: nothing crosses and the rule says shown.
        self.assertEqual(swept["0.0"]["outcomes"], {"shown": 3})
        self.assertEqual(swept["0.0"]["meanN1"], 0.0)
        # With nearly every edge moved, spans cross and fewer of them coincide.
        self.assertGreater(swept["0.9"]["meanN1"], 0.4)
        self.assertNotIn("shown", swept["0.9"]["outcomes"])
        self.assertLess(
            swept["0.9"]["meanPairKinds"]["identical"],
            swept["0.0"]["meanPairKinds"]["identical"],
        )
        self.assertEqual(
            swept["0.9"],
            n.simulated(
                lambda rng: n.tree_dataset(self.base, rng, shared=True, noise=0.9),
                3,
                40,
                "c:noise:0.9",
            ),
        )

    def test_other_seeds(self):
        noisy = n.tree_dataset(self.base, random.Random(31), shared=True, noise=0.9)
        again = n.other_seeds(noisy, None, ("flat",), 40, ["s0", "s4"])
        self.assertEqual(sorted(again), ["s0", "s4"])
        for seed, verdicts in again.items():
            flat = n.judge(noisy, None, ("flat",), 40, seed)["rule"]["flat"]
            self.assertEqual(
                verdicts,
                {
                    "flat": {
                        "n1Passes": flat["n1Passes"],
                        "n2Passes": flat["n2Passes"],
                        "outcome": flat["outcome"],
                        "participantsBelowOnDifferentPairs": flat["afterFirstRun"][
                            "participantsBelowOnDifferentPairs"
                        ],
                    }
                },
            )
        # The two seeds give different counts on the same dataset, which is the point: each
        # count in the verdict differs between them, so one seed's verdict is not the other's.
        for key in ("n1Passes", "n2Passes", "participantsBelowOnDifferentPairs"):
            self.assertNotEqual(again["s0"]["flat"][key], again["s4"]["flat"][key])
        exact = n.tree_dataset(self.base, random.Random(31), shared=True)
        self.assertEqual(
            n.other_seeds(exact, None, ("flat",), 40, ["a"])["a"]["flat"]["outcome"], "shown"
        )

    def test_other_seeds_on_an_unmeasurable_dataset(self):
        thin = {
            name: (rows, {p: spans[:2] for p, spans in by.items()})
            for name, (rows, by) in self.base.items()
        }
        self.assertEqual(n.other_seeds(thin, None, ("flat",), 10, ["x"]), {"x": None})


def judged(outcome="not shown", n2=0.6, flat_n2=0.5):
    return {
        "measured": True,
        "observed": {"n2": {"mean": n2}},
        "references": {"flat": {"pooledMean": {"n2": flat_n2}}},
        "rule": {
            "flat": {
                "outcome": outcome,
                "n1Passes": 1,
                "n2Passes": 0,
                "n1OverReferenceMean": 0.9,
            },
            "flat-scene": {"outcome": "mixed"},
        },
    }


def control_results(tree_shown=20, alarms=(0, 0, 0), tree_n2=0.9):
    out = {
        "tree": {"datasets": 20, "outcomes": {"shown": tree_shown}, "meanN2": tree_n2}
    }
    for kind, count in zip(n.FLAT_CONTROLS, alarms):
        out[kind] = {"datasets": 20, "outcomes": {"shown": count} if count else {}}
    return out


class Reading(unittest.TestCase):
    def test_unmeasurable(self):
        self.assertEqual(
            n.reading({"measured": False, "reason": "why"}, None),
            {"outcome": "not measurable", "reason": "why"},
        )

    def test_not_shown_is_informative_when_the_rule_finds_sixteen_trees_in_twenty(self):
        self.assertEqual(
            n.reading(judged(), control_results(16))["qualified"], "not shown"
        )
        self.assertEqual(
            n.reading(judged(), control_results(15))["qualified"],
            "not shown, uninformative",
        )

    def test_shown_is_reliable_with_two_false_alarms_in_twenty(self):
        self.assertEqual(
            n.reading(judged("shown"), control_results(20, (2, 2, 2)))["qualified"],
            "shown",
        )
        for alarms in ((3, 0, 0), (0, 3, 0), (0, 0, 3)):
            self.assertEqual(
                n.reading(judged("shown"), control_results(20, alarms))["qualified"],
                "shown, unreliable",
            )

    def test_the_qualifiers_touch_only_their_own_outcome(self):
        self.assertEqual(
            n.reading(judged("mixed"), control_results(0, (9, 9, 9)))["qualified"],
            "mixed",
        )
        self.assertEqual(
            n.reading(judged("shown"), control_results(0))["qualified"], "shown"
        )
        self.assertEqual(
            n.reading(judged("not shown"), control_results(20, (9, 9, 9)))["qualified"],
            "not shown",
        )

    def test_position_between_flat_and_tree(self):
        read = n.reading(judged(n2=0.6, flat_n2=0.5), control_results(tree_n2=0.9))
        self.assertAlmostEqual(read["n2BetweenFlatAndTree"], 0.25)
        self.assertEqual(read["againstFlatScene"], "mixed")
        self.assertEqual(read["n1OverFlatMean"], 0.9)
        self.assertEqual(read["treeControlShownShare"], 1.0)
        level = n.reading(judged(flat_n2=0.9), control_results(tree_n2=0.9))
        self.assertIsNone(level["n2BetweenFlatAndTree"])

    def test_without_controls(self):
        read = n.reading(judged("mixed"), None)
        self.assertEqual(read["qualified"], "mixed")
        self.assertNotIn("treeControlShownShare", read)


class WithoutVerdict(unittest.TestCase):
    def test_separation_by_hand(self):
        # Marked boundaries 0 and 3 have 0.9 and 0.5; unmarked 1 and 4 have 0.1 and 0.5;
        # boundary 2 is unmeasured. 0.9 beats both, 0.5 beats 0.1 and ties 0.5: 3.5 of 4.
        result = n.separation([0.9, 0.1, None, 0.5, 0.5], frozenset({0, 3}))
        self.assertEqual(result, {"marked": 2, "unmarked": 2, "auc": 0.875})

    def test_separation_needs_both_sides(self):
        self.assertIsNone(n.separation([0.9, None], frozenset({1}))["auc"])
        self.assertIsNone(n.separation([0.9, 0.2], frozenset())["auc"])

    def test_identical_halves_agree_fully(self):
        spans = [(0, 2), (3, 6), (2, 4), (7, 9), (5, 8)]
        parts = {"a": (12, {p: list(spans) for p in "ABCD"})}
        result = n.split_half(parts)
        # Four participants split two against two in three ways, one part.
        self.assertEqual(result["correlations"], 3)
        self.assertAlmostEqual(result["meanRho"], 1.0)

    def test_split_half_is_computed_within_each_part(self):
        # Part b, five rows. Strength from A's (0, 1) and (2, 4): 1/3, 3/4, 1/3, 1/3. From B's
        # (0, 2) and (3, 4): 1/3, 1/3, 3/4, 1/3. Midranks 2, 4, 2, 2 against 2, 2, 4, 2:
        # the products of the deviations sum to -1 and each side's squares to 3, rho -1/3.
        # Part c, three rows, has two boundaries: too few for a rank correlation of its own.
        # Ranked together with part b's they would lift the agreement to 0.02.
        opposite = {"A": [(0, 1), (2, 4)], "B": [(0, 2), (3, 4)]}
        short = {"A": [(0, 1)], "B": [(0, 1)]}
        result = n.split_half({"b": (5, opposite), "c": (3, short)})
        self.assertEqual(result["correlations"], 1)
        self.assertAlmostEqual(result["meanRho"], -1 / 3)

    def test_split_half_averages_over_parts(self):
        # Part a: identical halves, rho 1. Part b as above, rho -1/3.
        same = {"A": [(0, 1), (2, 4)], "B": [(0, 1), (2, 4)]}
        opposite = {"A": [(0, 1), (2, 4)], "B": [(0, 2), (3, 4)]}
        result = n.split_half({"a": (5, same), "b": (5, opposite)})
        self.assertEqual(result["correlations"], 2)
        self.assertAlmostEqual(result["meanRho"], 1 / 3)

    def test_split_half_needs_two_participants(self):
        self.assertIsNone(n.split_half({"a": (12, {"A": [(0, 2)]})}))

    def test_split_half_free_is_near_zero_for_unrelated_spans(self):
        base = invented(random.Random(21), centres=40)
        result = n.split_half_free(base, 20, random.Random(3))
        self.assertEqual(result["usable"], 20)
        self.assertLess(abs(result["mean"]), 0.15)

    def test_description(self):
        parts = {
            "a": (40, {"A": [(0, 1), (0, 2), (0, 4), (9, 9)], "B": [(0, 5), (0, 9)]}),
            "b": (40, {"A": [(0, 10), (0, 19)], "B": [(0, 20), (0, 20)]}),
        }
        d = n.description(parts)
        self.assertEqual(
            d["enteringSpans"], {"a": {"A": 3, "B": 2}, "b": {"A": 2, "B": 1}}
        )
        self.assertEqual(d["total"], 8)
        self.assertEqual(
            d["lengths"], {"2": 1, "3-5": 2, "6-10": 2, "11-20": 2, "over 20": 1}
        )
        self.assertEqual(d["longest"], 21)
        self.assertAlmostEqual(d["meanLength"], (2 + 3 + 5 + 6 + 10 + 11 + 20 + 21) / 8)
        self.assertEqual(d["rows"], {"a": 40, "b": 40})


class PartsFrom(unittest.TestCase):
    FILMS = {
        "a": Film("a", 10, tuple([1] * 5 + [2] * 5), 30.0),
        "b": Film("b", 8, tuple([3] * 8), 24.0),
    }

    def unit(self, participant, film, rows, label):
        return Unit(participant, "recall", 0, film, tuple(rows), label)

    def test_units_enter_by_label_and_keep_their_span(self):
        units = [
            self.unit("P1", "a", range(2, 5), "precise"),
            self.unit("P1", "a", range(0, 7), "summary"),
            self.unit("P1", "b", range(1, 3), "commentary"),
            self.unit("P2", "b", range(4, 8), "precise"),
            Unit("P2", "recall", 0, None, (), "precise"),
        ]
        parts = run_nesting.parts_from(
            self.FILMS, units, ["P1", "P2"], ("precise", "summary")
        )
        self.assertEqual(
            parts,
            {
                "a": (10, {"P1": [(2, 4), (0, 6)], "P2": []}),
                "b": (8, {"P1": [], "P2": [(4, 7)]}),
            },
        )
        every = run_nesting.parts_from(
            self.FILMS, units, ["P1", "P2"], run_nesting.ALL_TYPES
        )
        self.assertEqual(every["b"][1]["P1"], [(1, 2)])

    def test_a_unit_of_another_participant_is_refused(self):
        units = [self.unit("P9", "a", range(2, 5), "precise")]
        with self.assertRaises(run_nesting.loaders.LoadError):
            run_nesting.parts_from(self.FILMS, units, ["P1"], ("precise",))

    def test_the_main_analysis_is_precise_and_summary(self):
        self.assertEqual(run_nesting.RECALL_TYPES, ("precise", "summary"))
        self.assertEqual(
            run_nesting.ALL_TYPES, ("precise", "summary", "commentary", "confabulation")
        )


class Args:
    reps = 30
    control_datasets = 2
    control_reps = 20
    seed = 5


class Analysis(unittest.TestCase):
    """run_nesting.analysis on invented films and spans."""

    @classmethod
    def setUpClass(cls):
        cls.parts = invented(random.Random(21))
        cls.films = {
            name: Film(name, rows, tuple(r // 20 for r in range(rows)), None)
            for name, (rows, _) in cls.parts.items()
        }
        cls.full = run_nesting.analysis(cls.films, cls.parts, Args, True)
        cls.plain = run_nesting.analysis(cls.films, cls.parts, Args, False)

    def thin(self):
        """The same parts with two spans a participant: too few to measure."""
        return {
            name: (rows, {p: spans[:2] for p, spans in by.items()})
            for name, (rows, by) in self.parts.items()
        }

    def test_every_reference_is_drawn_and_judged(self):
        result = self.full["result"]
        self.assertTrue(result["measured"])
        self.assertEqual(sorted(result["references"]), sorted(n.RULES))
        self.assertEqual(sorted(result["rule"]), sorted(n.RULES))
        self.assertEqual(result["references"]["flat-scene"]["reps"], 30)

    def test_the_scene_reference_is_at_least_as_tight_as_the_flat_one(self):
        refs = self.full["result"]["references"]
        self.assertLessEqual(
            refs["flat-scene"]["starts"]["median"], refs["flat"]["starts"]["median"]
        )
        self.assertLess(refs["flat"]["starts"]["median"], refs["free"]["starts"]["median"])

    def test_controls_only_when_asked(self):
        self.assertEqual(sorted(self.full["controls"]), sorted(n.CONTROLS))
        self.assertEqual(self.full["controls"]["tree"]["datasets"], 2)
        self.assertIn("treeControlShownShare", self.full["reading"])
        self.assertNotIn("controls", self.plain)
        self.assertNotIn("treeControlShownShare", self.plain["reading"])
        self.assertEqual(self.plain["result"], self.full["result"])

    def test_checks_added_after_the_review(self):
        later = self.full["afterReview"]
        self.assertNotIn("afterReview", self.plain)
        self.assertEqual(sorted(later["noiseSweep"]), ["0.3", "0.4", "0.5", "0.7"])
        levels = ["0.2", "0.3", "0.4", "0.5", "0.7"]
        self.assertEqual(sorted(later["edgesMoved"]), levels)
        self.assertEqual(
            later["edgesMoved"], n.edges_moved(self.parts, (0.2, 0.3, 0.4, 0.5, 0.7), 2, "5")
        )
        shares = [later["edgesMoved"][level]["share"] for level in levels]
        self.assertEqual(shares, sorted(shares))
        self.assertEqual(later["noiseSweep"]["0.5"]["datasets"], 2)
        self.assertEqual(later["noiseSweep"]["0.5"]["reps"], 20)
        self.assertEqual(list(later["otherSeeds"]), [f"5:again:{i}" for i in range(1, 11)])
        scenes = {name: film.scene_boundaries() for name, film in self.films.items()}
        self.assertEqual(
            later["otherSeeds"]["5:again:3"],
            n.other_seeds(self.parts, scenes, ("flat", "flat-scene"), 30, ["5:again:3"])[
                "5:again:3"
            ],
        )
        self.assertEqual(sorted(later["otherSeeds"]["5:again:3"]), ["flat", "flat-scene"])

    def test_scene_separation_uses_each_part_s_own_scenes(self):
        extra = self.full["withoutVerdict"]
        self.assertEqual(sorted(extra["sceneSeparation"]), sorted(self.parts))
        # A scene every 20 rows: 5 boundaries in 120 rows, 6 in 140.
        marked = {k: v["marked"] for k, v in extra["sceneSeparation"].items()}
        self.assertLessEqual(marked["part-0"], 5)
        self.assertLessEqual(marked["part-1"], 6)
        self.assertGreater(marked["part-0"] + marked["part-1"], 0)
        self.assertIsNotNone(extra["splitHalf"])
        self.assertEqual(extra["splitHalfFree"]["usable"], 30)

    def test_an_unmeasurable_dataset_gets_nothing_else(self):
        thin = self.thin()
        out = run_nesting.analysis(self.films, thin, Args, True)
        self.assertFalse(out["result"]["measured"])
        self.assertEqual(out["reading"]["outcome"], "not measurable")
        self.assertNotIn("controls", out)
        self.assertNotIn("withoutVerdict", out)
        self.assertEqual(out["description"]["total"], 24)

    def test_headline_prints_both_kinds(self):
        thin = self.thin()
        results = {
            "analyses": {
                "one": self.full,
                "two": run_nesting.analysis(self.films, thin, Args, True),
            }
        }
        text = run_nesting.headline(results)
        self.assertIn("control tree", text)
        self.assertIn("not measurable", text)
        self.assertIn("flat-scene", text)
        self.assertIn("shared tree at noise 0.7", text)
        self.assertIn("seed 5:again:10: flat N1", text)
        self.assertIn("noise 0.5 moves 0.", text)


if __name__ == "__main__":
    unittest.main()
