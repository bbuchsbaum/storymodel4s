"""Tests for musz_reading.py (the Musz and Chen second reading of the Sherlock recalls).

Every input is invented: a ten-segment, three-scene annotation, a tiny utterance sheet written
as a minimal xlsx, and a two-participant cohort. No recall or annotation text exists in them.

Run from the repository root: python3 tools/agentmapping/test_musz_reading.py
"""

import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import accuracy  # noqa: E402
import musz_reading as mr  # noqa: E402

# (segment, scene label or None, start seconds): scenes 1 (1-3), 2 (4-6), 3 (7-10); the start
# time restarts at segment 7, the second run.
SEGMENTS = [
    (1, 1, 0.0),
    (2, None, 5.0),
    (3, None, 10.0),
    (4, 2, 15.0),
    (5, None, 20.0),
    (6, None, 25.0),
    (7, 3, 0.0),
    (8, None, 5.0),
    (9, None, 10.0),
    (10, None, 15.0),
]
TABLE = [None, 1, 1, 1, 2, 2, 2, 3, 3, 3, 3]


def utt(order, rstart, rend, segments=None, kind="precise"):
    return {
        "order": order,
        "rstart": rstart,
        "rend": rend,
        "segments": segments,
        "type": kind,
    }


def record(gold, mapper, musz, scenes=(), participant="NN03", **extra):
    base = {
        "participant": participant,
        "gold": gold,
        "mapper": mapper,
        "musz_opening": musz,
        "musz_alternatives": [] if musz is None else [musz],
        "musz_scenes": list(scenes),
        "musz_source": None if musz is None else "onset-utterance",
        "onset_ambiguous": False,
        "gold_span": [gold],
        "boundary_distance": 10.0,
        "join": "clean",
    }
    base.update(extra)
    return base


class SegmentToScene(unittest.TestCase):
    def test_each_segment_takes_the_last_scene_started_at_or_before_it(self):
        table, check = mr.scene_of_segment(SEGMENTS)
        self.assertEqual(table, TABLE)
        self.assertIsNone(check)

    def test_the_watch_check_compares_within_each_run(self):
        # Scene 3's watch onset is 1.5 s into the second run; the annotation says 0 s.
        watch = [(1, 1, 0.0), (2, 1, 15.0), (3, 2, 1.5)]
        _, check = mr.scene_of_segment(SEGMENTS, watch)
        self.assertEqual(
            check,
            {"scenes": 3, "exact": 2, "max_abs_seconds": 1.5, "tolerance_seconds": 3.0},
        )

    def test_a_watch_onset_beyond_the_tolerance_or_in_another_run_refuses(self):
        with self.assertRaisesRegex(mr.MuszError, "scene 2 does not start near"):
            mr.scene_of_segment(SEGMENTS, [(1, 1, 0.0), (2, 1, 19.0), (3, 2, 0.0)])
        with self.assertRaisesRegex(mr.MuszError, "scene 3 does not start near"):
            mr.scene_of_segment(SEGMENTS, [(1, 1, 0.0), (2, 1, 15.0), (3, 1, 0.0)])

    def test_scenes_out_of_order_or_missing_refuse(self):
        swapped = [(s, {1: 1, 4: 3, 7: 2}.get(s), t) for s, _, t in SEGMENTS]
        with self.assertRaisesRegex(mr.MuszError, "run in order"):
            mr.scene_of_segment(swapped)
        gap = [(s, {1: 1, 7: 3}.get(s), t) for s, _, t in SEGMENTS]
        with self.assertRaisesRegex(mr.MuszError, "not 1..K"):
            mr.scene_of_segment(gap)
        late = [(s, {2: 1, 4: 2, 7: 3}.get(s), t) for s, _, t in SEGMENTS]
        with self.assertRaisesRegex(mr.MuszError, "start at segment 1"):
            mr.scene_of_segment(late)

    def test_a_segment_range_gives_its_start_scene_and_every_scene_it_crosses(self):
        self.assertEqual(mr.segments_to_scenes((3, 8), TABLE), (1, [1, 2, 3]))
        self.assertEqual(mr.segments_to_scenes((5, 5), TABLE), (2, [2]))
        # A reversed range keeps its stated start scene and is read low to high.
        self.assertEqual(mr.segments_to_scenes((8, 3), TABLE), (3, [1, 2, 3]))
        with self.assertRaisesRegex(mr.MuszError, "outside 1..10"):
            mr.segments_to_scenes((9, 11), TABLE)


