"""Tests for bundle_table.py on synthetic v2 bundles and the study export they come from.

Run from the repository root: python3 tools/agentmapping/test_bundle_table.py

Session s1 is the bundle the Scala writer is pinned to, with the unit texts its suite supplies
(StudyBundleSuite), so the text check runs against record inventories the library wrote. Every
other bundle is that one edited here. The edits keep what study_bundle.check requires; they
are not outputs of the Scala writer. All text is invented.

The table is read back two ways: with `bundle_table.read_table`, and with `csv.reader` given
only the tab delimiter, which is how a reader that knows nothing about this command takes it.
"""

import contextlib
import csv
import errno
import hashlib
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import bundle_table  # noqa: E402
import study_bundle  # noqa: E402

FIXTURE = (
    pathlib.Path(__file__).resolve().parents[2]
    / "pipeline/src/test/resources/agentmapping/synthetic-study.bundle.json"
)
NAMES = [name for name, _, _ in bundle_table.COLUMNS]
# The pinned bundles' unit texts, as StudyBundleSuite and StudyTimeBundleSuite supply them.
TEXTS = ("she came in", "then the title", "a mouse", "he left", "um", "what")
TIME_TEXTS = ("she came in", "he stood there", "um", "a mouse", "what", "then")
# A tab, a quote inside the text, a quote that opens it, and a text that is one quote.
OTHER = (
    "the boat\tcame in",
    'a "title" card',
    "it danced",
    "he walked off",
    '"er',
    '"',
)
# One character outside the Basic Multilingual Plane (U+1D11E), which is two UTF-16 code units,
# and where the library puts each unit of the joined transcript, written out by hand.
ASTRAL = (
    "the \U0001d11e sign",
    "a title card",
    "it danced",
    "he walked off",
    "er",
    "what",
)
ASTRAL_SPANS = ((0, 11), (12, 24), (25, 34), (35, 48), (49, 51), (52, 56))
# What a bundle's provenance and its export's index both say: (bundle key, index key).
SHARED = (
    ("model", "model"),
    ("condition", "condition"),
    ("protocol", "replyProtocol"),
    ("systemSha256", "systemSha256"),
    ("manifestSha256", "manifestSha256"),
)
# Every column whose value comes from a bundle's unit row.
JUDGED = [
    name
    for name in NAMES
    if name.split("_")[0]
    in ("narrative", "referent", "alternatives", "confidence", "cited")
] + ["processing", "extras_other", "unit_id"]


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def spans(texts):
    """Where each text lies in the texts joined by line breaks, in UTF-16 code units."""
    found, at = [], 0
    for text in texts:
        length = len(text.encode("utf-16-le")) // 2
        found.append((at, at + length))
        at += length + 1
    return found


def units(texts, keys):
    return [
        (number, key, text) for number, (key, text) in enumerate(zip(keys, texts), 1)
    ]


def first_session():
    """The pinned bundle, with self-reported fields added to its first unit rows."""
    bundle = study_bundle.load(FIXTURE)
    extras = (
        {"alts": [[1, 0.6], [4, 0.3]], "rows": [1, 4], "conf": 0.8},
        {"alts": None, "rows": [2], "conf": 0.5},
        {"conf": 0.4},
    )
    for unit, extra in zip(bundle["units"], extras):
        unit["extras"] = extra
    return bundle


def second_session(texts=OTHER, where=None):
    """The same answers in session s2, for other unit texts under the study's own row keys."""
    bundle = study_bundle.load(FIXTURE)
    bundle["provenance"]["session"] = "s2"
    for number, unit in enumerate(bundle["units"]):
        unit.update(row=f"row-{number}", extras={})
    bundle["units"][0]["extras"] = {"rows": [4]}
    for field in study_bundle.FIELDS:
        inventory = bundle["interpretations"][field]["record"]["inventory"]
        inventory["transcript_checksum"] = sha("\n".join(texts))
        for unit, (start, end) in zip(inventory["units"], where or spans(texts)):
            unit["spans"][0].update(start=start, end_exclusive=end)
    return bundle


def unparsable_chunk():
    """The first session with its omitted unit as one whose chunk no attempt parsed."""
    bundle = first_session()
    unit = bundle["units"][4]
    unit["processing"] = "unparsable-chunk"
    for field in study_bundle.FIELDS:
        before = study_bundle.answers_digest(bundle["units"], field)
        unit[field] = {
            "stated": {"status": "failed", "reason": "unparsable-chunk"},
            "judgement": {"kind": "unparsable-chunk"},
        }
        after = study_bundle.answers_digest(bundle["units"], field)
        receipt = study_bundle.decision_receipt(
            bundle["interpretations"][field]["record"]
        )
        receipt["inputs"] = [
            after if item == before else item for item in receipt["inputs"]
        ]
    return study_bundle.check(bundle)


