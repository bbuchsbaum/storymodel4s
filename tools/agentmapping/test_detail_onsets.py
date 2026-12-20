"""Independent controls for word joins, clocks, shared supports and nonadditive links."""
from fractions import Fraction as F
import unittest

import detail_onsets as timing


class PointProjection(unittest.TestCase):
    def setUp(self):
        self.words = [["x", "1", "", "", "0.3"], ["🌟", "3", "", "", "0.2"],
                      ["y", "4", "", "", "1.5"], ["z", "5", "", "", "4.5"]]
        self.row = dict(unit="5", recallText="x 🌟 y", recallOnsetSeconds="1.0",
                        recallLastWordOnsetSeconds="4")
        self.u = dict(u=5, text="x 🌟 y", span=dict(start=10, endExclusive=16),
                      target=["recall-unit", "u"], state="answered",
                      atoms=[dict(start=10, endExclusive=14, target=["detail-atom", "a"],
                                  kind="event"),
                             dict(start=10, endExclusive=14, target=["detail-atom", "b"],
                                  kind="attribute"),
                             dict(start=12, endExclusive=16, target=["detail-atom", "c"],
                                  kind="event")])

    def test_exact_join_uses_utf16_and_preserves_reversed_times(self):
        cells = timing.join(self.words, [self.row], [self.u])
        self.assertEqual(cells, [(F(3, 10), (5, 10, 11)), (F(1, 5), (5, 12, 14)),
                                 (F(3, 2), (5, 15, 16)), (F(9, 2), None)])
        report = timing.project(cells, [self.u], 3, "units")
        self.assertEqual(report["outside"], 1)
        self.assertEqual([b["links"] for b in report["bins"]], [["u"], ["u"], []])
        self.assertIsNone(report["bins"][2]["labels"])
        self.assertEqual(report["bins"][2]["absence"], "NoSample")

    def test_same_span_claims_share_one_support_and_keep_ids(self):
        cells = timing.join(self.words, [self.row], [self.u])
        a, b, _ = timing.project(cells, [self.u], 3, "atoms")["bins"]
        self.assertEqual(a["links"], ["a", "b", "c"])
        self.assertEqual(a["sampledSupports"], 2)
        self.assertEqual(a["labels"], ["attribute", "event"])
        self.assertEqual(b["links"], ["c"])

    def test_ambiguous_or_different_unit_cannot_steal_an_onset(self):
        for words, rows, unit in ((self.words * 2, [self.row], self.u),
                                  (self.words, [dict(self.row, unit=6)], self.u),
                                  (self.words, [dict(self.row, recallLastWordOnsetSeconds="3")],
                                   self.u),
                                  (self.words, [self.row], dict(self.u, text="x y")),
                                  (self.words, [self.row] * 2, self.u)):
            with self.assertRaises(ValueError):
                timing.join(words, rows, [unit])

    def test_outside_missing_uncovered_and_wordless_do_not_become_no_speech(self):
        cells = [(None, (5, 10, 11)), (F(-1), (5, 12, 14)), (F(0), None),
                 (F(1), (5, 17, 18))]
        out = timing.project(cells, [self.u], 1, "atoms")
        self.assertEqual((out["outside"], out["missing"]), (1, 1))
        self.assertEqual(out["unsampled"], ["a", "b", "c"])
        self.assertEqual(out["bins"][0]["absence"], "UncoveredOnly")
        self.assertEqual(out["bins"][0]["unassigned"], 1)
        self.assertEqual(out["bins"][0]["uncoveredMember"], 1)
        empty = timing.project([], [self.u], 1, "atoms")
        self.assertEqual(empty["wordless"], ["a", "b", "c"])
        self.assertEqual(empty["unsampled"], [])

    def test_foreign_session_cannot_borrow_a_release(self):
        prov = dict(participant="visitor", session="other", segmentation={"artifactSha256": "0"*64})
        with self.assertRaisesRegex(ValueError, "unverified recording"):
            timing.check_session({"study": {"provenance": prov}})

    def test_no_unestablished_clock_or_float_rounding(self):
        raw = (timing.TIMING / "job.json").read_bytes()
        self.assertEqual(timing.validate_job(raw)["run"]["sample_count"], 716)
        with self.assertRaisesRegex(ValueError, "unestablished clock"):
            timing.validate_job(raw.replace(b"716", b"717"))
        with self.assertRaisesRegex(ValueError, "exact onset"):
            timing.project([(1.5, (5, 10, 11))], [self.u], 1, "units")


if __name__ == "__main__":
    unittest.main()