class Join(unittest.TestCase):
    UTTERANCES = [
        utt(1, 0.0, 10.0, (1, 2)),
        utt(2, 10.0, 20.0, None, "commentary"),
        utt(3, 20.0, 30.0, (5, 8)),
        utt(4, 30.0, 40.0, (9, 9)),
    ]

    def joined(self, units):
        return mr.join(units, self.UTTERANCES)

    def test_a_unit_overlapping_two_utterances_keeps_both(self):
        by_unit, _ = self.joined([(0, 5.0, 14.0)])
        self.assertEqual([u["order"] for u in by_unit[0]["overlap"]], [1, 2])
        self.assertEqual(by_unit[0]["onset"]["order"], 1)
        self.assertFalse(by_unit[0]["onset_ambiguous"])

    def test_an_utterance_covering_two_units_lists_both(self):
        _, by_utt = self.joined([(0, 21.0, 23.0), (1, 25.0, 27.0)])
        self.assertEqual(by_utt, {3: [0, 1]})

    def test_utterance_end_is_open_so_a_shared_edge_is_not_an_overlap(self):
        by_unit, _ = self.joined([(0, 10.0, 12.0)])
        self.assertEqual([u["order"] for u in by_unit[0]["overlap"]], [2])

    def test_an_onset_near_an_utterance_edge_is_ambiguous_and_keeps_the_neighbour(self):
        by_unit, _ = self.joined([(0, 29.6, 33.0)])
        j = by_unit[0]
        self.assertTrue(j["onset_ambiguous"])
        self.assertEqual(j["onset"]["order"], 3)
        self.assertEqual([u["order"] for u in j["neighbours"]], [4])
        r = mr.reading(j, TABLE)
        self.assertEqual(r["opening"], 2)
        self.assertEqual(r["alternatives"], [2, 3])

    def test_a_unit_outside_every_utterance_has_no_join(self):
        by_unit, by_utt = self.joined([(0, 50.0, 55.0)])
        self.assertEqual(by_unit[0]["overlap"], [])
        self.assertIsNone(by_unit[0]["onset"])
        self.assertEqual(mr.reading(by_unit[0], TABLE)["opening"], None)
        self.assertEqual(by_utt, {})

    def test_an_uncoded_onset_utterance_takes_the_next_coded_one_and_says_so(self):
        by_unit, _ = self.joined([(0, 12.0, 25.0)])
        r = mr.reading(by_unit[0], TABLE)
        self.assertEqual(r["source"], "later-utterance")
        self.assertEqual(r["opening"], 2)
        self.assertEqual(r["scenes"], [2, 3])

    def test_the_musz_set_is_the_union_over_coded_overlapping_utterances(self):
        by_unit, _ = self.joined([(0, 1.0, 35.0)])
        r = mr.reading(by_unit[0], TABLE)
        self.assertEqual(
            (r["opening"], r["source"], r["scenes"]), (1, "onset-utterance", [1, 2, 3])
        )


