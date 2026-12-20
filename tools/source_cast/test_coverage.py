"""Tests for tools/source_cast/coverage.py on an invented record and invented word timings.

Run from the repository root: bash tools/ci/python-tool-tests.sh tools/source_cast
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import coverage  # noqa: E402


def row(n, part, start, end, participants=(), speakers=(), empty=False):
    return {
        "row": n,
        "part": part,
        "startSeconds": start,
        "endSeconds": end,
        "participants": list(participants),
        "speakers": list(speakers),
        "empty": empty,
    }


CAST = {"cast": "cast:aaaaaaaaaaaa"}
ROLE = {"role": "Night Porter"}

# Part 1: row 1 speaks over words, row 2 is silent and empty, row 3 has a speaker but no words.
# Part 2 restarts its clock: row 4 speaks at 0-2 s, where part 1 has no word at all.
RECORD = {
    "schemaVersion": "source-cast-record/v1",
    "annotationSha256": "0" * 64,
    "rows": [
        row(1, 1, 0, 4, [CAST], [CAST]),
        row(2, 1, 4, 8, [], [], empty=True),
        row(3, 1, 8, 10, [ROLE], [ROLE]),
        row(4, 2, 0, 2, [CAST], [CAST]),
        row(5, 2, 2, 6, [ROLE]),
    ],
}
WORDS = {1: [(0.5, 1.0), (1.2, 1.8)], 2: [(0.2, 1.2), (3.0, 3.5)]}


class CoverageTest(unittest.TestCase):
    def test_participant_shares_and_empty_rows(self):
        c = coverage.coverage(RECORD, WORDS)
        self.assertEqual(c["rowsWithCastParticipant"], 2)
        self.assertEqual(c["shareWithCastParticipant"], 0.4)
        self.assertEqual(c["rowsWithAnyParticipant"], 4)
        self.assertEqual(c["emptyRows"], 1)

    def test_dialogue_rows_use_each_parts_own_clock(self):
        c = coverage.coverage(RECORD, WORDS)
        # Rows 1 and 4 overlap words on their own part; row 5 overlaps part 2's word at 3.0 s.
        # Were part 2 read on part 1's clock, row 5 (2-6 s) would see no word and row 4 still one.
        self.assertEqual(c["dialogueRows"], 3)
        self.assertEqual(c["dialogueRowsWithSpeaker"], 2)
        self.assertEqual(c["shareOfDialogueRowsWithSpeaker"], 0.6667)
        self.assertEqual(c["rowsWithSpeakerNoAsrWord"], 1)

    def test_one_clock_for_both_parts_gives_a_different_answer(self):
        # The control: the same words all on part 1's clock change the dialogue count.
        merged = {1: WORDS[1], 2: WORDS[1]}
        self.assertEqual(coverage.coverage(RECORD, merged)["dialogueRows"], 2)

    def test_overlap_is_half_open_and_an_instant_needs_a_containing_word(self):
        self.assertFalse(coverage.overlaps(1.0, 1.5, [(0.5, 1.0)]))
        self.assertTrue(coverage.overlaps(0.9, 1.5, [(0.5, 1.0)]))
        self.assertTrue(coverage.overlaps(0.7, 0.7, [(0.5, 1.0)]))
        self.assertFalse(coverage.overlaps(1.0, 1.0, [(0.5, 1.0)]))

    def test_alignment_scan_finds_a_planted_offset(self):
        # Speaker rows (0.3 s long) sit 2 s before their words; only +2 s makes them overlap.
        rows = [row(i, 1, 10 * i, 10 * i + 0.3, [CAST], [CAST] if i % 2 else []) for i in range(10)]
        words = [(10 * i + 2.1, 10 * i + 2.4) for i in range(10) if i % 2]
        record = {
            "schemaVersion": "source-cast-record/v1",
            "annotationSha256": "0" * 64,
            "rows": rows,
        }
        part = coverage.coverage(record, {1: words})["clockAlignment"]["1"]
        self.assertEqual(part["bestOffsetSeconds"], 2.0)
        self.assertEqual(part["bestAgreement"], 1.0)
        self.assertEqual(part["atZero"]["agreement"], 0.5)

    def test_missing_part_and_wrong_schema_are_refused(self):
        with self.assertRaises(ValueError):
            coverage.coverage(RECORD, {1: WORDS[1]})
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.json")
            with open(p, "w") as f:
                json.dump({"schemaVersion": "other"}, f)
            with self.assertRaises(ValueError):
                coverage.load_record(p)

    def test_cli_output_is_deterministic_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as d:
            rec = os.path.join(d, "record.json")
            with open(rec, "w") as f:
                json.dump(RECORD, f)
            args = ["--record", rec]
            for part, ws in WORDS.items():
                path = os.path.join(d, f"w{part}.tsv")
                with open(path, "w") as f:
                    f.write("index\ttext\tstart_seconds\tend_seconds\n")
                    for i, (s, e) in enumerate(ws):
                        f.write(f"{i}\tw\t{s}\t{e}\n")
                args += ["--words", f"{part}={path}"]
            a, b = os.path.join(d, "a.json"), os.path.join(d, "b.json")
            self.assertEqual(coverage.main(args + ["--out", a]), 0)
            self.assertEqual(coverage.main(args + ["--out", b]), 0)
            with open(a, "rb") as fa, open(b, "rb") as fb:
                self.assertEqual(fa.read(), fb.read())
            with self.assertRaises(FileExistsError):
                coverage.main(args + ["--out", a])


if __name__ == "__main__":
    unittest.main()
