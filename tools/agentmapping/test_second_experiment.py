"""Synthetic tests of the second reader's scope and decision rules."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import second_experiment as b  # noqa: E402


class Second(unittest.TestCase):
    def test_threshold_and_candidates_use_incumbent_only(self):
        units = [SimpleNamespace(index=i, id=str(i), text="tokens") for i in range(2)]
        doc = dict(
            missing=[],
            units=[
                dict(index=i, id=str(i), narrative=s, alts=[[5, 0.1]], conf=c)
                for i, (s, c) in enumerate([(1, 0.79), (7, 0.80)])
            ],
        )
        selected = list(b.targets(units, doc))
        self.assertEqual([t["u"] for t in selected], [0])
        self.assertEqual(selected[0]["candidates"], [1, 2, 5, 7])

    def test_change_requires_a_candidate_and_its_own_source_row(self):
        target = dict(original=3, candidates=[2, 3])
        row = dict(narrative=2, rows=[15], decision="change", conf=0.9, alts=[[2, 0.9]])
        self.assertTrue(b.valid(row, target, {15: 2}))
        self.assertFalse(b.valid(row, target, {15: 3}))
        self.assertFalse(
            b.valid(dict(row, narrative=4, alts=[[4, 0.9]]), target, {15: 4})
        )

    def test_insufficient_or_missing_preserves_original_ranking_and_scene(self):
        row = dict(narrative=3, conf=0.4, alts=[[3, 0.4]])
        for item in [None, dict(decision="insufficient", narrative=3, conf=0.9)]:
            answer = b.apply_decision(row, item)
            self.assertEqual({k: answer[k] for k in row}, row)