class Tally(unittest.TestCase):
    def test_side_with_names_where_the_musz_opening_stands(self):
        self.assertEqual(mr.side_with(5, 6, 6), "mapper")
        self.assertEqual(mr.side_with(5, 6, 5), "gold")
        self.assertEqual(mr.side_with(5, 6, 7), "neither")
        self.assertEqual(mr.side_with(5, 6, None), "no-reading")
        # A mapper without a scene can never be sided with.
        self.assertEqual(mr.side_with(5, None, 7), "neither")

    def test_side_with_set(self):
        self.assertEqual(mr.side_with_set(5, 6, {5, 6}), "both")
        self.assertEqual(mr.side_with_set(5, 6, {6}), "mapper")
        self.assertEqual(mr.side_with_set(5, 6, {5}), "gold")
        self.assertEqual(mr.side_with_set(5, 6, {7}), "neither")
        self.assertEqual(mr.side_with_set(5, 6, set()), "no-reading")

    def test_the_three_way_tally_counts_each_case_once(self):
        records = [
            record(1, 1, 1, [1]),  # all agree
            record(2, 2, 3, [3]),  # mapper right, Musz differs
            record(4, 5, 5, [5]),  # mapper error, Musz sides with the mapper
            record(4, 5, 4, [4, 5]),  # mapper error, Musz sides with gold; set has both
            record(4, 5, 6, [6]),  # mapper error, neither
            record(4, None, None),  # mapper gave no scene, no Musz reading
        ]
        t = mr.tally(records)
        self.assertEqual(
            t,
            {
                "correct_musz_eq_gold": 1,
                "correct_musz_reading": 2,
                "error_musz_gold": 1,
                "error_musz_mapper": 1,
                "error_musz_neither": 1,
                "error_musz_no-reading": 1,
                "error_set_both": 1,
                "error_set_mapper": 1,
                "error_set_neither": 1,
                "error_set_no-reading": 1,
                "gold_in_musz_alternatives": 2,
                "gold_in_musz_set": 2,
                "mapper_correct": 2,
                "mapper_errors": 4,
                "mapper_in_musz_set": 3,
                "musz_eq_gold": 2,
                "musz_eq_mapper": 2,
                "musz_reading": 5,
                "units": 6,
            },
        )

    def test_subsets_select_by_cluster_boundary_and_span_and_split_by_participant(self):
        records = [
            record(31, 30, 30, participant="NN03", boundary_distance=1.0),
            record(12, 33, 12, participant="NN06", boundary_distance=25.0),
            record(
                8, 8, 8, participant="NN06", gold_span=[8, 9], boundary_distance=10.0
            ),
        ]
        out = mr.tables(records)
        self.assertEqual(out["cluster_30_31_33"]["pooled"]["units"], 2)
        self.assertEqual(out["cluster_30_31_33"]["NN03"]["error_musz_mapper"], 1)
        self.assertEqual(out["cluster_30_31_33"]["NN06"]["error_musz_gold"], 1)
        self.assertEqual(out["boundary_near_le_1.5s"]["pooled"]["units"], 1)
        self.assertEqual(out["boundary_far_gt_20s"]["pooled"]["units"], 1)
        self.assertEqual(out["multi_scene_gold_span"]["pooled"]["units"], 1)
        self.assertEqual(out["multi_scene_gold_span"]["NN03"]["units"], 0)
        self.assertEqual(
            mr.error_triples(records),
            [
                {"gold": 12, "mapper": 33, "musz": 12, "units": 1},
                {"gold": 31, "mapper": 30, "musz": 30, "units": 1},
            ],
        )

    def test_the_clock_check_reports_end_offsets_and_edge_distances(self):
        c = mr.clock_check([0.0, 10.5, 20.0, 31.0], Join.UTTERANCES)
        self.assertEqual(
            c,
            {
                "first_onset_minus_first_rstart": 0.0,
                "last_onset_minus_last_rend": -9.0,
                "median_onset_to_edge_first_half": 0.25,
                "median_onset_to_edge_second_half": 0.5,
            },
        )


# --- the command, on an invented cohort -------------------------------------------------------

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
HEADER = [
    "spreadsheet order",
    "subject",
    "subject order",
    "movie start segment",
    "movie end segment",
    "utterance",
    "recall type",
    "rstart",
    "rend",
]


def write_xlsx(path, rows):
    """A minimal one-sheet xlsx; str cells become shared strings, numbers stay numbers."""
    strings, xml_rows = [], []
    for r, row in enumerate([HEADER] + rows, start=1):
        cells = []
        for c, value in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if value is None:
                continue
            if isinstance(value, str):
                strings.append(value)
                cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
            else:
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
        xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    shared = "".join(f"<si><t>{s}</t></si>" for s in strings)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{NS}">{shared}</sst>')
        z.writestr(
            "xl/worksheets/sheet1.xml",
            f'<worksheet xmlns="{NS}"><sheetData>{"".join(xml_rows)}</sheetData></worksheet>',
        )