def segmented(texts):
    """The pinned bundle as if our segmenter had cut its units: it holds its own transcript."""
    bundle = study_bundle.load(FIXTURE)
    text = "\n".join(texts)
    raw, canonical = sha("raw " + text), sha(text)
    supplied = bundle["provenance"]["segmentation"]["artifactSha256"]
    bundle["provenance"]["segmentation"] = {
        "kind": "segmenter",
        "artifactSha256": raw,
        "recipe": "recall-segmenter/v1",
    }
    for number, unit in enumerate(bundle["units"], 1):
        unit.update(row=number, extras={})
    bundle["recall"] = {
        "recipe": "recall-segmenter/v1",
        "rawSha256": raw,
        "canonicalSha256": canonical,
        "canonicalization": "story-source/v1",
        "offsetUnit": "utf-16-code-units",
        "canonicalText": text,
        "units": [
            {
                "u": unit["u"],
                "unit": unit["unit"],
                "text": words,
                "spans": [{"start": start, "endExclusive": end}],
            }
            for unit, words, (start, end) in zip(bundle["units"], texts, spans(texts))
        ],
    }
    for field in study_bundle.FIELDS:
        record = bundle["interpretations"][field]["record"]
        record["inventory"]["transcript_checksum"] = canonical
        record["inventory"]["word_id_policy"]["input_artifact"] = raw
        for unit, (start, end) in zip(record["inventory"]["units"], spans(texts)):
            unit["spans"] = [{"start": start, "end_exclusive": end}]
        receipt = study_bundle.decision_receipt(record)
        receipt["inputs"] = [
            raw if item == supplied else item for item in receipt["inputs"]
        ]
    return study_bundle.check(bundle)


def write(path, document):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(document, handle)


def records(path):
    """A table's records as a reader takes them with its defaults for tab-separated text."""
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle, delimiter="\t"))


class NoRoom:
    """A file that takes fifty characters and then has no room for the rest."""

    def __init__(self, handle):
        self.handle = handle

    def __enter__(self):
        return self

    def __exit__(self, *raised):
        self.handle.close()

    def __getattr__(self, name):
        return getattr(self.handle, name)

    def write(self, text):
        self.handle.write(text[:50])
        self.handle.flush()
        raise OSError(errno.ENOSPC, "No space left on device")


def open_with_no_room(path, mode="r", **options):
    """`open`, except that a file opened for writing runs out of room."""
    handle = open(path, mode, **options)
    return NoRoom(handle) if set(mode) & set("wxa") else handle


class Study:
    """A study in a temporary directory: an export, and a directory of bundles."""

    def __init__(self, root, nested=False, **index):
        self.root = root
        self.export = os.path.join(root, "export")
        self.given = os.path.join(root, "output")
        self.bundles = os.path.join(self.given, "bundles") if nested else self.given
        os.makedirs(os.path.join(self.export, "sessions"))
        os.makedirs(self.bundles)
        self.index = {
            "schema": "storymodel4s.agentmapping.study-export/v1",
            "model": "m",
            "condition": "annotation",
            "system": "SYSTEM",
            "systemSha256": sha("SYSTEM"),
            "replyProtocol": "strict-chunked/v1",
            "attempts": 3,
            "retrySuffix": " retry {attempt}",
            "extras": ["alts", "rows", "conf"],
            "unitLine": "[{u}] {text}",
            "chunkLine": "map {lo}-{hi}",
            "manifestSha256": "0" * 64,
            "sessions": [],
            **index,
        }

    def save_index(self):
        write(os.path.join(self.export, "index.json"), self.index)

    def session(self, participant, session, listed, bundle=None, file=None):
        """List a session in the export with its units, (u, row, text), and save its bundle."""
        name = f"{participant}_{session}"
        file = file or f"sessions/{name}.json"
        lo, hi = listed[0][0], listed[-1][0]
        prompt = "\n".join(
            [f"[{u}] {text}" for u, _, text in listed] + [f"map {lo}-{hi}"]
        )
        document = {
            "participant": participant,
            "session": session,
            "units": [{"u": u, "row": row, "text": text} for u, row, text in listed],
            "chunks": [{"lo": lo, "hi": hi, "prompt": prompt}],
        }
        write(os.path.join(self.export, file), document)
        entry = {
            "participant": participant,
            "session": session,
            "file": file,
            "promptSha256": [sha(prompt)],
        }
        kept = [
            e
            for e in self.index["sessions"]
            if (e["participant"], e["session"]) != entry_key(entry)
        ]
        self.index["sessions"] = kept + [entry]
        self.save_index()
        if bundle is not None:
            self.bundle(name, bundle)

    def bundle(self, name, bundle):
        write(os.path.join(self.bundles, name + ".bundle.json"), bundle)

    def run(self, *flags, name="table.tsv"):
        """(exit status, the output's path, what the command printed)."""
        out = os.path.join(self.root, name)
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = bundle_table.main([self.given, "--export", self.export, out, *flags])
        return code, out, said.getvalue()


def entry_key(entry):
    return entry["participant"], entry["session"]


class StudyCase(unittest.TestCase):
    def directory(self):
        made = tempfile.TemporaryDirectory()
        self.addCleanup(made.cleanup)
        return made.name

    def rows(self, *flags, code=0, name="table.tsv"):
        """Run the command, require its exit status, and read the table back."""
        status, out, said = self.study.run(*flags, name=name)
        self.assertEqual(status, code, said)
        return bundle_table.read_table(out)


def judgement(row, field):
    parts = ("kind", "scene", "scene_label", "film", "film_label", "failure")
    return tuple(row[f"{field}_{part}"] for part in parts)


