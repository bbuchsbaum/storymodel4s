"""Tests for compare_bundles.py: two runs' bundles and tables, compared byte for byte.

Run from the repository root: python3 tools/agentmapping/test_compare_bundles.py

The bundle is the committed synthetic v2 bundle (participant p1, session s1, units 1-6),
edited here. The tables are written with bundle_table's own writer from invented rows. A
marker is planted in the text a difference is found in, and nothing the command prints may
hold it. All text is invented.
"""

import contextlib
import io
import json
import pathlib
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import bundle_table  # noqa: E402
import compare_bundles  # noqa: E402

FIXTURE = (
    pathlib.Path(__file__).resolve().parents[2]
    / "pipeline/src/test/resources/agentmapping/synthetic-study.bundle.json"
)
NAME = "p1_s1.bundle.json"
MARKER = "Quill-Marker-62af"


def row(u, text="a unit", scene=10):
    """One table row: every column empty but those named."""
    found = dict.fromkeys(name for name, _, _ in bundle_table.COLUMNS)
    found.update(participant="p1", session="s1", u=u, row=u, status="ok", problems=[])
    found.update(text=text, narrative_kind="scene", narrative_scene=scene)
    return found


class Runs(unittest.TestCase):
    """Two run directories, A and B, each with `bundles/` and `units.tsv`, the same at first."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="compare bundles ")
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)
        self.a, self.b = self.root / "a", self.root / "b"
        for side in (self.a, self.b):
            (side / "bundles").mkdir(parents=True)
            shutil.copyfile(FIXTURE, side / "bundles" / NAME)
            self.write_table(side, [row(1), row(2), row(3)])

    def write_table(self, side, rows):
        (side / "units.tsv").write_text(bundle_table.to_tsv(rows), encoding="utf-8")

    def edit_bundle(self, side, change):
        path = side / "bundles" / NAME
        doc = json.loads(path.read_text(encoding="utf-8"))
        change(doc)
        path.write_text(json.dumps(doc), encoding="utf-8")

    def lines(self):
        return [
            compare_bundles.describe(d) for d in compare_bundles.compare(self.a, self.b)
        ]

    def command(self, a=None, b=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = compare_bundles.main([str(a or self.a), str(b or self.b)])
        return code, out.getvalue(), err.getvalue()


class Identical(Runs):
    def test_two_identical_runs_have_no_difference(self):
        self.assertEqual(self.lines(), [])

    def test_the_command_exits_0_and_says_so(self):
        self.assertEqual(self.command(), (0, "differences: 0\n", ""))

    def test_two_bundle_directories_are_compared_without_a_table(self):
        found = compare_bundles.compare(self.a / "bundles", self.b / "bundles")
        self.assertEqual(found, [])


class Bundles(Runs):
    def test_a_units_changed_answer_names_the_session_the_unit_and_the_fields(self):
        def change(doc):
            (unit,) = [u for u in doc["units"] if u["u"] == 4]
            unit["narrative"]["stated"]["scene"] = 99

        self.edit_bundle(self.b, change)
        self.assertEqual(
            self.lines(), ["session p1_s1 unit 4: unit differs: narrative"]
        )

    def test_a_change_outside_the_units_names_the_part(self):
        self.edit_bundle(self.b, lambda doc: doc["provenance"].update(model="another"))
        self.assertEqual(self.lines(), ["session p1_s1: bundle differs: provenance"])

    def test_a_unit_only_one_side_has_is_named(self):
        self.edit_bundle(self.a, lambda doc: doc["units"].pop())
        self.assertEqual(self.lines(), ["session p1_s1 unit 6: unit only in B"])

    def test_units_in_another_order_are_a_difference(self):
        self.edit_bundle(self.b, lambda doc: doc["units"].reverse())
        self.assertEqual(self.lines(), ["session p1_s1: bundle differs: units (order)"])

    def test_the_same_document_in_other_bytes_is_a_difference(self):
        path = self.b / "bundles" / NAME
        doc = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(doc, indent=3), encoding="utf-8")
        self.assertEqual(
            self.lines(), ["session p1_s1: bundle differs in its bytes only"]
        )

    def test_a_bundle_that_is_not_json_is_a_difference(self):
        (self.b / "bundles" / NAME).write_text("not json", encoding="utf-8")
        expected = ["session p1_s1: bundle differs, and one is not a JSON object"]
        self.assertEqual(self.lines(), expected)

    def test_a_bundle_only_in_a_is_named(self):
        (self.b / "bundles" / NAME).unlink()
        self.assertEqual(self.lines(), ["session p1_s1: bundle only in A"])

    def test_a_bundle_only_in_b_is_named(self):
        shutil.copyfile(FIXTURE, self.b / "bundles" / "p2_s1.bundle.json")
        self.assertEqual(self.lines(), ["session p2_s1: bundle only in B"])

    def test_a_file_name_that_is_not_a_sessions_is_not_said(self):
        shutil.copyfile(FIXTURE, self.b / "bundles" / f"{MARKER} x.bundle.json")
        self.assertEqual(self.lines(), ["session unnamed: bundle only in B"])

    def test_a_field_name_that_is_not_an_identifier_is_not_said(self):
        self.edit_bundle(self.b, lambda doc: doc.update({MARKER + " x": 1}))
        self.assertEqual(self.lines(), ["session p1_s1: bundle differs: unnamed"])

    def test_a_planted_key_shaped_like_an_identifier_is_not_said(self):
        self.edit_bundle(self.b, lambda doc: doc.update(PlantedKey=1))
        self.assertEqual(self.lines(), ["session p1_s1: bundle differs: unnamed"])

    def test_a_planted_unit_key_is_not_said(self):
        self.edit_bundle(self.b, lambda doc: doc["units"][0].update(PlantedKey=1))
        self.assertEqual(self.lines(), ["session p1_s1 unit 1: unit differs: unnamed"])

    def test_a_missing_key_and_a_null_are_a_difference(self):
        (self.a / "bundles" / NAME).write_text("{}", encoding="utf-8")
        (self.b / "bundles" / NAME).write_text('{"units": null}', encoding="utf-8")
        self.assertEqual(self.lines(), ["session p1_s1: bundle differs: units"])

    def test_a_number_and_a_boolean_are_a_difference(self):
        self.edit_bundle(self.a, lambda doc: doc["units"][0]["extras"].update(n=1))
        self.edit_bundle(self.b, lambda doc: doc["units"][0]["extras"].update(n=True))
        self.assertEqual(self.lines(), ["session p1_s1 unit 1: unit differs: extras"])

    def test_the_command_exits_1_with_one_line_per_difference(self):
        self.edit_bundle(self.b, lambda doc: doc["units"].pop())
        expected = "session p1_s1 unit 6: unit only in A\ndifferences: 1\n"
        self.assertEqual(self.command(), (1, expected, ""))


class Tables(Runs):
    def test_a_changed_cell_names_the_session_the_unit_and_the_column(self):
        self.write_table(self.b, [row(1), row(2, scene=20), row(3)])
        expected = ["session p1_s1 unit 2: table row differs: narrative_scene"]
        self.assertEqual(self.lines(), expected)

    def test_a_row_only_one_side_has_is_named(self):
        self.write_table(self.b, [row(1), row(3)])
        self.assertEqual(self.lines(), ["session p1_s1 unit 2: table row only in A"])

    def test_rows_in_another_order_are_a_difference(self):
        self.write_table(self.b, [row(3), row(2), row(1)])
        self.assertEqual(self.lines(), ["session -: table rows differ in order"])

    def test_a_table_only_one_side_has_is_a_difference(self):
        (self.a / "units.tsv").unlink()
        self.assertEqual(self.lines(), ["session -: table only in B"])

    def test_a_table_that_cannot_be_read_is_a_difference(self):
        (self.b / "units.tsv").write_text("not a table\n", encoding="utf-8")
        expected = ["session -: table differs, and one cannot be read as a table"]
        self.assertEqual(self.lines(), expected)

    def test_a_row_whose_session_is_not_an_identifier_is_not_said(self):
        planted = dict(row(2), participant=MARKER + " x")
        self.write_table(self.b, [row(1), row(2), row(3), planted])
        self.assertEqual(self.lines(), ["session unnamed unit 2: table row only in B"])


class NothingQuoted(Runs):
    """The text a difference is found in is never printed."""

    def test_a_changed_unit_text_in_a_table(self):
        self.write_table(self.b, [row(1), row(2, text=MARKER), row(3)])
        code, out, err = self.command()
        self.assertEqual((code, MARKER in out + err), (1, False))

    def test_a_changed_unit_in_a_bundle(self):
        def change(doc):
            doc["units"][0]["extras"]["note"] = MARKER

        self.edit_bundle(self.b, change)
        code, out, err = self.command()
        self.assertEqual((code, MARKER in out + err), (1, False))


class Refusals(Runs):
    def test_a_run_and_a_directory_of_bundles_are_refused(self):
        code, out, err = self.command(b=self.b / "bundles")
        expected = "refused: one of A and B is a run's output and the other is not\n"
        self.assertEqual((code, out, err), (2, "", expected))

    def test_a_side_that_is_not_a_directory_is_refused(self):
        code, out, err = self.command(b=self.root / "absent")
        expected = (2, "", "refused: A and B must both be directories\n")
        self.assertEqual((code, out, err), expected)


if __name__ == "__main__":
    unittest.main()
