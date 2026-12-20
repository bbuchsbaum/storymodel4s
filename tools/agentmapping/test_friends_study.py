"""Synthetic contracts for the two clocks, coding firewall and sealed-sheet boundary."""
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import friends_study as f


def axes():
    # Invent all onsets except the edit points and the three published discrepancies.
    anchors = [(1, 0), (4, 146), (19, 722), (21, 763), (37, 1571), (39, 1639),
               (44, 2005), (48, 2149), (57, 2519)]
    raw = {}
    for (lo, a), (hi, b) in zip(anchors, anchors[1:]):
        raw.update({n: a + (n - lo) * (b - a) // (hi - lo) for n in range(lo, hi)})
    coarse = [t + {4: 1, 21: 3, 44: 2}.get(i, 0) for i, t in raw.items()
              if i not in (19, 37, 39, 48)]

    def records(values, last):
        rows = [dict(event=i, excelRow=i+1, onset=t, end=end, episode=1, scene=1, broadcast=t)
                for i, (t, end) in enumerate(zip(values, values[1:] + [last]), 1)]
        return rows

    return records(list(raw.values()), 2519), records(coarse, 2515)


class EventScales(unittest.TestCase):
    def test_every_survivor_and_every_gap(self):
        links = f.crosswalk(*axes())
        self.assertEqual([v["rawEvent"] for v in links], list(range(1, 57)))
        expected = [*range(1, 19), None, *range(19, 36), None, 36, None,
                    *range(37, 45), None, *range(45, 53)]
        self.assertEqual([v["canonicalEvent"] for v in links], expected)

    def test_tie_does_not_become_a_match_by_position(self):
        a, b = axes()
        b[2]["onset"] = 145  # Equidistant with 147 at raw event 4.
        a[2].update(onset=145, broadcast=145)
        b[2].update(broadcast=145)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            f.crosswalk(a, b)

    def test_changed_edit_point_refuses_even_when_unmapped(self):
        a, b = axes()
        a[18]["onset"] += 1
        with self.assertRaisesRegex(ValueError, "removed"):
            f.crosswalk(a, b)

    def test_clock_that_would_pass_five_second_join(self):
        a, b = axes()
        b[3]["broadcast"] -= 1
        with self.assertRaisesRegex(ValueError, "broadcast"):
            f.crosswalk(a, b)

    def test_synchronized_but_novel_drift_refuses(self):
        a, b = axes()
        b[3].update(broadcast=148, onset=148)
        with self.assertRaisesRegex(ValueError, "shifted"):
            f.crosswalk(a, b)

    def test_wrong_nearest_and_extra_drop_refuse(self):
        for moved in (147, 100):
            a, b = axes()
            a[4].update(onset=moved, broadcast=moved)
            with self.assertRaisesRegex(ValueError, "correspondence"):
                f.crosswalk(a, b)

    def test_differenced_presentation_clock_survives_episode_reset(self):
        header = ["Episode", "EventModelNum", "Time", "TimeOrig", "SceneNum"]
        rows = [(1, header), (2, [1, 1, 1, 1+9/86400, 1]),
                (3, [2, 2, 1+21/86400, 1, 2]), (4, [2, None, 1+42/86400, None, None])]
        a, b = f.axis(rows, 2)
        self.assertEqual((a["onset"], a["end"], b["onset"], b["end"]), (0, 21, 21, 42))
        self.assertEqual((a["broadcast"], b["broadcast"]), (9, 0))
        with self.assertRaises(ValueError):
            f.axis(rows[:-1], 2)
        rows[-1][1][2] = rows[2][1][2]
        with self.assertRaises(ValueError):
            f.axis(rows, 2)

    def test_clocks_are_never_guessed(self):
        for v in (None, True, 0, 2, "1", 1+0.04/86400, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                f.second(v)


class Recall(unittest.TestCase):
    header = (1, ["SecondsOfRecall", "Transcript", "WhichEvent", "RecallType", "Notes"])

    def test_label_changes_never_split_the_transcript(self):
        table = [self.header, (2, [1, "🔔 one", 1, 1, "sensitive"]),
                 (3, [2.0, "🔔 one", 37, 2, "changed"]), (4, [3, "two", 4, 4, "hidden"])]
        raw, rows = f.transcript(table)
        self.assertEqual(raw, "🔔 one two".encode())
        self.assertEqual(rows[0], dict(firstRow=2, lastRow=3, firstSecond=1, lastSecond=2,
                                       start=0, endExclusive=6))
        self.assertEqual((rows[1]["start"], rows[1]["endExclusive"]), (7, 10))
        table[2][1][2:] = [1, 1, ""]
        self.assertEqual(f.transcript(table), (raw, rows))

    def test_gaps_and_revisits_keep_separate_occurrences(self):
        rows = [(2, [0, "a"]), (4, [1, "a"]), (5, [3, "a"]), (6, [4, None]),
                (7, [5, "a"]), (8, [6, "b"]), (9, [7, "a"])]
        raw, runs = f.transcript([self.header, *rows])
        self.assertEqual(raw, b"a a a a b a")
        self.assertEqual([r["firstRow"] for r in runs], [2, 4, 5, 7, 8, 9])

    def test_refuse_ambiguous_clock_or_text(self):
        for tick, text in [(0, "b"), (None, "b"), (1.1, "c"), (True, "b"), (1, 3)]:
            with self.assertRaises(ValueError):
                f.transcript([self.header, (2, [0, "a"]), (3, [tick, text])])
        with self.assertRaises(ValueError):
            f.transcript([self.header, (2, [0, " "])])

    def test_ambiguous_column_refuses(self):
        with self.assertRaisesRegex(ValueError, "repeated"):
            f.transcript([(1, ["Transcript", "SecondsOfRecall", "Transcript"])])


class Access(unittest.TestCase):
    split = {"development": {"participants": ["z", "a"]}, "test": {"participants": ["held"]},
             "pool": {"participants": ["a", "z", "held"]}}

    def test_sealed_sheet_refused_before_any_workbook_access(self):
        with patch.object(f.friends_guard, "load_split", return_value=self.split), \
                patch.object(f.friends_guard.ss, "load_split", return_value=self.split), \
                patch.object(f, "admitted") as read:
            with self.assertRaisesRegex(f.friends_guard.GuardRefusal, "sealed"):
                f.adapt(Path("unused"), "held")
            read.assert_not_called()

    def test_default_passes_exactly_one_id_to_the_guard(self):
        with patch.object(f.friends_guard, "load_split", return_value=self.split), \
                patch.object(f.friends_guard, "require_readable") as check:
            self.assertEqual(f.selected(), "a")
            check.assert_called_once_with(["a"])

    def test_outside_or_existing_output_refused_before_adaptation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(f, "adapt") as adapt:
            root = Path(tmp) / "data"
            root.mkdir()
            (root / "existing").mkdir()
            (root / "redirect").symlink_to(Path(tmp))
            for out in (root, root / "existing", root / "redirect/out", Path(tmp) / "out"):
                with self.assertRaises(ValueError):
                    f.prepare(root, out)
            adapt.assert_not_called()

    def test_reader_opens_only_the_two_storyboards_and_the_authorized_sheet(self):
        fine, coarse = axes()
        columns = ["Episode", "EventModelNum", "Time", "TimeOrig", "SceneNum",
                   "Explanation", "Place", *(f"Character{i}" for i in range(1, 8))]
        seen = []

        def worksheet(book, name, *, indexed):
            seen.append((book.getvalue(), name, indexed))
            if book.getvalue() == b"recall":
                return [(1, ["SecondsOfRecall", "Transcript"]), (2, [1, "test"])]
            rows = [(1, columns)]
            events = fine if name == f.FINE else coarse
            for event in events:
                i = event["event"]
                n = i - sum(k <= i for k in (19, 37, 39, 48)) if name == f.FINE else i
                clock = 1 + event["onset"] / 86400
                people = [f"slot-{i}-{j}" for j in range(1, 8)]
                rows.append((i + 1, [1, i, clock, clock, min(n, 30), "row", "here", *people]))
            rows.append((len(events) + 2,
                         [2, None, 1 + events[-1]["end"] / 86400, *([None] * 11)]))
            return rows

        books = {f.BOARD: b"story", f.friends_guard.WORKBOOK: b"recall"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "friends").mkdir()
            for name, raw in books.items():
                (root / "friends" / name).write_bytes(raw)
            manifest = root / "inventory.json"
            manifest.write_bytes(f.document(dict(artifacts=[
                dict(path=name, sha256=f.sha(raw)) for name, raw in books.items()])))
            with patch.object(f.friends_guard, "load_split", return_value=self.split), \
                    patch.object(f.friends_guard.ss, "load_split", return_value=self.split), \
                    patch.object(f.friends_guard.ss, "_committed", return_value=manifest), \
                    patch.object(f, "sheet_rows", side_effect=worksheet):
                files = f.adapt(root, "z")
        self.assertEqual(seen, [(b"story", "FriendsNarrComb", True),
                                (b"story", "FriendsMoreEMs", True), (b"recall", "z", True)])
        self.assertEqual(json.loads(files["manifest.json"])["sessions"][0]["participant"], "z")
        self.assertEqual(files["recall.txt"], b"test")

    def test_modified_bytes_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            path = data / "friends" / f.BOARD
            path.parent.mkdir()
            doc = {"artifacts": [{"path": f.BOARD, "sha256": f.sha(b"fixed")}]}
            path.write_bytes(b"fixed")
            self.assertEqual(f.admitted(data, f.BOARD, doc), b"fixed")
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "digest"):
                f.admitted(data, f.BOARD, doc)


class OrdinarySource(unittest.TestCase):
    def test_action_time_and_role_citations_follow_the_same_event(self):
        _, events = axes()
        table = [(1, ["Explanation", "Place", *(f"Character{i}" for i in range(1, 8))])]
        for e in events:
            i = e["event"]
            e["scene"] = min(30, i)
            people = [f"label-{i}-{j}" if (i, j) in f.NAMES else None for j in range(1, 8)]
            people[-1] = "visitor"
            table.append((e["excelRow"], [f' row "{i}", description ', "room", *people]))
        table.append((54, [None] * 9))
        files = f.source(table, events)
        csv_rows = list(csv.DictReader(io.StringIO(files["source.csv"].decode())))
        tags = list(csv.DictReader(io.StringIO(files["annotation.tsv"].decode()), delimiter="\t"))
        self.assertEqual(len(csv_rows), 52)
        self.assertEqual(len(tags), 52)
        self.assertEqual(json.loads(files["parts.json"])[0]["end"], "2515")
        labels = json.loads(files["labels.json"])
        self.assertEqual(labels["roleLabels"], ["visitor"])
        self.assertEqual(len(labels["characters"]), 12)
        for e, r, t in zip(events, csv_rows, tags):
            self.assertEqual(r["text"], t["Scene Details - A Level"])
            self.assertEqual(t["Name - Speaking"], "")
            self.assertEqual(t["Name - All"].split(", "), r["characters"].split("|"))
            self.assertEqual((int(r["onset"]), int(r["end"])), (e["onset"], e["end"]))
            self.assertEqual(r["onset"], t["Start Time (s)"])
            self.assertEqual(r["end"], t["End Time (s)"])
        for doc in json.loads(files["inputs.json"])["inputs"]:
            self.assertEqual(doc["sha256"], f.sha(files[doc["path"]]))


if __name__ == "__main__":
    unittest.main()
