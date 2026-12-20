"""Disagreements must stop the export before a single table is published."""
from collections import Counter
import copy
import json
from pathlib import Path
import tempfile
import unittest

from test_detail_account import fixture, encoded
import detail_account
import detail_views as views


def bundle(doc, edit=None):
    parent = encoded(doc) + b"\n"
    projected = views.derive(doc, detail_account.sha(parent))
    if edit:
        edit(projected)
    return encoded(dict(schema=views.SCHEMA, account=doc, views=projected)) + b"\n"


class IndependentViews(unittest.TestCase):
    def setUp(self):
        self.doc = fixture()
        self.v = views.derive(self.doc, "a" * 64)

    def test_unit_absence_partial_zero_and_counts_are_distinct(self):
        _, v = views.decode(bundle(self.doc), encoded(self.doc) + b"\n")
        units = v["recall"]["units"]
        self.assertEqual([u["admitted"] for u in units], [3, 3, 2, None, 0, 2, None, None])
        self.assertEqual(len(units[1]["refusals"]), 1)
        self.assertIsNone(units[3]["refusals"])
        self.assertEqual(units[4]["refusals"], [])
        self.assertEqual(v["recall"]["policies"][views.NOVEL],
                         dict(counts=dict(internal=6, external=2, excluded=2, unresolved=0),
                              denominator=8, fractionInternal=0.75))
        self.assertEqual(len(v["correspondence"]), 10)
        self.assertEqual(v["coverage"]["states"], {"present": 1, views.NEGATIVE: 1})

    def test_fidelity_does_not_classify_content(self):
        for b in self.doc["bindings"]:
            b["members"][0].update(grade="misread")
        changed = views.derive(self.doc, "b" * 64)
        self.assertEqual(changed["recall"], self.v["recall"])
        self.assertEqual(changed["coverage"]["rows"][1]["state"], views.UNCLEAR)
        for address in ("extended", "repeated", "unresolved"):
            a = dict(address=address, kind="event", discourse="content")
            self.assertEqual(views.bucket(a, views.NOVEL), "unresolved")

    def test_missing_assessment_and_exclusion(self):
        row = dict(eligible=True, available=True)
        empty = dict(status="unavailable", grade=None, kind="single", alternative=False)
        yes = dict(status="completed", grade="supported", kind="joint", alternative=False)
        either = dict(yes, alternative=True)
        broad = dict(yes, kind="broad")
        for ms, expected in (([], views.NEGATIVE), ([either], "uncertain"),
                             ([broad], "uncertain"), ([empty, either], views.UNCLEAR),
                             ([broad, empty, yes], "present")):
            self.assertEqual(views.decision(row, ms, True), expected)
        self.assertEqual(views.decision(row, [], False), views.UNCLEAR)
        self.assertEqual(views.decision(dict(row, available=False), [], True), views.UNCLEAR)
        self.assertEqual(views.decision(dict(row, eligible=False), [], True), "excluded")

    def test_unassessed_session_has_no_rate(self):
        for b in self.doc["bindings"]:
            b.update(referenceStatus="failed")
            b["members"][0].update(kind="no-outcome", actor="unresolved", rows=[],
                                   status="refused", grade=None)
        files = views.tables([views.decode(bundle(self.doc))])
        receipt = json.loads(files["receipt.json"])
        self.assertIsNone(receipt["presentPerAssessable"])
        self.assertEqual(receipt["assessableRowSessions"], 0)
        self.assertEqual(receipt["eligibleRowSessions"], 2)
        self.assertEqual(len(files["correspondence.jsonl"].splitlines()), 10)

    def visit(self, participant, session, change=None):
        other = copy.deepcopy(self.doc)
        other["study"]["provenance"].update(participant=participant, session=session)
        if change:
            change(other)
        other["studySha256"] = detail_account.sha(encoded(other["study"]) + b"\n")
        return bundle(other)

    def test_separate_people_and_visits(self):
        items = [views.decode(raw) for raw in
                 (bundle(self.doc), self.visit("p", "second"), self.visit("z", "first"))]
        tables = views.tables(items)
        first, last = [json.loads(x) for x in tables["source.jsonl"].splitlines()]
        receipt = json.loads(tables["receipt.json"])
        self.assertEqual(receipt["participantAggregation"], "distinct-person-any-visit/v1")
        self.assertEqual(receipt["rateAggregation"], "present-per-assessable-row-session/v1")
        self.assertEqual(receipt["participants"], 2)
        self.assertEqual(receipt["presentRowSessions"], 3)
        self.assertEqual(receipt["assessableRowSessions"], 6)
        self.assertEqual(receipt["presentPerAssessable"], 0.5)
        digest = detail_account.sha(views.encoded(receipt["producer"]))
        self.assertEqual(receipt["producerSha256"], digest)
        for name in receipt["files"]:
            for row in tables[name].splitlines():
                self.assertEqual(json.loads(row)["producerSha256"], digest)
        self.assertEqual(first["present"], [])
        self.assertTrue(all(x["unbound"] for x in first["sessions"]))
        self.assertEqual(last["present"], ["p", "z"])
        self.assertEqual(last["citedByGrade"], {"supported": ["p", "z"]})
        self.assertEqual(len(last["sessions"]), 3)
        self.assertEqual(last["sessions"][0]["citationCounts"], {"supported": 10})

    def test_same_packet_cannot_pool_different_producer_conditions(self):
        def condition(d):
            # Change both the condition and its dependent policy names. Each input is valid.
            study = encoded(d["study"])
            d["study"] = json.loads(study.replace(b"synthetic-scene", b"other-rendering"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = bundle(self.doc)
            (root / "one.detail.json").write_bytes(original)
            second = root / "two.detail.json"
            second.write_bytes(self.visit("q", "first"))
            good = views.load_set(root)
            self.assertEqual(len(good), 2)
            self.assertEqual(json.loads(views.tables(good)["receipt.json"])["participants"], 2)
            bad = self.visit("q", "first",
                             lambda d: d["study"]["provenance"]["segmentation"].update(recipe="other"))
            with self.assertRaisesRegex(ValueError, "segmentation"):
                views.decode(bad)
            for change in (condition,
                           lambda d: d["study"]["provenance"].update(manifestSha256="a" * 64),
                           lambda d: d["study"]["detail"]["provenance"].update(model="other"),
                           lambda d: d["study"]["detail"]["provenance"].update(promptRecipe="other"),
                           lambda d: d["provenance"].update(model="other"),
                           lambda d: d["provenance"].update(systemSha256="b" * 64)):
                raw = self.visit("q", "first", change)
                second.write_bytes(raw)
                pairs = [views.decode(original), views.decode(raw)]
                self.assertEqual(pairs[0][1]["source"], pairs[1][1]["source"])
                with self.assertRaisesRegex(ValueError, "incompatible producer"):
                    views.load_set(root)
                with self.assertRaisesRegex(ValueError, "incompatible producer"):
                    views.tables(pairs)

    def test_unavailable_is_not_zero_and_true_is_not_one(self):
        for edit in (lambda v: v["recall"]["units"][3].update(admitted=0),
                     lambda v: v["coverage"]["rows"][0].update(row=True),
                     lambda v: v["coverage"]["rows"][0].update(state="present"),
                     lambda v: v["correspondence"].pop(),
                     lambda v: v["correspondence"][0].update(member=1),
                     lambda v: v.update(weights=[1]),
                     lambda v: v.update(identity=dict(participant="other", session="trial"))):
            with self.assertRaisesRegex(ValueError, "projections disagree"):
                views.decode(bundle(self.doc, edit))

    def test_ambiguous_bytes_parent_mismatch_and_duplicate_visits(self):
        raw = bundle(self.doc)
        for invalid in (raw.replace(b'"views":', b'"views":false,"views":', 1),
                        raw.replace(b'"eligible":2', b'"eligible":2,"eligible":2', 1),
                        raw + b"null"):
            with self.assertRaises(ValueError):
                views.decode(invalid)
        with self.assertRaisesRegex(ValueError, "different saved account"):
            views.decode(raw, b"other")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "a.detail.json").write_bytes(raw)
            (path / "b.detail.json").write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "repeated participant"):
                views.load_set(path)

    def test_fileset_and_atomic_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            d, a, out = path / "bundles", path / "accounts", path / "tables"
            d.mkdir()
            a.mkdir()
            (d / "a.detail.json").write_bytes(bundle(self.doc))
            with self.assertRaisesRegex(ValueError, "account set"):
                views.load_set(d, a)
            (a / "a.account.json").write_bytes(encoded(self.doc) + b"\n")
            outputs = views.tables(views.load_set(d, a))
            views.publish(out, outputs)
            with self.assertRaisesRegex(ValueError, "output exists"):
                views.publish(out, {"receipt.json": b"bad"})
            self.assertEqual((out / "receipt.json").read_bytes(), outputs["receipt.json"])
            rows = (out / "correspondence.jsonl").read_bytes().splitlines()
            self.assertEqual(Counter(json.loads(row)["kind"] for row in rows), {"single": 10})


if __name__ == "__main__":
    unittest.main()
