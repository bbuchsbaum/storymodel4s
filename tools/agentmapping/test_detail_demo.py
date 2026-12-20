"""Synthetic controls for the one-session demonstration boundary."""
import unittest
import detail_demo as demo


def entry(who, session="a"):
    return {"participant": who, "session": session}


class SelectionTests(unittest.TestCase):
    def test_tuning_pair_before_outcomes(self):
        kept = entry("NN18_example")
        rows = [entry("NN02_example"), entry("NN19_x"), kept, entry("NN17_x", "b")]
        self.assertIs(demo.select("sherlock", rows, {"NN18": ["a"], "NN19": ["a"],
                                                   "NN17": ["a"]}), kept)

    def test_disallowed_only(self):
        with self.assertRaisesRegex(ValueError, "no eligible"):
            demo.select("filmfestival", [entry("p")], {"q": ["a"]})

    def test_different_files_for_same_pair(self):
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            demo.select("sherlock", [entry("NN18_a"), entry("NN18_b")], {"NN18": ["a"]})

    def test_other_session_cannot_pass_participant_filter(self):
        with self.assertRaisesRegex(ValueError, "more than one"):
            demo.select("filmfestival", [entry("p"), entry("p", "b")], {"p": ["a"]})
