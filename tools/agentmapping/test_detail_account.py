"""Portable account reader controls. Uses an already admitted synthetic study."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import detail_account as reader


FIXTURE = (Path(__file__).resolve().parents[2] /
           "pipeline/src/test/resources/agentmapping/detail-bundle/synthetic.bundle.json")


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def fixture():
    study = json.loads(FIXTURE.read_bytes())
    source = study["source"]
    identifier = reader.address("cast", "test", "a")
    rows, recorded = [], []
    digest = "1" * 64
    for n in (1, 2):
        rid = reader.address("source-row", digest, n)
        rows.append(dict(row=n, id=rid, eligible=True, available=True))
        recorded.append(dict(row=n, id=rid, participants=[dict(cast=identifier)], speakers=[],
                             action=dict(column="action", row=n)))
    record = dict(schemaVersion="source-cast-record/v1", annotationSha256=digest,
                  labelsSha256=digest, rows=recorded, columns=dict(action="action"),
                  film="test", cast=[dict(id=identifier, label="A", kind="character")],
                  refusals=[])
    packet = dict(schema="annotation-packet/v1", artifact=source["artifact"],
                  representation=source["representation"], access="local-pinned-annotation-only",
                  actionComparison="trim-ascii-control-and-space/v1", context="NarratedWorld",
                  rows=rows, record=record, collection=None)
    provenance = dict(protocol="detail-binding/v1", search=reader.SEARCH,
                      provider=study["provenance"]["provider"], model="dummy", modelCalls=0,
                      interpretation="referent", grain="annotation-row", indexSha256=digest,
                      systemSha256=digest, chunks=[dict(lo=1, hi=10, promptSha256=digest,
                                                        replySha256=digest, key=digest)])
    bindings = []
    for u in study["detail"]["units"]:
        for atom in u.get("atoms", []):
            actor = (dict(role="participant", row=2, id=identifier)
                     if atom["kind"] == "participant" else "none")
            member = dict(kind="single", rows=[2], actor=actor, context="NarratedWorld",
                          status="completed", grade="supported", severity=None, reason="test")
            bindings.append(dict(atom=atom["id"], i=len(bindings) + 1, allowed=[2],
                                 referenceStatus="attempted", members=[member]))
    return dict(schema=reader.SCHEMA, studySha256=reader.sha(encoded(study) + b"\n"), study=study,
                packetSha256=reader.sha(encoded(packet)), packet=packet, provenance=provenance,
                bindings=bindings)


class IndependentReader(unittest.TestCase):
    def test_closed_recipe_and_system_are_inseparable(self):
        original = fixture()
        reader.check(original)
        new = copy.deepcopy(original)
        new["provenance"].update(promptRecipe="detail-binding-prompt/v2",
                                 systemSha256="de12d87d05ab00d29105cc3ad692a973c47a63a926f0ad7511a5dd9d47431e3d")
        reader.check(new)
        for field, value in (("promptRecipe", "unknown"), ("systemSha256", "1" * 64),
                             ("promptRecipe", None)):
            bad = copy.deepcopy(new)
            if value is None:
                del bad["provenance"][field]
            else:
                bad["provenance"][field] = value
            with self.assertRaisesRegex(ValueError, "recipe"):
                reader.check(bad)

    def test_all_partial_atoms_and_cast_citations(self):
        d = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "account"
            p.write_bytes(encoded(d) + b"\n")
            report = reader.summary(reader.load(p))
            self.assertEqual(report["atoms"], 10)
            self.assertEqual(report["casts"], 2)
            p.write_bytes(encoded(d).replace(b'"film":"test"', b'"film":"else"') + b"\n")
            with self.assertRaises(ValueError):
                reader.load(p)

    def test_no_duplicate_keys_or_second_json_value(self):
        raw = encoded(fixture()) + b"\n"
        for data in (raw + b"{}", raw.replace(b'"i":1,', b'"i":1,"i":1,', 1)):
            with self.assertRaises(ValueError):
                reader.unpack(data)

    def test_wrong_row_actor_scope_and_fidelity(self):
        base = fixture()
        for edit in (dict(rows=[1]), dict(actor="none"), dict(rows=[True]),
                     dict(actor=dict(role="speaker", row=2, id=reader.address("cast", "test", "a"))),
                     dict(context="Speech"), dict(status="pending"), dict(grade="invented"),
                     dict(kind="joint"), dict(grade="gist-detail-error"), dict(accepted=True)):
            trial = copy.deepcopy(base)
            trial["bindings"][0]["members"][0].update(edit)
            with self.assertRaises(ValueError, msg=str(edit)):
                reader.check(trial)

    def test_repeated_hypothesis_universe_and_receipt(self):
        for mutation in ("alternative", "atom", "receipt", "row", "unavailable", "scope"):
            doc = fixture()
            first = doc["bindings"][0]
            if mutation == "alternative":
                first["members"] *= 2
            elif mutation == "atom":
                doc["bindings"].pop()
            elif mutation == "receipt":
                doc["provenance"]["chunks"][0]["lo"] = 2
            elif mutation == "row":
                doc["packet"]["rows"].pop()
            elif mutation == "unavailable":
                doc["packet"]["rows"][0]["available"] = False
            else:
                first["allowed"] = [1, 2]
            with self.assertRaises(ValueError, msg=mutation):
                reader.check(doc)


if __name__ == "__main__":
    unittest.main()
