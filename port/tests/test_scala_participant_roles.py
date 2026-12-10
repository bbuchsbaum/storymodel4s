"""Original entity-role distinctions must survive import and the actual alignment cost."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from storymodel.alignment import align_account
from storymodel.cli import main
from storymodel.local_evidence import LocalEvidenceSpec, RecallSelection, infer_accounts
from storymodel.model import (
    Context,
    Detail,
    Document,
    Entity,
    Event,
    Inventory,
    Participation,
    Recipe,
    Span,
    Support,
    Unit,
)
from storymodel.proposition import CustomParticipantRole
from storymodel.rich_account import RichAccount, pair_rich_accounts
from storymodel.scala_archive_participants import inspect_scala_participants
from storymodel.scala_source_import import _import_source, import_scala_source, verify_scala_source
from storymodel.scala_summary_import import ScalaSummaryImportRequest, import_scala_summaries
from storymodel.serialization import canonical, digest

DIR = Path(__file__).resolve().parents[1] / "evidence/scala-source-import"
FIXTURE = DIR / "participant-roles-0.7.0.json"
EVENT = "segment-summary-archive:event"


def recall(role):
    doc = Document.create("synthetic", "recall", "ambermarker")
    support = Support(document=doc.id, spans=(Span(start=0, end=11),))
    context = Context(kind="narrated", side="recall")
    entity = Entity.create(doc.id, "ambermarker", (support,))
    event = Event(
        side="recall",
        predicate="cause",
        context=context.id,
        evidence=(support,),
        participants=(Participation(entity=entity.id, role=role, evidence=(support,)),),
    )
    unit = Unit(kind="recall", support=support)
    return RichAccount(
        schema_version="storymodel.account/v9",
        documents=(doc,),
        contexts=(context,),
        entities=(entity,),
        events=(event,),
        units=(unit,),
        inventories=(Inventory(unit=unit.id, status="completed"),),
        details=(
            Detail(
                unit=unit.id,
                kind="participant",
                content="ambermarker",
                support=support,
                address="unresolved",
                event=event.id,
            ),
        ),
        recipe=Recipe(name="synthetic", input_sha256=(doc.sha256,)),
        export_permission="allowed",
    )


def test_same_entity_at_different_occurrences_keeps_its_role_in_inference():
    raw = FIXTURE.read_bytes()
    src = import_scala_source(raw, export_permission="allowed")
    ref = inspect_scala_participants(raw)
    assert [(r.situation, r.entity, r.role.value) for r in ref.participants] == [
        (EVENT, "person", "theme"),
        ("outcome", "person", "destination"),
    ]
    assert (
        src.account.schema_version == "storymodel.account/v10" and src.retained_participants == ()
    )
    theme, destination = (src.bindings.situation_ids[k] for k in (EVENT, "outcome"))
    for role, expected in (("theme", (0.0, 0.5)), ("destination", (0.5, 0.0))):
        rec = recall(role)
        spec = LocalEvidenceSpec(
            units=(
                RecallSelection(
                    unit=rec.units[0].id, situation=rec.events[0].id, targets=(theme, destination)
                ),
            ),
            projection=src.summaries.projection.policy,
        )
        run = infer_accounts(src.account, rec, spec)
        costs = {c.target: c.terms["entity"] for c in run.evidence.cells}
        assert (costs[theme], costs[destination]) == expected
        paired = pair_rich_accounts(src.account, rec)
        aligned = align_account(paired)
        # The conservative aligner nominates only the same kind (here, an event).
        (candidate,) = aligned.situations[0].candidates
        assert candidate.source_situation == theme
        assert tuple(m.role for m in candidate.role_matches) == (
            ("theme",) if role == "theme" else ()
        )
    assert verify_scala_source(raw, src, export_permission="allowed") == src
    req = ScalaSummaryImportRequest.for_source(
        src.account, raw, document=src.account.documents[0].id, bind_recovered_premises=True
    )
    assert import_scala_summaries(src.account, raw, req).projection == src.summaries.projection


@pytest.mark.parametrize(
    "role",
    ["Theme", "Stimulus", "Instrument", "Beneficiary", "Source", "Destination", "Cause", "Result"],
)
def test_each_standard_entity_role_is_exact_in_the_live_account(role):
    w = json.loads(FIXTURE.read_bytes())
    w["graph"]["relations"]["participants"][0]["role"] = role
    src = import_scala_source(canonical(w).encode())
    sid = src.bindings.situation_ids[EVENT]
    situation = next(s for s in src.account._situations() if s.id == sid)
    assert [(p.role, p.entity) for p in situation.participants] == [
        (role.lower(), src.bindings.entity_ids["person"])
    ]


@pytest.mark.parametrize(
    ("value", "status", "reason"),
    [
        ("Time", "SurfaceExplicit", "circumstance-role"),
        ("Manner", "SurfaceExplicit", "circumstance-role"),
        (
            {"type": "Custom", "namespace": "test", "label": "theme"},
            "SurfaceExplicit",
            "custom-role",
        ),
        ("Theme", "WorldKnowledgeInferred", "unbound-premises"),
        ("Patient", "Hypothesized", "hypothesized-role"),
        ("Theme", "HumanAdjudicated", "unknown-adjudicator"),
    ],
)
def test_untransferred_readings_preserve_original_entity_and_evidence(value, status, reason):
    w = json.loads(FIXTURE.read_bytes())
    row = w["graph"]["relations"]["participants"][0]
    row["role"] = value
    row["meta"]["status"] = status
    src = import_scala_source(canonical(w).encode())
    (kept,) = src.retained_participants
    assert kept.retention_reason == reason and kept.entity == "person" and kept.situation == EVENT
    assert kept.meta.id == row["meta"]["id"] and kept.meta.evidence
    if isinstance(value, dict):
        assert kept.role == CustomParticipantRole(namespace="test", label="theme")
    assert src.archive_only["graph.relations.participants"] == 1
    event = next(e for e in src.account.events if e.id == src.bindings.situation_ids[EVENT])
    assert event.participants == ()
    assert kept.meta.id not in src.bindings.claim_owners


def test_independent_role_witnesses_do_not_duplicate_a_computational_participant():
    w = json.loads(FIXTURE.read_bytes())
    roles = w["graph"]["relations"]["participants"]
    duplicate = deepcopy(roles[0])
    duplicate["meta"]["id"] = "second-reading"
    duplicate["meta"]["evidence"][0]["id"] = "second-evidence"
    roles[0]["meta"]["evidence"][0]["spans"] = [{"span": {"start": 0, "end": 1}}]
    duplicate["meta"]["evidence"][0]["spans"] = [{"span": {"start": 1, "end": 2}}]
    roles.append(duplicate)
    raw = canonical(w).encode()
    src = import_scala_source(raw)
    assert len(inspect_scala_participants(raw).participants) == 3
    assert src.bindings.claim_owners["second-reading"] == "participant:2"
    assert sum(len(s.participants) for s in src.account._situations()) == 2
    witness = next(s for s in src.account.events if s.id == src.bindings.situation_ids[EVENT])
    assert witness.participants[0].evidence[0].spans == (Span(start=0, end=2),)
    duplicate["meta"]["id"] = roles[0]["meta"]["id"]
    with pytest.raises(ValueError, match="duplicate"):
        import_scala_source(canonical(w).encode())


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        ("SurfaceExplicit", "has-upstream-premises"),
        ("WorldKnowledgeInferred", "status-not-surface-explicit"),
    ],
)
def test_role_with_a_cited_premise_preserves_the_dependency_outside_live_scoring(status, reason):
    wire = json.loads(FIXTURE.read_bytes())
    role = wire["graph"]["relations"]["participants"][0]
    premise = wire["graph"]["situations"][role["situation"]]["node"]["meta"]["id"]
    role["meta"]["status"] = status
    role["meta"]["evidence"][0]["upstream"] = [premise]
    src = import_scala_source(canonical(wire).encode())
    (retained,) = src.retained_participants
    assert retained.retention_reason == reason
    assert retained.meta.evidence[0].upstream == (premise,)
    event = next(e for e in src.account.events if e.id == src.bindings.situation_ids[EVENT])
    assert event.participants == ()


def test_legacy_source_reader_keeps_its_role_boundary_and_receipt_hash():
    oldraw = (DIR / "thread-memberships-0.7.0.json").read_bytes()
    old = _import_source(oldraw, "denied", "storymodel.scala-source-import/v5")
    assert (
        digest(old.model_dump(mode="json"))
        == "5e2881df67b604f3d73243e7e705aafb1ba87a6d5a96ed91a065e694f9effa8f"
    )
    assert verify_scala_source(oldraw, old) == old
    with pytest.raises(ValueError, match="participant role has no live"):
        _import_source(FIXTURE.read_bytes(), "denied", "storymodel.scala-source-import/v5")


def test_participant_report_cli_replays_original_snapshot(tmp_path):
    out = tmp_path / "roles"
    assert main(["inspect-scala-participants", str(FIXTURE), "--output", str(out)]) != 0
    assert not out.exists()
    assert (
        main(["inspect-scala-participants", str(FIXTURE), "--allow-export", "--output", str(out)])
        == 0
    )
    assert main(["verify-scala-participants", str(FIXTURE), str(out)]) == 0
    wire = json.loads(out.read_bytes())
    wire["participants"][0]["role"] = "patient"
    out.write_text(json.dumps(wire))
    assert main(["verify-scala-participants", str(FIXTURE), str(out)]) != 0
