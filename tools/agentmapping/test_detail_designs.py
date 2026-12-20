"""Independent hand controls for the worked design examples."""
from fractions import Fraction as F
import unittest

import detail_designs as ex


class DesignControls(unittest.TestCase):
    def test_one_amount_across_five_seconds_is_not_a_level(self):
        cells = ex.example_intervals([(0, 5, 1, 4)], [(i, i + 1) for i in range(6)])
        self.assertEqual([x["amount"] for x in cells], [F(1, 5)] * 5 + [None])
        self.assertEqual([x["heldLevel"] for x in cells], [F(4)] * 5 + [None])
        self.assertEqual(cells[-1]["coverage"], 0)
        self.assertEqual(sum(x["amount"] for x in cells[:5]), 1)

    def test_overlapping_held_levels_report_union_and_total_time(self):
        row, = ex.example_intervals([(0, 2, 1, 4), (1, 2, 2, 1)], [(0, 4)])
        self.assertEqual(row, dict(heldSeconds=3, amount=3, heldLevel=3, coverage=F(1, 2)))
        with self.assertRaisesRegex(ValueError, "measured intervals"):
            ex.example_intervals([(0, None, 1, 4)], [(0, 5)])
        with self.assertRaisesRegex(ValueError, "invalid bins"):
            ex.example_intervals([(0, 1, 1, 4)], [(0, 2), (1, 2)])

    def test_only_definite_single_has_a_basis_vector(self):
        m = dict(kind="single", rows=[2], alternative=False)
        self.assertEqual(ex.single_vector([m]), {2: 1})
        for rejected in ([dict(m, kind="broad")], [dict(m, kind="joint", rows=[1, 2])],
                         [dict(m, alternative=True)], [m, dict(m, rows=[3])],
                         [dict(m, kind="external-association", rows=[])], []):
            with self.assertRaises(ValueError):
                ex.single_vector(rejected)

    def test_links_are_not_additive_or_finer_grained_estimates(self):
        xs = ["a", "a", "a", "b", "a"]
        self.assertEqual(ex.reduce_links(xs, "distinct-reference-ids"), ["a", "b"])
        with self.assertRaisesRegex(ValueError, "nonadditive"):
            ex.reduce_links(xs, "sum")
        with self.assertRaisesRegex(ValueError, "grain"):
            ex.reduce_links(xs, "distinct-reference-ids", measured="unit", requested="word")

    def test_no_fixture_clock_for_other_accounts(self):
        with self.assertRaisesRegex(ValueError, "synthetic accounts only"):
            ex.example_inputs([({}, {"accountSha256": "x"})])


if __name__ == "__main__":
    unittest.main()
