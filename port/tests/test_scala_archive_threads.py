"""Test a Scala-produced hierarchy by querying its occurrences and their independent readings."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from storymodel.hierarchy_threads import ThreadIndex
from storymodel.scala_source_import import _import_source, import_scala_source, verify_scala_source
from storymodel.scala_summary_import import ScalaSummaryImportRequest, import_scala_summaries
from storymodel.serialization import canonical, digest

FIXTURES = Path(__file__).resolve().parents[1] / "evidence/scala-source-import"
ARCHIVE = FIXTURES / "thread-memberships-0.7.0.json"


def auxiliary(wire):
    return [e for e in wire["hierarchy"]["containment"] if e["kind"] != "PrimarySegmentation"]


def test_jvm_membership_keeps_primary_parent_and_queries_both_ends():
    raw = ARCHIVE.read_bytes()
    wire = json.loads(raw)
    source = import_scala_source(raw)
    parents = {s.segment.id: s.target for s in source.summaries.segments}
    direct, derived = sorted(
        auxiliary(wire), key=lambda e: bool(e["meta"]["evidence"][0]["upstream"])
    )
    req = source.thread_request()
    index = ThreadIndex(source.account, req)
    claims = {r.meta.id: r.claim for r in source.threads.records}
    first, second = (claims[e["meta"]["id"]] for e in (direct, derived))
    member = source.bindings.situation_ids[direct["member"]["id"]]
    old_parent = next(
        e["parent"]
        for e in wire["hierarchy"]["containment"]
        if e["kind"] == "PrimarySegmentation" and e["member"] == direct["member"]
    )
    query = index.query(member, "theme")
    assert query.primary_parent == parents[old_parent] != first.parent
    assert [e.claim for e in query.as_member] == [first]
    assert first.parent == parents[direct["parent"]]
    assert first in [e.claim for e in index.query(first.parent).as_parent]
    assert first.weight > 0 and first.evidence and first.status == "surface-explicit"
    assert second.weight == 0 and first.id in second.premises
    assert len(req.memberships) == 2
    assert "hierarchy.auxiliaryMemberships" not in source.archive_only
    assert verify_scala_source(raw, source) == source


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("GoalArc", "goal-arc"),
        ("EntityThread", "entity-thread"),
        ("LocationThread", "location-thread"),
        ("Theme", "theme"),
    ],
)
def test_segment_and_situation_with_the_same_archived_name_keep_distinct_identity(kind, expected):
    wire = json.loads(ARCHIVE.read_bytes())
    # Give the inner scene the same ID as a situation; wire endpoint types still distinguish them.
    segments = wire["graph"]["segments"]
    scene = segments.pop("scene")
    scene["id"] = "condition"
    segments["condition"] = scene
    for edge in wire["hierarchy"]["containment"]:
        if edge["parent"] == "scene":
            edge["parent"] = "condition"
        if edge["member"] == {"type": "Segment", "id": "scene"}:
            edge["member"]["id"] = "condition"
    direct, derived = sorted(
        auxiliary(wire), key=lambda e: bool(e["meta"]["evidence"][0]["upstream"])
    )
    derived["kind"] = kind
    derived["member"] = {"type": "Segment", "id": "condition"}
    direct["parent"] = "condition"
    direct["meta"]["evidence"][0]["upstream"] = ["cause-manner-circumstance"]
    src = import_scala_source(canonical(wire).encode())
    claims = {r.meta.id: r.claim for r in src.threads.records}
    first, second = (claims[e["meta"]["id"]] for e in (direct, derived))
    assert first.member == src.bindings.situation_ids["condition"]
    assert first.parent == second.member
    assert first.premises == (next(c.id for c in src.account.circumstances if c.kind == "manner"),)
    assert second.member == next(
        r.target for r in src.summaries.segments if r.segment.id == "condition"
    )
    assert second.member != first.member and second.kind == expected
    assert [
        r.claim
        for r in ThreadIndex(src.account, src.thread_request())
        .query(second.member, expected)
        .as_member
    ] == [second]


def test_forward_reference_resolves_without_reordering_the_declared_readings():
    wire = json.loads(ARCHIVE.read_bytes())
    edges = wire["hierarchy"]["containment"]
    primary = [e for e in edges if e["kind"] == "PrimarySegmentation"]
    first, dependent = sorted(
        auxiliary(wire), key=lambda e: bool(e["meta"]["evidence"][0]["upstream"])
    )
    edges[:] = [dependent, *primary, first]
    src = import_scala_source(canonical(wire).encode())
    child, basis = src.thread_request().memberships
    assert basis.id in child.premises
    assert [r.meta.id for r in src.threads.records] == [
        dependent["meta"]["id"],
        first["meta"]["id"],
    ]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("absent", "unbound-premises"),
        ("adjudication", "unknown-adjudicator"),
        ("point", "empty-evidence-span"),
    ],
)
def test_held_reading_and_its_dependent_stay_available_for_inspection(change, reason):
    wire = json.loads(ARCHIVE.read_bytes())
    direct = next(e for e in auxiliary(wire) if e["meta"]["status"] == "SurfaceExplicit")
    meta = direct["meta"]
    evidence = meta["evidence"][0]
    if change == "absent":
        evidence["upstream"] = ["unbound"]
    elif change == "adjudication":
        meta["status"] = "HumanAdjudicated"
    else:
        span = evidence["spans"][0]["span"]
        span["end"] = span["start"]
    s = import_scala_source(canonical(wire).encode())
    held = {r.meta.id: r for r in s.threads.records}
    assert held[meta["id"]].reason == reason
    assert all(r.claim is None for r in held.values())
    assert all(r.reason == "unbound-premises" for k, r in held.items() if k != meta["id"])
    assert s.thread_request().memberships == ()
    assert s.archive_only["hierarchy.auxiliaryMemberships"] == 2


@pytest.mark.parametrize(
    "change", ["subject", "parent", "member-kind", "cycle", "duplicate", "stolen-id", "weight"]
)
def test_invalid_archive_edges_cannot_become_live_threads(change):
    wire = json.loads(ARCHIVE.read_bytes())
    direct, dependent = sorted(
        auxiliary(wire), key=lambda e: bool(e["meta"]["evidence"][0]["upstream"])
    )
    if change == "subject":
        direct["member"]["id"] = "missing"
    elif change == "parent":
        direct["parent"] = "missing"
    elif change == "member-kind":
        direct["member"]["type"] = "Unexpected"
    elif change == "cycle":
        direct["meta"]["evidence"][0]["upstream"] = [dependent["meta"]["id"]]
    elif change == "duplicate":
        wire["hierarchy"]["containment"].append(deepcopy(direct))
    elif change == "stolen-id":
        direct["meta"]["id"] = "cause-claim"
    else:
        direct["weight"] = "0x4000000000000000"
    with pytest.raises(ValueError):
        import_scala_source(canonical(wire).encode())


def test_old_source_and_summary_requests_replay_their_original_reader():
    raw = (FIXTURES / "summary-premises-0.7.0.json").read_bytes()
    old = _import_source(raw, "denied", "storymodel.scala-source-import/v4")
    assert (
        digest(old.model_dump(mode="json"))
        == "4a9b28dcd51577b1a1c478c13db6abbf89d87abf1aa93f43492f34463ddd4e8f"
    )
    assert verify_scala_source(raw, old) == old
    with pytest.raises(ValueError, match="recovered threads"):
        old.thread_request()
    wire = json.loads(ARCHIVE.read_bytes())
    auxiliary(wire)[0]["member"]["id"] = "foreign"
    raw = canonical(wire).encode()
    old = _import_source(raw, "denied", "storymodel.scala-source-import/v4")
    assert old.archive_only["hierarchy.auxiliaryMemberships"] == 2
    req = ScalaSummaryImportRequest.for_source(
        old.account, raw, document=old.account.documents[0].id, bind_recovered_premises=True
    )
    v2 = req.model_copy(update={"schema_version": "storymodel.scala-summary-import-request/v2"})
    assert import_scala_summaries(old.account, raw, v2).projection == old.summaries.projection
    with pytest.raises(ValueError):
        import_scala_summaries(old.account, raw, req)
