"""Archive candidates are observations on the producer's axis, including competing readings."""

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest

from storymodel.cli import main
from storymodel.scala_archive_boundaries import inspect_scala_boundaries, verify_scala_boundaries
from storymodel.serialization import canonical

DATA = Path(__file__).resolve().parents[1] / "evidence"
BASE = DATA / "scala-source-import/thread-memberships-0.7.0.json"


def example():
    wire = json.loads(BASE.read_bytes())
    atlas = wire["atlas"]["units"]
    sentence = next(u["id"] for u in atlas if u["kind"] == "Sentence")
    atlas.extend(
        {
            "id": f"clause-{i}",
            "kind": "Clause",
            "ordinal": i - 1,
            "parent": sentence,
            "span": {"start": i - 1, "end": i},
        }
        for i in range(1, 7)
    )
    scene = wire["graph"]["segments"]["scene"]
    rival = deepcopy(scene)
    rival.update(id="other-scene", support=[{"span": {"start": 0, "end": 2}}])
    rival["meta"]["id"] = "other-scene-meta"
    wire["graph"]["segments"]["other-scene"] = rival
    hierarchy = wire["hierarchy"]
    hierarchy["containment"].append(
        {
            "kind": "PrimarySegmentation",
            "member": {"type": "Segment", "id": "other-scene"},
            "parent": "segment-summary-archive:root",
        }
    )
    scene["support"] = [
        {"span": {"start": a, "end": b}} for a, b in ((0, 1), (1, 2), (4, 5), (6, 6))
    ]
    evidence = deepcopy(scene["meta"]["evidence"])
    evidence[0]["upstream"] = ["original-basis"]
    evidence[0]["spans"][0]["unit"] = sentence

    def belief(i, level=1):
        return {
            "afterUnit": f"clause-{i}",
            "level": level,
            "rawScore": -0.5,
            "evidence": deepcopy(evidence),
        }

    hierarchy["boundaryBeliefs"] = [belief(i) for i in range(1, 7)] + [
        belief(2, 2),
        dict(belief(2), calibrated=0.0, rawScore=7.5),
    ]
    return wire


def read(w):
    return inspect_scala_boundaries(canonical(w).encode())


def test_sparse_disjoint_extent_and_overlap_at_the_same_candidate():
    w = example()
    rows = read(w).candidates
    assert [
        (r.after_unit.span.end, r.ending_segments, r.continuing_segments) for r in rows[:6]
    ] == [
        (1, (), ("other-scene", "scene")),
        (2, ("other-scene",), ("scene",)),
        (3, (), ()),
        (4, (), ()),
        (5, ("scene",), ()),
        (6, (), ()),
    ]
    assert rows[6].continuing_segments == ("segment-summary-archive:root",)
    a, b = rows[1], rows[-1]
    assert a.after_unit.id == b.after_unit.id == "clause-2"
    assert (a.raw_score, a.reported_calibrated, b.raw_score, b.reported_calibrated) == (
        -0.5,
        None,
        7.5,
        0.0,
    )
    assert b.evidence[0].upstream == ("original-basis",)
    assert b.evidence[0].spans[0].unit.endswith(":s0")
    assert (b.after_unit.kind, b.after_unit.ordinal) == ("Clause", 1)
    w["hierarchy"]["boundaryBeliefs"].reverse()
    assert read(w).candidates == rows[::-1]


def test_surface_axis_uses_utf16_and_keeps_empty_units():
    w = example()
    source = w["source"]
    # Replace the first two ASCII code units with a single supplementary character.
    text = "𐐀used"
    h = sha256(text.encode()).hexdigest()
    source.update(rawText=text, canonicalText=text, rawChecksum=h, canonicalChecksum=h)
    units = w["atlas"]["units"]
    units[:] = [u for u in units if u["id"] != "clause-1"]
    clause = next(u for u in units if u["id"] == "clause-2")
    clause["span"] = {"start": 2, "end": 2}
    w["graph"]["segments"]["scene"]["support"] = [{"span": {"start": 0, "end": 2}}]
    w["hierarchy"]["boundaryBeliefs"] = [w["hierarchy"]["boundaryBeliefs"][1]]
    (row,) = read(w).candidates
    assert (row.after_unit.span.start, row.after_unit.span.end) == (2, 2)
    assert row.ending_segments == ("other-scene", "scene")
    clause["span"]["start"] = 1
    with pytest.raises(ValueError, match="UTF-16"):
        read(w)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("afterUnit", "unknown"),
        ("level", 0),
        ("level", True),
        ("level", 2**31),
        ("rawScore", "0x7ff0000000000000"),
        ("calibrated", 1.1),
        ("calibrated", True),
        ("evidence", []),
    ],
)
def test_invalid_boundary_records(field, value):
    w = example()
    w["hierarchy"]["boundaryBeliefs"][0][field] = value
    with pytest.raises(ValueError):
        read(w)