class Table(StudyCase):
    """Two sessions of a study whose units the study supplied."""

    def setUp(self):
        self.study = Study(self.directory())
        self.study.session("p1", "s1", units(TEXTS, range(10, 16)), first_session())
        keys = [f"row-{number}" for number in range(6)]
        self.study.session("p1", "s2", units(OTHER, keys), second_session())

    def test_one_row_per_unit_across_two_sessions_in_order(self):
        rows = self.rows()
        self.assertEqual(
            [(row["participant"], row["session"], row["u"]) for row in rows],
            [("p1", session, u) for session in ("s1", "s2") for u in range(1, 7)],
        )
        self.assertEqual(
            [row["row"] for row in rows],
            [*range(10, 16), *(f"row-{n}" for n in range(6))],
        )
        self.assertEqual([row["text"] for row in rows], [*TEXTS, *OTHER])
        self.assertEqual({row["text_source"] for row in rows}, {"export"})
        self.assertEqual(
            {(row["status"], tuple(row["problems"])) for row in rows}, {("ok", ())}
        )
        self.assertEqual(
            {(row["condition"], row["model"]) for row in rows}, {("annotation", "m")}
        )
        self.assertEqual(rows[0]["unit_id"], "story:8c07d728ac82:u0")

    def test_both_judgements_are_shown_as_stated_and_as_judged(self):
        rows = self.rows()
        self.assertEqual(
            judgement(rows[1], "narrative"),
            ("scene", 1, "scene 1", 1, "Harbour film", None),
        )
        # A scene that is not a target is a failure: the scene it stated is not an assignment.
        self.assertEqual(
            judgement(rows[1], "referent"),
            ("invalid-scene", None, None, None, None, "invalid-scene: 2"),
        )
        self.assertEqual(
            rows[1]["referent_stated"],
            {"status": "answered", "kind": "scene", "scene": 2, "film_stated": 1},
        )
        self.assertEqual(
            judgement(rows[2], "narrative"),
            ("unknown-film", None, None, None, None, "unknown-film: 2"),
        )
        self.assertEqual(
            judgement(rows[2], "referent"),
            ("film", None, None, 3, "Station film", None),
        )
        self.assertEqual(
            judgement(rows[5], "narrative"),
            ("invalid", None, None, None, None, "invalid: missing-field"),
        )
        self.assertEqual(
            judgement(rows[5], "referent"),
            ("unknown-scene", None, None, None, None, "unknown-scene: 99"),
        )
        self.assertEqual(
            rows[5]["narrative_stated"], {"status": "failed", "reason": "missing-field"}
        )

    def test_a_failed_unit_is_not_a_unit_with_no_source(self):
        rows = self.rows()
        none, failed = rows[3], rows[4]
        for field in study_bundle.FIELDS:
            self.assertEqual(
                judgement(none, field), ("none", None, None, None, None, None)
            )
            self.assertEqual(
                judgement(failed, field), ("omitted", None, None, None, None, "omitted")
            )
        self.assertEqual(
            (none["processing"], failed["processing"]), ("answered", "omitted")
        )
        # A producer's failure is a result. It is not something the table failed to resolve.
        self.assertEqual((none["status"], failed["status"]), ("ok", "ok"))
        self.assertEqual((none["text"], failed["text"]), ("he left", "um"))

    def test_a_chunk_that_never_parsed_is_a_failure_and_not_a_unit_with_no_source(
        self,
    ):
        self.study.bundle("p1_s1", unparsable_chunk())
        rows = self.rows()
        none, failed = rows[3], rows[4]
        unparsed = ("unparsable-chunk", None, None, None, None, "unparsable-chunk")
        for field in study_bundle.FIELDS:
            self.assertEqual(
                judgement(none, field), ("none", None, None, None, None, None)
            )
            self.assertEqual(judgement(failed, field), unparsed)
            self.assertEqual(
                failed[f"{field}_stated"],
                {"status": "failed", "reason": "unparsable-chunk"},
            )
        self.assertEqual(
            (none["processing"], failed["processing"]), ("answered", "unparsable-chunk")
        )
        for name in ("alternatives_status", "confidence_status", "cited_rows_status"):
            self.assertEqual(failed[name], "no-reply")
        self.assertEqual((failed["status"], failed["text"]), ("ok", "um"))

    def test_alternatives_present_null_absent_and_not_replied_stay_distinct(self):
        rows = self.rows()
        self.assertEqual(
            [(row["alternatives_status"], row["alternatives"]) for row in rows[:6]],
            [
                ("value", [[1, 0.6], [4, 0.3]]),
                ("null", None),
                ("absent", None),
                ("absent", None),
                ("no-reply", None),
                ("absent", None),
            ],
        )
        self.assertEqual(
            [(row["confidence_status"], row["confidence"]) for row in rows[:5]],
            [
                ("value", 0.8),
                ("value", 0.5),
                ("value", 0.4),
                ("absent", None),
                ("no-reply", None),
            ],
        )
        self.assertEqual({json.dumps(row["extras_other"]) for row in rows}, {"{}"})

    def test_a_field_the_condition_did_not_ask_for_is_not_requested(self):
        self.study.index["extras"] = ["conf"]
        self.study.save_index()
        rows = self.rows()
        self.assertEqual(
            {row["alternatives_status"] for row in rows[2:]}, {"not-requested"}
        )
        self.assertEqual(
            {row["cited_rows_status"] for row in rows[2:6]}, {"not-requested"}
        )
        self.assertEqual(rows[3]["confidence_status"], "absent")
        # A reply that gave the field anyway keeps it.
        self.assertEqual(rows[0]["alternatives"], [[1, 0.6], [4, 0.3]])

    def test_self_reports_of_the_wrong_form_are_invalid_and_kept_as_replied(self):
        bundle = first_session()
        bundle["units"][0]["extras"] = {
            "alts": "1 or 4",
            "rows": ["r1"],
            "conf": "high",
            "why": 1,
        }
        self.study.bundle("p1_s1", bundle)
        row = self.rows(code=1)[0]
        self.assertEqual(
            (row["alternatives_status"], row["alternatives"]), ("invalid", "1 or 4")
        )
        self.assertEqual(
            (row["confidence_status"], row["confidence"]), ("invalid", "high")
        )
        self.assertEqual(
            (row["cited_rows_status"], row["cited_rows"]), ("invalid", ["r1"])
        )
        self.assertEqual(
            (row["status"], row["problems"]),
            (
                "unresolved",
                ["alternatives-invalid", "confidence-invalid", "cited-rows-invalid"],
            ),
        )
        self.assertEqual(row["extras_other"], {"why": 1})

    def test_self_reports_out_of_range_are_invalid_and_stay_visible(self):
        bundle = first_session()
        # A scene the source does not have, a confidence above 1, a row below 0.
        bundle["units"][0]["extras"] = {"alts": [[99, 7]], "rows": [-1], "conf": 7}
        # What the reply contract does accept: any number as a weight, a whole number
        # written 4.0, and a confidence of exactly 1.
        bundle["units"][1]["extras"] = {
            "alts": [[1, 7], [4.0, 0]],
            "rows": [2.0],
            "conf": 1,
        }
        bundle["units"][2]["extras"] = {"alts": [[1, True]], "conf": True}
        self.study.bundle("p1_s1", bundle)
        rows = self.rows(code=1)
        self.assertEqual(
            [(row["alternatives_status"], row["alternatives"]) for row in rows[:3]],
            [
                ("invalid", [[99, 7]]),
                ("value", [[1, 7], [4.0, 0]]),
                ("invalid", [[1, True]]),
            ],
        )
        self.assertEqual(
            [(row["confidence_status"], row["confidence"]) for row in rows[:3]],
            [("invalid", 7), ("value", 1), ("invalid", True)],
        )
        self.assertEqual(
            (rows[0]["cited_rows_status"], rows[0]["cited_rows"]), ("invalid", [-1])
        )
        cited = rows[1]["cited_rows"]
        self.assertEqual(
            (rows[1]["cited_rows_status"], cited[0]["status"], cited[0]["scene"]),
            ("value", "resolved", 2),
        )
        self.assertEqual(
            [(row["status"], row["problems"]) for row in rows[:3]],
            [
                (
                    "unresolved",
                    [
                        "alternatives-invalid",
                        "confidence-invalid",
                        "cited-rows-invalid",
                    ],
                ),
                ("ok", []),
                ("unresolved", ["alternatives-invalid", "confidence-invalid"]),
            ],
        )
        self.assertEqual({row["status"] for row in rows[3:]}, {"ok"})

    def test_cited_rows_resolve_to_scene_film_ticks_and_text(self):
        rows = self.rows()
        self.assertEqual(rows[0]["cited_rows_status"], "value")
        self.assertEqual(
            rows[0]["cited_rows"],
            [
                {
                    "row": 1,
                    "status": "resolved",
                    "scene": 1,
                    "scene_label": "scene 1",
                    "film": 1,
                    "film_label": "Harbour film",
                    "part": "a",
                    "start_tick": 10,
                    "end_tick": 20,
                    "is_target": True,
                    "text": "Anna arrived.",
                },
                {
                    "row": 4,
                    "status": "resolved",
                    "scene": 4,
                    "scene_label": "scene 4",
                    "film": 3,
                    "film_label": "Station film",
                    "part": "a",
                    "start_tick": 50,
                    "end_tick": 50,
                    "is_target": True,
                    "text": "Bob left.",
                },
            ],
        )
        title = rows[1]["cited_rows"][0]
        self.assertEqual(
            (title["scene"], title["is_target"], title["text"]),
            (2, False, "A title card."),
        )
        self.assertEqual(
            (rows[2]["cited_rows_status"], rows[2]["cited_rows"]), ("absent", None)
        )
        self.assertEqual(
            (rows[4]["cited_rows_status"], rows[4]["cited_rows"]), ("no-reply", None)
        )

    def test_a_cited_row_that_does_not_resolve_is_explicit_and_exits_nonzero(self):
        bundle = first_session()
        bundle["units"][1]["extras"]["rows"] = [2, 99]
        self.study.bundle("p1_s1", bundle)
        rows = self.rows(code=1)
        self.assertEqual(
            (rows[1]["status"], rows[1]["problems"]),
            ("unresolved", ["cited-row-not-in-source: 99"]),
        )
        self.assertEqual(rows[1]["cited_rows"][0]["status"], "resolved")
        self.assertEqual(
            rows[1]["cited_rows"][1], {"row": 99, "status": "not-in-source"}
        )
        self.assertEqual([row["status"] for row in rows].count("unresolved"), 1)
        self.assertEqual(self.rows("--allow-unresolved", name="allowed.tsv"), rows)

    def test_a_tab_in_text_stays_inside_its_cell(self):
        _, out, _ = self.study.run()
        with open(out, encoding="utf-8", newline="") as handle:
            lines = handle.read().split("\n")
        # The header, twelve units, and nothing after the last line break.
        self.assertEqual((len(lines), lines[-1], lines[0].split("\t")), (14, "", NAMES))
        self.assertEqual({line.count("\t") for line in lines[:-1]}, {len(NAMES) - 1})
        self.assertEqual(records(out)[7][NAMES.index("text")], "the boat\\tcame in")
        self.assertEqual(bundle_table.read_table(out)[6]["text"], "the boat\tcame in")

    def test_quotes_in_text_reach_a_reader_that_uses_its_defaults(self):
        _, out, _ = self.study.run()
        read = records(out)
        # One record for the header and one for each unit, each with every column.
        self.assertEqual((len(read), read[0]), (1 + 12, NAMES))
        self.assertEqual({len(cells) for cells in read}, {len(NAMES)})
        # A text that opens with a quote, one that holds a pair, and one that is a quote.
        self.assertEqual(
            [cells[NAMES.index("text")] for cells in read[8:]],
            ['a "title" card', "it danced", "he walked off", '"er', '"'],
        )
        self.assertEqual(
            json.loads(read[2][NAMES.index("referent_stated")]),
            {"status": "answered", "kind": "scene", "scene": 2, "film_stated": 1},
        )
        self.assertEqual(
            [row["text"] for row in bundle_table.read_table(out)[6:]], list(OTHER)
        )
        # A record is one line of the file.
        with open(out, encoding="utf-8", newline="") as handle:
            self.assertEqual(handle.read().count("\n"), 1 + 12)

    def test_the_table_reads_back_and_the_json_format_holds_the_same_rows(self):
        built = bundle_table.build(self.study.given, self.study.export)
        self.assertEqual([list(row) for row in built], [NAMES] * 12)
        self.assertEqual(self.rows(), built)
        code, out, _ = self.study.run("--format", "json", name="table.json")
        with open(out, encoding="utf-8") as handle:
            self.assertEqual((code, json.load(handle)), (0, built))

    def test_a_session_with_no_bundle_keeps_every_unit(self):
        self.study.session("p2", "s1", units(("first thing", "second thing"), (7, 8)))
        rows = self.rows(code=1)
        self.assertEqual(len(rows), 14)
        self.assertEqual(
            [
                (row["participant"], row["u"], row["row"], row["text"])
                for row in rows[12:]
            ],
            [("p2", 1, 7, "first thing"), ("p2", 2, 8, "second thing")],
        )
        for row in rows[12:]:
            self.assertEqual(
                (row["status"], row["problems"]), ("unresolved", ["bundle-missing"])
            )
            self.assertEqual({row[name] for name in JUDGED}, {None})
            self.assertEqual((row["condition"], row["model"]), ("annotation", "m"))
        self.assertEqual({row["status"] for row in rows[:12]}, {"ok"})
        self.assertEqual(self.rows("--allow-unresolved", name="allowed.tsv"), rows)

    def test_a_bundle_that_cannot_be_read_keeps_every_unit(self):
        bundle = first_session()
        bundle["units"][0]["referent"]["judgement"] = {"kind": "none"}
        self.study.bundle("p1_s1", bundle)
        with open(os.path.join(self.study.bundles, "p1_s2.bundle.json"), "w") as handle:
            handle.write("{")
        rows = self.rows(code=1)
        self.assertEqual([row["text"] for row in rows], [*TEXTS, *OTHER])
        self.assertEqual({row[name] for row in rows for name in JUDGED}, {None})
        self.assertEqual({row["status"] for row in rows}, {"unresolved"})
        self.assertEqual(
            rows[0]["problems"],
            [
                "bundle-unreadable: unit 1 referent: "
                "the judgement does not follow from the stated answer"
            ],
        )
        self.assertTrue(
            rows[6]["problems"][0].startswith("bundle-unreadable: JSONDecodeError")
        )

    def test_a_source_dictionary_the_table_cannot_look_up_is_not_read(self):
        bundle = first_session()
        bundle["source"]["scenes"][0]["label"] = 7
        self.study.bundle("p1_s1", bundle)
        rows = self.rows(code=1)
        self.assertEqual(
            {tuple(row["problems"]) for row in rows[:6]},
            {("bundle-unreadable: the source dictionary or a name is malformed",)},
        )
        self.assertEqual([row["text"] for row in rows[:6]], list(TEXTS))

    def test_a_bundle_named_for_another_session_is_not_read(self):
        self.study.bundle("p1_s2", first_session())
        rows = self.rows(code=1)
        self.assertEqual(
            {tuple(row["problems"]) for row in rows[6:]},
            {("bundle-unreadable: not named for its participant and session",)},
        )
        self.assertEqual({row["narrative_kind"] for row in rows[6:]}, {None})

    def test_a_unit_the_bundle_does_not_hold_is_a_row(self):
        self.study.session("p1", "s1", units((*TEXTS, "one more"), range(10, 17)))
        rows = self.rows(code=1)
        self.assertEqual(len(rows), 13)
        added = rows[6]
        self.assertEqual(
            (added["u"], added["row"], added["text"], added["problems"]),
            (7, 16, "one more", ["unit-not-in-bundle"]),
        )
        self.assertEqual({added[name] for name in JUDGED}, {None})
        # The export no longer gives the transcript the bundle was made from.
        for row in rows[:6]:
            self.assertEqual(
                (row["text"], row["problems"]), (None, ["text-unverified"])
            )
            self.assertIsNotNone(row["narrative_kind"])

    def test_a_unit_the_export_does_not_list_is_a_row(self):
        self.study.session("p1", "s1", units(TEXTS[:5], range(10, 15)))
        rows = self.rows(code=1)
        self.assertEqual(len(rows), 12)
        self.assertEqual(
            (
                rows[5]["u"],
                rows[5]["text"],
                rows[5]["problems"],
                rows[5]["referent_kind"],
            ),
            (6, None, ["unit-not-in-export"], "unknown-scene"),
        )

    def test_text_that_is_not_the_bundles_transcript_is_not_shown(self):
        changed = list(TEXTS)
        changed[1] = "then the tithe"
        self.study.session("p1", "s1", units(changed, range(10, 16)))
        rows = self.rows(code=1)
        for row in rows[:6]:
            self.assertEqual(
                (row["text"], row["text_source"], row["status"], row["problems"]),
                (None, None, "unresolved", ["text-unverified"]),
            )
        self.assertEqual(rows[0]["narrative_kind"], "scene")
        self.assertEqual({row["status"] for row in rows[6:]}, {"ok"})

    def test_units_numbered_one_off_do_not_take_their_neighbours_text(self):
        # The same texts in the same order, each under the next unit's number and row key.
        # The joined transcript and every span still match the bundle's records.
        shifted = [
            (u + 1, key + 1, text) for u, key, text in units(TEXTS, range(10, 16))
        ]
        self.study.session("p1", "s1", shifted)
        rows = self.rows(code=1)
        self.assertEqual([row["u"] for row in rows[:7]], list(range(1, 8)))
        for row in rows[1:6]:
            self.assertEqual(
                (row["text"], row["text_source"], row["problems"]),
                (None, None, ["text-unverified"]),
            )
            self.assertIsNotNone(row["narrative_kind"])
        self.assertEqual(
            (rows[0]["text"], rows[0]["problems"]), (None, ["unit-not-in-export"])
        )
        # The last text has no judgement beside it to be wrong about.
        self.assertEqual(
            (rows[6]["text"], rows[6]["narrative_kind"], rows[6]["problems"]),
            ("what", None, ["unit-not-in-bundle"]),
        )

    def test_a_character_outside_the_basic_plane_spans_two_code_units(self):
        # Ten characters, eleven UTF-16 code units: counted in characters, every later
        # unit would start one place early and the text would not be the bundle's.
        self.assertEqual((len(ASTRAL[0]), ASTRAL_SPANS[0]), (10, (0, 11)))
        keys = [f"row-{number}" for number in range(6)]
        self.study.session(
            "p1", "s2", units(ASTRAL, keys), second_session(ASTRAL, ASTRAL_SPANS)
        )
        rows = self.rows()
        self.assertEqual([row["text"] for row in rows[6:]], list(ASTRAL))
        self.assertEqual(
            {(row["text_source"], row["status"]) for row in rows[6:]},
            {("export", "ok")},
        )

    def test_the_text_check_needs_both_records_checksums_and_spans(self):
        listed = [
            {"u": u, "row": row, "text": text}
            for u, row, text in units(TEXTS, range(10, 16))
        ]
        self.assertTrue(
            bundle_table.export_text_is_the_bundles(first_session(), listed)
        )
        for field in study_bundle.FIELDS:
            for change in (
                lambda inventory: inventory.update(transcript_checksum="0" * 64),
                lambda inventory: inventory["units"][1]["spans"][0].update(start=13),
                lambda inventory: inventory["units"].pop(),
            ):
                bundle = first_session()
                change(bundle["interpretations"][field]["record"]["inventory"])
                self.assertFalse(
                    bundle_table.export_text_is_the_bundles(bundle, listed)
                )

    def test_a_row_key_that_differs_is_flagged_and_the_bundles_is_shown(self):
        self.study.session("p1", "s2", units(OTHER, [f"line-{n}" for n in range(6)]))
        rows = self.rows(code=1)
        self.assertEqual(
            (rows[6]["row"], rows[6]["problems"]),
            ("row-0", ['row-key-differs: export has "line-0"']),
        )

    def test_a_bundle_the_export_does_not_list_is_kept(self):
        unlisted = second_session()
        unlisted["provenance"]["participant"] = "p9"
        self.study.bundle("p9_s2", unlisted)
        self.study.bundle("zz", [])
        rows = self.rows(code=1)
        self.assertEqual(len(rows), 12 + 6 + 1)
        # A bundle that names no session it can be read for still has a row, with no unit.
        self.assertEqual(
            (
                rows[0]["participant"],
                rows[0]["session"],
                rows[0]["u"],
                rows[0]["problems"],
            ),
            (
                None,
                None,
                None,
                [
                    "bundle-unreadable: zz.bundle.json: "
                    "not a storymodel4s.agentmapping.bundle/v2 document",
                    "session-not-in-export",
                ],
            ),
        )
        kept = [row for row in rows if row["participant"] == "p9"]
        self.assertEqual([row["u"] for row in kept], list(range(1, 7)))
        self.assertEqual(
            {(row["text"], tuple(row["problems"])) for row in kept},
            {(None, ("session-not-in-export",))},
        )
        self.assertEqual(kept[0]["narrative_kind"], "scene")

    def test_each_value_a_bundle_shares_with_its_export_is_compared(self):
        for held, listed in SHARED:
            with self.subTest(held):
                said = self.study.index[listed]
                self.study.index[listed] = said + "-of-another-run"
                self.study.save_index()
                try:
                    rows = self.rows(code=1, name=f"{held}.tsv")
                finally:
                    self.study.index[listed] = said
                    self.study.save_index()
                self.assertEqual(
                    {(row["status"], tuple(row["problems"])) for row in rows},
                    {("unresolved", (f"bundle-not-from-export: {held}",))},
                )
                self.assertIsNotNone(rows[0]["narrative_kind"])

    def test_a_bundle_that_says_it_is_another_session_is_that_sessions(self):
        # p1_x_s1 names participant p1_x in session s1, and participant p1 in session x_s1.
        bundle = first_session()
        bundle["provenance"]["session"] = "x_s1"
        self.study.session("p1_x", "s1", units(TEXTS, range(10, 16)), bundle)
        rows = self.rows(code=1)
        self.assertEqual(len(rows), 12 + 6 + 6)
        listed = [row for row in rows if row["participant"] == "p1_x"]
        named = [row for row in rows if row["session"] == "x_s1"]
        self.assertEqual(
            [(row["session"], row["u"], row["text"]) for row in listed],
            [("s1", u, text) for u, text in enumerate(TEXTS, 1)],
        )
        for row in listed:
            self.assertEqual(
                (row["status"], row["problems"]),
                ("unresolved", ["bundle-names-another-session: p1, x_s1"]),
            )
            self.assertEqual({row[name] for name in JUDGED}, {None})
        self.assertEqual(
            [(row["participant"], row["u"]) for row in named],
            [("p1", u) for u in range(1, 7)],
        )
        self.assertEqual(
            {(row["text"], row["status"], tuple(row["problems"])) for row in named},
            {(None, "unresolved", ("session-not-in-export",))},
        )
        self.assertEqual(named[0]["narrative_kind"], "scene")

    def test_a_bundle_whose_participant_is_not_text_is_unreadable(self):
        unlisted = second_session()
        unlisted["provenance"]["participant"] = 9
        self.study.bundle("9_s2", unlisted)
        rows = self.rows(code=1)
        self.assertEqual(len(rows), 1 + 12)
        self.assertEqual(
            (
                rows[0]["participant"],
                rows[0]["session"],
                rows[0]["u"],
                rows[0]["problems"],
            ),
            (
                None,
                None,
                None,
                [
                    "bundle-unreadable: 9_s2.bundle.json: "
                    "its participant or session is not text",
                    "session-not-in-export",
                ],
            ),
        )
        self.assertEqual({row["status"] for row in rows[1:]}, {"ok"})

    def test_a_study_row_key_that_is_null_is_flagged(self):
        keys = [None if number == 2 else f"row-{number}" for number in range(6)]
        bundle = second_session()
        bundle["units"][2]["row"] = None
        self.study.session("p1", "s2", units(OTHER, keys), bundle)
        rows = self.rows(code=1)
        self.assertEqual(
            (rows[8]["u"], rows[8]["row"], rows[8]["status"], rows[8]["problems"]),
            (3, None, "unresolved", ["row-key-null"]),
        )
        self.assertEqual([row["status"] for row in rows].count("unresolved"), 1)

    def test_a_bundle_from_another_run_is_flagged(self):
        self.study.index.update(model="another", manifestSha256="1" * 64)
        self.study.save_index()
        rows = self.rows(code=1)
        self.assertEqual(
            {tuple(row["problems"]) for row in rows},
            {("bundle-not-from-export: model, manifestSha256",)},
        )
        self.assertEqual({row["model"] for row in rows}, {"m"})

    def test_an_export_session_that_cannot_be_read_keeps_the_bundles_rows(self):
        with open(
            os.path.join(self.study.export, "sessions", "p1_s2.json"), "w"
        ) as handle:
            handle.write("{")
        self.study.index["sessions"].append(
            {"participant": "p3", "session": "s1", "file": "sessions/p3_s1.json"}
        )
        self.study.save_index()
        rows = self.rows(code=1)
        self.assertEqual(len(rows), 12 + 1)
        unread = [
            "export-session-unreadable: sessions/p1_s2.json cannot be read (JSONDecodeError)"
        ]
        for row in rows[6:12]:
            self.assertEqual((row["text"], row["problems"]), (None, unread))
            self.assertIsNotNone(row["narrative_kind"])
        # Neither a bundle nor units: the session still has a row, with no unit number.
        self.assertEqual(
            (rows[12]["participant"], rows[12]["u"], rows[12]["problems"]),
            (
                "p3",
                None,
                [
                    "bundle-missing",
                    "export-session-unreadable: "
                    "sessions/p3_s1.json cannot be read (FileNotFoundError)",
                ],
            ),
        )

    def test_a_write_that_fails_partway_leaves_no_output_and_no_temporary(self):
        before = sorted(os.listdir(self.study.root))
        for flags in ((), ("--format", "json")):
            with mock.patch.object(
                bundle_table, "open", open_with_no_room, create=True
            ):
                code, out, said = self.study.run(*flags)
            self.assertEqual(code, 2, said)
            self.assertIn("refused: [Errno 28] No space left on device", said)
            self.assertFalse(os.path.lexists(out))
            self.assertEqual(sorted(os.listdir(self.study.root)), before)
        # With room, the same command writes the table.
        self.assertEqual(self.study.run()[0], 0)

    def test_an_output_that_cannot_be_put_in_place_leaves_no_temporary(self):
        def no_links(source, target):
            raise OSError(errno.EPERM, "Operation not permitted")

        before = sorted(os.listdir(self.study.root))
        with mock.patch.object(bundle_table.os, "link", no_links):
            code, out, said = self.study.run()
        self.assertEqual(code, 2, said)
        self.assertIn("refused: [Errno 1] Operation not permitted", said)
        self.assertFalse(os.path.lexists(out))
        self.assertEqual(sorted(os.listdir(self.study.root)), before)

    def test_an_output_that_exists_is_refused_and_left_as_it_is(self):
        out = os.path.join(self.study.root, "table.tsv")
        with open(out, "w", encoding="utf-8") as handle:
            handle.write("someone's table\n")
        before = sorted(os.listdir(self.study.root))
        for flags in ((), ("--allow-unresolved",), ("--format", "json")):
            code, _, said = self.study.run(*flags)
            self.assertEqual((code, said), (2, "refused: the output exists\n"))
            with open(out, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "someone's table\n")
            self.assertEqual(sorted(os.listdir(self.study.root)), before)

    def test_refusals_exit_2_and_write_nothing(self):
        self.assertEqual(self.study.run()[0], 0)
        code, _, said = self.study.run()
        self.assertEqual(code, 2)
        self.assertIn("refused", said)
        for bundles, export in (
            (os.path.join(self.study.root, "absent"), self.study.export),
            (self.study.export, self.study.export),
            (self.study.given, self.study.given),
        ):
            out = os.path.join(self.study.root, "refused.tsv")
            with contextlib.redirect_stderr(io.StringIO()) as said:
                self.assertEqual(
                    bundle_table.main([bundles, "--export", export, out]), 2
                )
            self.assertIn("refused", said.getvalue())
            self.assertFalse(os.path.exists(out))

    def test_help_documents_every_column_on_one_line(self):
        said = io.StringIO()
        with contextlib.redirect_stdout(said), self.assertRaises(SystemExit) as stopped:
            bundle_table.main(["--help"])
        self.assertEqual(stopped.exception.code, 0)
        lines = said.getvalue().split("\n")
        start = lines.index("columns, in order:") + 1
        documented = [line.split(None, 1) for line in lines[start : start + len(NAMES)]]
        self.assertEqual([line[0] for line in documented], NAMES)
        self.assertTrue(
            all(len(line) == 2 and len(line[1]) > 10 for line in documented)
        )


