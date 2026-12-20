"""Synthetic, text-free labels and cue controls for the one-film source projection."""

from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import tempfile
import unittest

import filmfestival as ff


class FilmFestivalTest(unittest.TestCase):
    def test_replay_has_one_coordinate_list_per_segment_and_no_other_fields(self):
        raw = ff.checked(ff.PROPOSALS, ff.PROPOSALS_SHA)
        rows = ff.proposals(raw)
        self.assertEqual(len(rows), 104)
        self.assertEqual(rows[117], [])
        for invalid in (
            raw + raw.splitlines()[1] + b"\n",
            raw[: raw.rindex(b"220\t")],
            raw.replace(b"participants", b"authority"),
            raw.replace(b"0:28", b"0"),
            raw.replace(b"0:28", b"-1:28"),
        ):
            with self.assertRaises(ValueError):
                ff.proposals(invalid)

    def test_hash_pin_refuses_changed_source(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "fixture.tsv"
            path.write_bytes(b"a")
            self.assertEqual(ff.checked(path, ff.digest(b"a")), b"a")
            path.write_bytes(b"b")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                ff.checked(path, ff.digest(b"a"))

    def test_qualified_mentions_do_not_collapse_two_people_or_promote_a_role(self):
        cell = "The original man / the new man / the man / delivery woman"
        offsets = [cell.index(k) for k in ["The original", "the new", "the man", "delivery"]]
        tags, receipts = ff.resolve(cell, [("participants", i, None) for i in offsets])
        self.assertEqual(
            tags["participants"], ["the original man", "the new man", "man", "delivery woman"]
        )
        self.assertEqual(
            [p["label"] for p in receipts if p["label"] in ff.DESIGNATIONS],
            ["the original man", "the new man"],
        )
        self.assertEqual(
            [cell[p["start"] : p["end"]] for p in receipts],
            ["The original man", "the new man", "the man", "delivery woman"],
        )

    def test_quote_interior_bad_coordinate_and_repeated_role_have_receipts(self):
        cell = 'A man / "the woman" / a man'
        tags, receipts = ff.resolve(
            cell,
            [
                ("participants", i, None)
                for i in [0, cell.index("the"), 2, 500, cell.rindex("a man")]
            ],
        )
        self.assertEqual(tags["participants"], ["man"])
        self.assertEqual(
            [p.get("refused") for p in receipts],
            [
                None,
                "unsupported-mention",
                "unsupported-mention",
                "unsupported-mention",
                "repeated-label",
            ],
        )

    def test_speaker_needs_a_local_attribution_not_a_screen_or_an_object(self):
        for cell in (
            'The man / screen says "X"',
            'The man. The woman says "X"',
            'The man / box says "X"',
            'The man / "says X"',
        ):
            tags, receipts = ff.resolve(cell, [("speakers", 0, cell.index("says"))])
            self.assertEqual(tags["speakers"], [])
            self.assertEqual(receipts[0]["refused"], "unsupported-speaker")
        cell = 'The man looks at the woman and says "X"'
        tags, receipts = ff.resolve(
            cell, [("speakers", i, cell.index("says")) for i in [0, cell.index("the woman")]]
        )
        self.assertEqual(tags, {"participants": [], "speakers": ["man"]})
        self.assertEqual(receipts[1]["refused"], "unsupported-speaker")

    def test_offscreen_speech_does_not_assert_a_visible_participant(self):
        cell = 'Customer service: "X"'
        tags, receipts = ff.resolve(
            cell, [("participants", 0, None), ("speakers", 0, cell.index(":"))]
        )
        self.assertEqual(tags, {"participants": [], "speakers": ["customer service"]})
        self.assertEqual(receipts[0]["refused"], "speech-only")
        self.assertEqual(receipts[1]["cueEnd"], cell.index(":") + 1)

    def test_no_other_clock_regression_or_missing_end_is_quarantined(self):
        def fixture(change, start=None, end=None):
            lines = ["segment\tfilm\tpart_id\tdescription\tstart_s\tend_s"]
            for n in ff.SEGMENTS:
                a, b = n, n + 1
                if n == 219:
                    b = ""
                if n == 220:
                    a = 218
                if n == change:
                    a = a if start is None else start
                    b = b if end is None else end
                lines.append(f"{n}\t4. The Boyfriend\trun-01\tX\t{a}\t{b}")
            return "\n".join(lines).encode()

        self.assertEqual(len(ff.source_rows(fixture(None))), 104)
        for raw in [fixture(150, start=140), fixture(150, end=""), fixture(220, start=220)]:
            with self.assertRaisesRegex(ValueError, "unexpected clock"):
                ff.source_rows(raw)

    def test_clip_clock_and_half_open_overlap_do_not_tune_to_the_tags(self):
        row = dict(startSeconds=534, endSeconds=535, speakers=[{"role": "man"}])
        windows = [(0, Fraction("0.3")), (Fraction("1.3"), 2)]
        missing = ff.dialogue([row], windows, 0)
        self.assertEqual(missing["dialogueRows"], 0)
        self.assertIsNone(missing["shareOfDialogueRowsWithSpeaker"])
        hit = ff.dialogue([row], windows, Fraction(1, 2))
        self.assertEqual(hit["dialogueRowsWithSpeaker"], 1)
        self.assertEqual(hit["dialogueRowsWithCastSpeaker"], 0)

    def test_wrong_clip_origin_and_bad_word_intervals_fail_closed(self):
        t = {
            "dataset": "filmfestival",
            "specimen": ff.FILM,
            "outcome": "complete",
            "source": {"sha256": ff.CLIP_SHA},
            "clock": {
                "origin": "source_media",
                "input_start_seconds": 0,
                "unit": "seconds",
                "input_duration_seconds": 3,
            },
            "words": [
                {"start_seconds": 0, "end_seconds": 1},
                {"start_seconds": 2, "end_seconds": 2},
            ],
        }
        self.assertEqual(ff.intervals(json.dumps(t)), [(0, 1)])
        for key, field, bad in [("clock", "origin", "scan"), ("source", "sha256", "0" * 64)]:
            other = deepcopy(t)
            other[key][field] = bad
            with self.assertRaises(ValueError):
                ff.intervals(json.dumps(other))
        for value in [-1, 4, float("nan")]:
            t["words"][0]["end_seconds"] = value
            with self.assertRaises(ValueError):
                ff.intervals(json.dumps(t))

    def test_record_substitution_is_detected_even_with_the_same_source_hash(self):
        files = {"annotation.tsv": b"x", "labels.json": b"y"}
        annotation = ff.digest(b"x")
        ledger = [
            dict(row=1, participants=["man"], speakers=[], start_s="1", end_s="4", timingGap=None),
            dict(row=2, timingGap="missing-end"),
        ]
        record = dict(
            schemaVersion="source-cast-record/v1",
            film=ff.FILM,
            annotationSha256=annotation,
            labelsSha256=ff.digest(b"y"),
            parts=[dict(part=1, firstRow=1, lastRow=2)],
            columns=dict(participants=ff.HEADER[4], speaking=ff.HEADER[5], action=ff.HEADER[3]),
            rows=[
                dict(
                    row=1,
                    part=1,
                    id=ff.address("source-row", annotation, "1"),
                    startSeconds=1,
                    endSeconds=4,
                    participants=[{"role": "man"}],
                    speakers=[],
                    speakersOutsideParticipants=0,
                    empty=False,
                    action=dict(column=ff.HEADER[3], row=1),
                )
            ],
            refusals=[dict(row=2, reason="invalid-time", column=ff.HEADER[1], entry="")],
            cast=[],
        )
        self.assertEqual(len(ff.audit_record(files, ledger, record)), 1)
        for key, bad in [("refusals", []), ("rows", []), ("cast", [{}]), ("film", "other")]:
            with self.assertRaises(ValueError):
                ff.audit_record(files, ledger, {**record, key: bad})
        record["rows"][0]["speakers"] = [{"role": "man"}]
        with self.assertRaisesRegex(ValueError, "row or refusal"):
            ff.audit_record(files, ledger, record)