@pytest.mark.parametrize(
    "damage",
    [
        "foreign-parent",
        "duplicate-ordinal",
        "mixed-kind",
        "overlap",
        "foreign-evidence",
        "unknown-anchor",
    ],
)
def test_invalid_coordinates_and_evidence(damage):
    w = example()
    u = w["atlas"]["units"][-1]
    e = w["hierarchy"]["boundaryBeliefs"][0]["evidence"][0]
    if damage == "foreign-parent":
        u["parent"] = "missing"
    elif damage == "duplicate-ordinal":
        u["ordinal"] = 0
    elif damage == "mixed-kind":
        u["kind"] = "Unknown"
    elif damage == "overlap":
        u["span"]["start"] = 4
    elif damage == "foreign-evidence":
        e["spans"][0]["unit"] = "missing"
    else:
        e["anchors"] = {}
    with pytest.raises(ValueError):
        read(w)


def test_replay_binds_archive_bytes_and_detects_changed_geometry_and_scores(tmp_path):
    raw = canonical(example()).encode()
    report = inspect_scala_boundaries(raw)
    verify_scala_boundaries(raw, report)
    for changed in (raw + b" ", BASE.read_bytes()):
        with pytest.raises(ValueError, match="replay"):
            verify_scala_boundaries(changed, report)
    row = report.candidates[0]
    forged = report.model_copy(
        update={"candidates": (row.model_copy(update={"raw_score": 0.0}), *report.candidates[1:])}
    )
    with pytest.raises(ValueError, match="replay"):
        verify_scala_boundaries(raw, forged)
    archive, file = tmp_path / "input", tmp_path / "output"
    archive.write_bytes(raw)
    assert main(["inspect-scala-boundaries", str(archive), "--output", str(file)]) != 0
    assert not file.exists()
    assert (
        main(["inspect-scala-boundaries", str(archive), "--allow-export", "--output", str(file)])
        == 0
    )
    assert main(["verify-scala-boundaries", str(archive), str(file)]) == 0
    exported = json.loads(file.read_bytes())
    assert exported == report.model_dump(mode="json")
    del exported["candidates"][0]["ending_segments"]
    file.write_text(json.dumps(exported))
    assert main(["verify-scala-boundaries", str(archive), str(file)]) != 0


def test_empty_archive_has_no_candidates():
    assert inspect_scala_boundaries(BASE.read_bytes()).candidates == ()


def test_pinned_clause_candidates_preserve_producer_scores_and_level_specific_ends():
    raw = (DATA / "scala-source-import/boundary-beliefs-0.7.0.json").read_bytes()
    report = inspect_scala_boundaries(raw)
    assert [
        (
            r.after_unit.ordinal,
            r.after_unit.span.end,
            r.level,
            r.raw_score,
            r.reported_calibrated,
            r.ending_segments,
            r.continuing_segments,
        )
        for r in report.candidates
    ] == [
        (0, 2, 1, 0.25, None, (), ("scene",)),
        (2, 6, 1, 0.875, 0.0, ("scene",), ()),
        (2, 6, 2, 0.625, 0.4, ("segment-summary-archive:root",), ()),
    ]
    verify_scala_boundaries(raw, report)


@pytest.mark.parametrize("version", ["0.5.0", "0.6.0", "0.7.0"])
def test_original_text_codec_editions_keep_their_unit_ids_and_checksums(version):
    raw = (DATA / "scala-summary-import" / f"model-{version}-stated.json").read_bytes()
    original = json.loads(raw)
    original_candidates = inspect_scala_boundaries(raw)
    assert original_candidates.archive_version == version
    assert original_candidates.canonical_sha256 == original["source"]["canonicalChecksum"]
    sentence = next(u for u in original["atlas"]["units"] if u["kind"] == "Sentence")
    segment = original["graph"]["segments"]["segment-summary-archive:root"]
    meta = segment["summary"]["meta"] if version == "0.5.0" else segment["meta"]
    original["hierarchy"]["boundaryBeliefs"] = [
        {
            "afterUnit": sentence["id"],
            "level": 1,
            "evidence": meta["evidence"],
            "rawScore": 0,
        }
    ]
    (candidate,) = read(original).candidates
    assert candidate.after_unit.id == sentence["id"]
    assert candidate.ending_segments == ("segment-summary-archive:root",)