class TranscriptStudy(StudyCase):
    """Units from our segmenter, as `agentStudyExecute` lays its output out."""

    WORDS = (
        "she came\tin\nby boat",
        "then the title",
        "a mouse",
        "he left",
        "um",
        "what",
    )

    def setUp(self):
        self.study = Study(
            self.directory(),
            nested=True,
            schema="storymodel4s.agentmapping.study-export/v2",
            extras=[],
        )
        self.listed = units(self.WORDS, range(1, 7))
        self.study.session(
            "p1", "s1", self.listed, segmented(self.WORDS), file="session-0.json"
        )

    def test_text_comes_from_the_bundle_and_a_line_break_stays_in_its_cell(self):
        rows = self.rows()
        self.assertEqual([row["text"] for row in rows], list(self.WORDS))
        self.assertEqual({row["text_source"] for row in rows}, {"bundle"})
        self.assertEqual({row["status"] for row in rows}, {"ok"})
        for name in ("alternatives_status", "confidence_status", "cited_rows_status"):
            self.assertEqual({row[name] for row in rows}, {"not-requested"})
        out = os.path.join(self.study.root, "table.tsv")
        with open(out, encoding="utf-8", newline="") as handle:
            lines = handle.read().split("\n")
        self.assertEqual((len(lines), lines[-1]), (8, ""))
        self.assertEqual(
            records(out)[1][NAMES.index("text")], "she came\\tin\\nby boat"
        )

    def test_export_text_that_differs_from_the_bundles_is_flagged(self):
        changed = [
            (u, row, "another title" if u == 2 else text)
            for u, row, text in self.listed
        ]
        self.study.session("p1", "s1", changed, file="session-0.json")
        rows = self.rows(code=1)
        self.assertEqual(
            (rows[1]["text"], rows[1]["text_source"], rows[1]["problems"]),
            ("then the title", "bundle", ["text-differs-from-export"]),
        )
        self.assertEqual([row["status"] for row in rows].count("unresolved"), 1)


