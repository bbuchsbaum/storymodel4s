"""Invented examples for onset mapping, replay, duration selection and reviewer blinding."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import onset_experiment as a  # noqa: E402
import tuning_analysis as ta  # noqa: E402
import review_pilot as pilot  # noqa: E402


class Onset(unittest.TestCase):
    def test_path_can_revisit_but_must_start_at_opening_and_quote_this_unit(self):
        unit = SimpleNamespace(text="alpha beta gamma")
        row = dict(
            path=[4, 8, 4],
            opening="alpha beta",
            narrative=4,
            referent=8,
            alts=[[4, 1]],
            conf=0.7,
            rows=[28],
        )
        self.assertTrue(a.valid(row, unit))
        for change in [
            dict(path=[8, 4]),
            dict(opening="alpha gamma"),
            dict(path=[4, True]),
            dict(alts=[[4, 0.6], [5, 0.6]]),
            dict(conf=float("nan")),
            dict(rows=[0]),
        ]:
            self.assertFalse(a.valid(row | change, unit))

    def test_duplicate_reply_reasks_only_affected_unit(self):
        with patch.object(
            a,
            "request",
            side_effect=[
                ([{"u": 0}, {"u": 0}, {"u": 1, "answer": "first"}], "1"),
                ([{"u": 0}, {"u": 1, "answer": "second"}], "2"),
            ],
        ) as ask:
            answers, keys = a.resolve(
                {0: None, 1: None}, "prompt", "system", False, lambda *_: True
            )
            self.assertEqual(answers[1]["answer"], "first")
            self.assertIn("numbers: [0]", ask.call_args.args[0])
            self.assertEqual(keys, ["1", "2"])

    def test_no_live_driver_on_offline_miss(self):
        with tempfile.TemporaryDirectory() as d, patch.object(
            a.llm, "CACHE", Path(d)
        ), patch.object(a.llm, "call") as call:
            with self.assertRaisesRegex(RuntimeError, "cache miss"):
                a.request("p", "s", False)
            call.assert_not_called()

    def test_timing_selects_whole_answer_at_threshold_and_refuses_misalignment(self):
        old = dict(
            participant="p",
            units=[dict(index=i, id=str(i), narrative=3, conf=0.5) for i in range(2)],
            missing=[],
        )
        new = dict(
            old,
            units=[dict(u, narrative=1, conf=0.8, path=[1, 3]) for u in old["units"]],
        )
        spans = {0: (1, 20.99), 1: (10, 30)}
        rows = ta.combine(old, new, spans)["units"]
        self.assertEqual(
            [(r["narrative"], r["conf"]) for r in rows], [(3, 0.5), (1, 0.8)]
        )
        new["units"][1]["id"] = "other"
        with self.assertRaisesRegex(ValueError, "unaligned"):
            ta.combine(old, new, spans)

    def test_left_out_person_cannot_select_threshold(self):
        def row(hit):
            return {"flags": {"exact": hit}}

        base = {("one", 0): row(False), ("two", 0): row(True)}
        proposal = {("one", 0): row(True), ("two", 0): row(False)}
        seconds = {("one", 0): 12, ("two", 0): 6}
        self.assertEqual(ta.select_threshold(base, proposal, seconds, "two"), 10)
        self.assertEqual(ta.select_threshold(base, proposal, seconds, "one"), 30)

    def test_pilot_has_no_answer_key_and_escapes_script_end_tags(self):
        people = {"NN03_x": [SimpleNamespace(text="</script>")] * 2}
        base = {
            ("NN03", i): dict(
                position=i,
                predicted=[30],
                exact_targets=[30 + i],
                flags={"exact": i == 0},
            )
            for i in range(2)
        }
        packet, key = pilot.sample(base, people, {30: "a", 31: "b", 33: "c"})
        self.assertEqual(len(key["items"]), 2)
        self.assertNotIn("gold", json.dumps(packet))
        self.assertNotIn("NN03", json.dumps(packet))
        self.assertEqual(pilot.page(packet).count("</script>"), 1)
        self.assertTrue(all(len(set(r["choices"])) == 2 for r in packet["items"]))