class Command(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        split = accuracy.draw_split("t", ["NN03", "NN04"], [])
        self.tuning, self.checking = split["tuning"][0], split["checking"][0]
        self.names = {p: f"{p}_AAA_000001_final" for p in ("NN03", "NN04")}
        cohort = {
            "schema": accuracy.COHORT_SCHEMA,
            "dataset": "sherlock",
            "name": "test",
            "participants": ["NN03", "NN04"],
            "unscored": {},
            "sessions": {"NN03": ["recall"], "NN04": ["recall"]},
            "split": {"rule": accuracy.SPLIT_RULE, "salt": "t", **split},
        }
        self.cohort = self.write("cohort.json", json.dumps(cohort))
        self.rule = self.write(
            "rule.json",
            json.dumps(
                {
                    "trSeconds": 1.0,
                    "participants": [
                        {"participant": int(p[2:]), "goldSubject": int(p[2:])}
                        for p in ("NN03", "NN04")
                    ],
                }
            ),
        )
        n = int(self.tuning[2:])
        # Gold for the tuning participant only: scene 1 [0,10], 2 [10,20], 3 [20,40].
        self.gold = self.write(
            "gold.csv",
            f"Subject,Scene,Onset,Offset\n{n},1,0,10\n{n},2,10,20\n{n},3,20,40\n",
        )
        units = [(0, 1, 1.0, 5.0), (1, 2, 12.0, 14.0), (2, 3, 21.0, 27.0)]
        support = [
            {
                "participant": self.names[self.tuning],
                "id": f"story:abc123:u{pos}",
                "goldScene": g,
                "exclusion": None,
            }
            for pos, g, _, _ in units
        ]
        self.support = self.write(
            "support.json", json.dumps({"partition": "development", "rows": support})
        )
        spans = self.root / "spans"
        spans.mkdir()
        (spans / f"recall-map-{self.names[self.tuning]}.tsv").write_text(
            "unit\trecallOnsetSeconds\trecallLastWordOnsetSeconds\n"
            + "".join(f"{pos}\t{lo}\t{hi}\n" for pos, _, lo, hi in units),
            encoding="utf-8",
        )
        self.spans = str(spans)
        run = self.root / "run"
        run.mkdir()
        doc = {
            "participant": self.names[self.tuning],
            "missing": [],
            "units": [
                {"index": 0, "narrative": 1},
                {"index": 1, "narrative": 3},
                {"index": 2, "narrative": 3},
            ],
        }
        (run / f"{self.names[self.tuning]}.json").write_text(json.dumps(doc), "utf-8")
        # The checking participant's file is not JSON: opening it would refuse the run.
        (run / f"{self.names[self.checking]}.json").write_text("{", "utf-8")
        self.run_dir = str(run)
        self.segments = self.write(
            "segments.tsv",
            "Segment Number\tStart Time (s) \tScene Segments\n"
            + "".join(
                f"{s}\t{t}\t{'' if lab is None else f'{lab}. x'}\n"
                for s, lab, t in SEGMENTS
            ),
        )
        self.watch = self.write(
            "watch.csv",
            "Scan,Scene,Onset,Offset\nPart1,1,1,10\nPart1,2,11,20\nPart2,1,1,9\n",
        )
        s_t, s_c = f"S{int(self.tuning[2:])}", f"S{int(self.checking[2:])}"
        self.musz = str(self.root / "musz.xlsx")
        write_xlsx(
            self.musz,
            [
                # The checking subject's rows carry cells that would refuse if they were parsed.
                [1, s_c, "bad", 1, 2, "u", "precise", "bad", "bad"],
                [2, s_t, 1, 1, 2, "u", "Precise", 0, 10],
                [3, s_t, 2, 5, 6, "u", "precise", 10, 20],
                [4, s_t, 3, None, None, "u", "Commentary", 20, 22],
                [5, s_t, 4, 8, 9, "u", "precise", 22, 40],
            ],
        )

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def argv(self, output):
        return [
            "--cohort", self.cohort, "--musz", self.musz, "--segments", self.segments,
            "--watch", self.watch, "--support", self.support, "--gold", self.gold,
            "--spans", self.spans, "--rule", self.rule, "--output", output, self.run_dir,
        ]  # fmt: skip

    def test_the_command_reads_the_tuning_side_only_and_tallies_three_ways(self):
        output = str(self.root / "report.json")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = mr.main(self.argv(output))
        self.assertEqual(status, 0)
        report = json.loads(pathlib.Path(output).read_text("utf-8"))
        self.assertEqual(report["participants"], [self.tuning])
        self.assertEqual(report["run"]["outside_cohort"], [self.checking])
        pooled = report["tables"]["all"]["pooled"]
        # Unit 1: gold 2, mapper 3, Musz 2 (sides with gold). Unit 2: onset 21 lies in an
        # uncoded commentary, so the reading comes from the next utterance (scene 3).
        self.assertEqual(pooled["mapper_errors"], 1)
        self.assertEqual(pooled["error_musz_gold"], 1)
        self.assertEqual(pooled["musz_eq_gold"], 3)
        self.assertEqual(
            report["coverage"]["pooled"]["opening_from_later-utterance"], 1
        )
        self.assertEqual(report["utterances"][self.tuning]["types"]["precise"], 3)
        self.assertEqual(report["rules"]["scene_first_segments"], [1, 4, 7])
        self.assertIn("all", out.getvalue())

    def test_an_existing_output_refuses(self):
        output = self.write("exists.json", "{}")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(mr.main(self.argv(output)), 2)
        self.assertIn("output exists", err.getvalue())


if __name__ == "__main__":
    unittest.main()