class TimeCondition(StudyCase):
    """The pinned bundle of a condition that answers with a film and a time."""

    def test_a_time_answer_keeps_its_raw_time_and_a_time_outside_names_only_its_film(
        self,
    ):
        self.study = Study(
            self.directory(),
            condition="norecord",
            replyProtocol="strict-chunked-time/v1",
            extras=["conf"],
        )
        bundle = study_bundle.load(
            FIXTURE.with_name("synthetic-study-time.bundle.json")
        )
        self.study.session("p1", "s1", units(TIME_TEXTS, range(10, 16)), bundle)
        rows = self.rows()
        self.assertEqual([row["text"] for row in rows], list(TIME_TEXTS))
        self.assertEqual(
            judgement(rows[0], "narrative"),
            ("scene", 3, "scene 3", 1, "Harbour film", None),
        )
        self.assertEqual(
            (rows[0]["narrative_stated"]["time"], rows[0]["narrative_stated"]["near"]),
            ("0:20.5", [2, 3]),
        )
        self.assertEqual(
            judgement(rows[1], "referent"),
            ("time-outside", None, None, 3, "Station film", None),
        )
        self.assertEqual(rows[3]["referent_failure"], "invalid: unknown-film")
        self.assertEqual(rows[3]["referent_stated"]["time"], "0:05")


class Cells(unittest.TestCase):
    def test_text_cells_round_trip_and_hold_no_tab_or_line_break(self):
        texts = (
            "a\tb\nc\rd",
            "a\\tb",
            "\\n",
            "ends with a backslash\\",
            "\\u0041",
            "line\N{LINE SEPARATOR}separator\x85next\x0bvertical\x1cfile",
            "paragraph\N{PARAGRAPH SEPARATOR}separator\x00null",
            "caf\xe9 \U0001f600",
            "\ud800",
        )
        for text in texts:
            cell = bundle_table.escape(text)
            self.assertEqual(bundle_table.unescape(cell), text)
            self.assertEqual((cell.splitlines(), "\t" in cell), ([cell], False))
        self.assertEqual(bundle_table.escape("a\tb\nc\\"), "a\\tb\\nc\\\\")
        self.assertEqual(bundle_table.escape("caf\xe9"), "caf\xe9")
        # A backslash and an n is not a line feed.
        self.assertNotEqual(bundle_table.escape("\\n"), bundle_table.escape("\n"))
        for cell in ("\\x", "ends\\", "\\u12"):
            with self.assertRaises(bundle_table.TableError):
                bundle_table.unescape(cell)

    def test_json_cells_round_trip_and_hold_no_tab_or_line_break(self):
        value = {
            "text": 'a\tb\nc\N{LINE SEPARATOR}d\x85e "quoted" caf\xe9',
            "rows": [1, None, 0.5],
        }
        cell = bundle_table.to_json(value)
        self.assertEqual(json.loads(cell), value)
        self.assertEqual((cell.splitlines(), "\t" in cell), ([cell], False))
        self.assertIn("caf\xe9", cell)


if __name__ == "__main__":
    unittest.main()
