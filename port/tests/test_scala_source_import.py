"""Evidence for archive-built accounts through normal Python inference and CLI replay."""

import json
import math
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest
from test_local_evidence import rich
from test_segment_summaries import account as recall_account
from test_segment_summaries import spec

from storymodel.cli import main
from storymodel.local_evidence import LocalEvidenceSpec, RecallSelection, infer_accounts
from storymodel.scala_source_import import (
    ScalaSourceImport,
    _import_source,
    import_scala_source,
    verify_scala_source,
)
from storymodel.serialization import canonical
from storymodel.source_transitions import TransitionWeights

FIXTURES = Path(__file__).resolve().parents[1] / "evidence/scala-summary-import"
STATED = FIXTURES / "model-0.7.0-stated.json"
ROOT = "segment-summary-archive:root"
WORLD = "segment-summary-archive:world"
EVENT = "segment-summary-archive:event"


def rich_wire():
    """The pinned Scala validator and canonical writer produced this two-situation archive."""
    return json.loads((FIXTURES.parent / "scala-source-import/source-0.7.0.json").read_bytes())


def temporal_wire(kind, context=WORLD, *, status="SurfaceExplicit", upstream=()):
    w = rich_wire()
    w["graph"]["situations"]["condition"]["node"]["context"] = WORLD
    meta = deepcopy(w["hierarchy"]["containment"][0]["meta"])
    meta.update(id="ordering", status=status)
    meta["evidence"][0].update(id="ordering-basis", upstream=list(upstream))
    w["graph"]["relations"]["temporal"] = [
        {"from": EVENT, "relation": kind, "to": "condition", "context": context, "meta": meta}
    ]
    return w


@pytest.mark.parametrize(
    ("kind", "canonical_kind", "reverse"),
    [
        ("Before", "before", False),
        ("After", "before", True),
        ("MetBy", "meets", True),
        ("OverlappedBy", "overlaps", True),
        ("StartedBy", "starts", True),
        ("FinishedBy", "finishes", True),
        ("Contains", "contains", False),
        ("During", "during", False),
        ("Starts", "starts", False),
        ("Finishes", "finishes", False),
        ("Overlaps", "overlaps", False),
        ("Meets", "meets", False),
        ("Unclear", "unclear", None),
        ("Equal", "equal", None),
    ],
)
def test_temporal_vocabulary_preserves_exact_meaning(kind, canonical_kind, reverse):
    result = import_scala_source(canonical(temporal_wire(kind)).encode())
    (t,) = result.account.temporal_relations
    a, b = (result.bindings.situation_ids[k] for k in (EVENT, "condition"))
    expected = sorted((a, b)) if reverse is None else (b, a) if reverse else (a, b)
    assert (t.source, t.target, t.relation) == (*expected, canonical_kind)
    assert t.status == "surface-explicit" and t.evidence
    assert result.bindings.claim_owners["ordering"] == "temporal:" + t.id
    assert result.bindings.claim_metadata["ordering"].credence.raw.value == 1.0
    directions = {
        (e.source, e.target) for e in result.summaries.projection.edges if e.layer == "world-time"
    }
    assert directions == (
        {(t.source, t.target)} if canonical_kind in ("before", "meets") else set()
    )


def test_hypothetical_chronology_keeps_context_and_bound_upstream():
    w = temporal_wire(
        "Before", "possible", status="LinguisticallyEntailed", upstream=("event-claim",)
    )
    del w["graph"]["relations"]["temporal"][0]["meta"]["evidence"][0]["spans"]
    result = import_scala_source(canonical(w).encode())
    (t,) = result.account.temporal_relations
    assert t.premises == (result.bindings.situation_ids[EVENT],)
    assert t.status == "linguistically-entailed" and t.evidence == ()
    assert t.context == result.bindings.context_ids["possible"]
    assert not any(e.layer == "world-time" for e in result.summaries.projection.edges)


def test_archive_order_does_not_change_the_premises_of_a_temporal_claim():
    w = temporal_wire("Before")
    edges = w["graph"]["relations"]
    first = edges["temporal"][0]
    cause_meta = deepcopy(first["meta"])
    cause_meta["id"] = "cause-claim"
    edges["causal"] = [
        {"cause": EVENT, "effect": "condition", "relation": "Causes", "meta": cause_meta}
    ]
    derived = deepcopy(first)
    derived["context"] = "possible"
    derived["meta"].update(id="conclusion", status="LinguisticallyEntailed")
    derived["meta"]["evidence"][0] = dict(
        id="derived-basis",
        upstream=["ordering", "cause-claim", "state-claim"],
        extractor="fixture",
        stage="synthetic",
    )
    edges["temporal"] = [derived, first]
    result = import_scala_source(canonical(w).encode())
    conclusion, premise = result.account.temporal_relations
    (causal,) = result.account.relations
    assert set(conclusion.premises) == {
        premise.id,
        causal.id,
        result.bindings.situation_ids["condition"],
    }
    first["meta"]["evidence"][0]["upstream"] = ["conclusion"]
    with pytest.raises(ValueError, match="cycl"):
        import_scala_source(canonical(w).encode())


def test_jvm_archive_changes_transition_odds_in_two_unit_recall():
    raw = (FIXTURES.parent / "scala-source-import/relations-0.7.0.json").read_bytes()
    source = import_scala_source(raw)
    archive = json.loads(raw)["graph"]["relations"]
    (before,) = archive["temporal"]
    (cause,) = (row for row in archive["causal"] if row["relation"] == "Causes")
    ids = source.bindings.situation_ids
    assert (before["from"], before["relation"], before["to"]) == ("condition", "Before", EVENT)
    assert (cause["cause"], cause["effect"], cause["meta"]["status"]) == (
        EVENT,
        "outcome",
        "SurfaceExplicit",
    )
    world_pair = ids["condition"], ids[EVENT]
    causal_pair = ids[EVENT], ids["outcome"]
    (live_cause,) = source.account.relations
    assert source.bindings.claim_owners[cause["meta"]["id"]] == "causal:" + live_cause.id
    recall = rich("recall", "AA BB", (("recall", 0, 2, None), ("recall", 3, 5, None)), ())
    nominations = tuple(ids.values())
    request = LocalEvidenceSpec(
        units=tuple(RecallSelection(unit=u.id, targets=nominations) for u in recall.units),
        projection=source.summaries.projection.policy,
        transitions=TransitionWeights(
            theta={"world-time-successor": math.log(2), "cause-to-effect": math.log(3)}
        ),
    )
    sequence = infer_accounts(source.account, recall, request).evidence.sequence
    diagnostics = {(d.source, d.target): d for d in sequence.diagnostics}
    first, second = sequence.request.rows
    (step,) = sequence.request.transitions
    probabilities = {(e.from_state, e.to_state): e.probability for e in step.edges}
    for (a, b), odds in ((world_pair, 2), (causal_pair, 3)):
        assert diagnostics[a, b].score == pytest.approx(math.log(odds))
        start = next(c.state for c in first.costs if c.state.anchor == a)
        stay = next(c.state for c in second.costs if c.state.anchor == a)
        move = next(c.state for c in second.costs if c.state.anchor == b)
        assert probabilities[start.id, move.id] / probabilities[start.id, stay.id] == pytest.approx(
            odds
        )


@pytest.mark.parametrize("damage", ["endpoint", "context", "status", "premise", "relation", "id"])
def test_invalid_temporal_claim_refuses_import(damage):
    w = temporal_wire("Before")
    t = w["graph"]["relations"]["temporal"][0]
    if damage == "endpoint":
        t["to"] = "absent"
    elif damage == "context":
        w["graph"]["situations"]["condition"]["node"]["context"] = "possible"
    elif damage == "status":
        t["meta"]["status"] = "StructurallyDerived"
        t["meta"]["evidence"][0]["upstream"] = ["event-claim"]
    elif damage == "premise":
        t["meta"]["evidence"][0]["upstream"] = ["absent"]
    elif damage == "relation":
        t["relation"] = "SometimesAfter"
    else:
        t["meta"]["id"] = "state-claim"
    with pytest.raises(ValueError):
        import_scala_source(canonical(w).encode())


@pytest.mark.parametrize(
    ("kind", "status", "cross_context", "upstream", "reason"),
    [
        ("Enables", "SurfaceExplicit", False, [], "relation-not-causes"),
        ("Prevents", "SurfaceExplicit", False, [], "relation-not-causes"),
        ("Terminates", "SurfaceExplicit", False, [], "relation-not-causes"),
        ("Causes", "Hypothesized", False, [], "status-not-surface-explicit"),
        ("Causes", "SurfaceExplicit", True, [], "cross-context"),
        ("Causes", "SurfaceExplicit", False, ["state-claim"], "has-upstream-premises"),
    ],
)
def test_retained_causal_claim_cannot_acquire_an_unqualified_transition(
    kind, status, cross_context, upstream, reason
):
    w = rich_wire()
    if not cross_context:
        w["graph"]["situations"]["condition"]["node"]["context"] = WORLD
    meta = deepcopy(w["hierarchy"]["containment"][0]["meta"])
    meta.update(id="link", status=status)
    meta["evidence"][0].update(id="link-basis", upstream=upstream)
    w["graph"]["relations"]["causal"] = [
        {"cause": EVENT, "effect": "condition", "relation": kind, "meta": meta}
    ]
    raw = canonical(w).encode()
    result = import_scala_source(raw)
    assert not result.account.relations
    (record,) = result.retained_causal
    assert (record.cause, record.effect, record.relation, record.reason) == (
        EVENT,
        "condition",
        kind,
        reason,
    )
    assert record.meta.id == "link" and record.meta.evidence[0].upstream == tuple(upstream)
    assert record.meta.provenance.config_hash == meta["provenance"]["configHash"]
    assert result.archive_only["graph.relations.causal"] == 1
    assert not any(e.layer == "causal" for e in result.summaries.projection.edges)
    assert verify_scala_source(raw, result) == result
    with pytest.raises(ValueError, match="replay"):
        verify_scala_source(raw, result.model_copy(update={"retained_causal": ()}))


def test_retained_claim_cannot_shadow_a_primary_claim():
    w = rich_wire()
    meta = w["hierarchy"]["containment"][0]["meta"]
    w["graph"]["relations"]["causal"] = [
        {"cause": EVENT, "effect": "condition", "relation": "Prevents", "meta": meta}
    ]
    with pytest.raises(ValueError, match="duplicate"):
        import_scala_source(canonical(w).encode())


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("model-*.json")), ids=lambda p: p.stem)
def test_scala_writers_build_an_account_for_two_independent_recalls(path):
    archive = path.read_bytes()
    result = import_scala_source(archive)
    assert result.account.export_permission == "denied"
    assert result.account.documents[0].text == "anchor"
    assert result.summaries.archive_sha256 == sha256(archive).hexdigest()
    assert result.archive_only == {}
    (event,) = result.account.events
    assert event.id == result.bindings.situation_ids[EVENT]
    assert event.context == result.bindings.context_ids[WORLD]
    (record,) = result.summaries.segments
    assert record.segment.id == ROOT and record.matching == "explicit"
    policy = result.summaries.projection.policy
    before = result.account.model_dump_json()
    for term in ("violetmarker", "anchor"):
        recall = recall_account("recall", term)
        matched = infer_accounts(result.account, recall, spec(recall, policy))
        nominations = {c.target for c in matched.evidence.retrieval[0].nominations}
        assert (record.target in nominations) == (term == "anchor" or path.stem.endswith("-stated"))
    assert result.account.model_dump_json() == before
    saved = ScalaSourceImport.model_validate_json(result.model_dump_json())
    assert verify_scala_source(archive, saved) == result


def test_context_state_agent_and_hierarchy_keep_distinct_identities_and_extents():
    result = import_scala_source(
        (FIXTURES.parent / "scala-source-import/source-0.7.0.json").read_bytes()
    )
    (event,) = result.account.events
    (state,) = result.account.states
    assert event.participants == ()
    (agent,) = result.retained_participants
    assert (agent.role, agent.entity, agent.situation, agent.meta.status) == (
        "agent",
        "person",
        EVENT,
        "hypothesized",
    )
    assert (state.polarity, state.modality, state.predicate) == (
        "negative",
        "possible",
        "ambermarker",
    )
    assert event.context == result.bindings.context_ids[WORLD]
    assert state.context == result.bindings.context_ids["possible"] != event.context
    groups = {row.segment.id: row.target for row in result.summaries.segments}
    assert groups[ROOT] != groups["scene"]
    projection = result.summaries.projection
    nodes = {node.anchor: node for node in projection.nodes}
    assert nodes[event.id].parent == nodes[state.id].parent == groups["scene"]
    assert nodes[groups["scene"]].parent == groups[ROOT]
    assert projection.policy.summaries.entries[groups["scene"]].reason == "not-accepted"
    assert projection.policy.summaries.entries[groups[ROOT]].text == "violetmarker"
    for supports in projection.policy.hierarchy.group_supports.values():
        assert [(s.start, s.end) for s in supports[0].spans] == [(0, 6)]
    assert len(result.primary_membership) == 3


@pytest.mark.parametrize(
    "damage",
    [
        "foreign-context",
        "unknown-event-polarity",
        "unparented",
        "double-membership",
        "foreign-segment",
        "narrow-parent",
        "occurrence-collision",
    ],
)
def test_lost_context_membership_or_occurrence_refuses_the_whole_construction(damage):
    w = rich_wire()
    graph = w["graph"]
    edges = w["hierarchy"]["containment"]
    event = graph["situations"][EVENT]["node"]
    if damage == "foreign-context":
        event["context"] = "foreign"
    elif damage == "unknown-event-polarity":
        event["polarity"] = "Never"
    elif damage == "unparented":
        edges.pop(0)
    elif damage == "double-membership":
        edges.append(dict(edges[0], parent=ROOT))
    elif damage == "foreign-segment":
        edges[0]["parent"] = "foreign"
    elif damage == "narrow-parent":
        graph["segments"]["scene"]["support"] = [{"span": {"start": 0, "end": 2}}]
    else:
        clone = deepcopy(graph["situations"]["condition"])
        clone["node"]["id"] = "different-occurrence"
        clone["node"]["meta"]["id"] = "other-meta"
        graph["situations"]["different-occurrence"] = clone
        edges.append(dict(edges[0], member={"type": "Situation", "id": "different-occurrence"}))
    with pytest.raises(ValueError):
        import_scala_source(canonical(w).encode())


def test_v4_unmapped_relation_layers_are_visible_and_replay_checks_receipt():
    w = rich_wire()
    edge = w["hierarchy"]["containment"][0]
    w["hierarchy"]["containment"].append(dict(edge, kind="Theme"))
    w["graph"]["relations"]["goals"] = [
        {
            "from": EVENT,
            "to": "condition",
            "relation": "Motivates",
            "meta": dict(edge["meta"], id="goal-claim"),
        }
    ]
    raw = canonical(w).encode()
    # v4 counted auxiliary edges without decoding their claim identities.
    with pytest.raises(ValueError, match="duplicate claim ID"):
        import_scala_source(raw)
    result = _import_source(raw, "denied", "storymodel.scala-source-import/v4")
    assert result.archive_only == {
        "graph.relations.goals": 1,
        "hierarchy.auxiliaryMemberships": 1,
        "trajectory.steps": 1,
    }
    assert result.account.temporal_relations == ()
    with pytest.raises(ValueError, match="replay"):
        verify_scala_source(raw, result.model_copy(update={"archive_only": {}}))
    with pytest.raises(ValueError, match="replay"):
        verify_scala_source(raw + b" ", result)


def test_v1_receipt_replays_its_original_coverage_even_with_unread_temporal_data(tmp_path):
    wire = rich_wire()
    edge = wire["hierarchy"]["containment"][0]
    wire["graph"]["relations"]["temporal"] = [
        {
            "from": EVENT,
            "to": "condition",
            "relation": "Before",
            "meta": dict(edge["meta"], id="old-ignored"),
        }
    ]
    raw = canonical(wire).encode()
    legacy = _import_source(raw, "allowed", "storymodel.scala-source-import/v1")
    saved = canonical(legacy.model_dump(mode="json"))
    # Recorded from the v1 implementation at f04cb18b0, before adding the v2 reader.
    assert (
        sha256(saved.encode()).hexdigest()
        == "5292662751c719329b3916c6821da8733dc20967e494eb08c6a18167bd235190"
    )
    archive, receipt = tmp_path / "archive.json", tmp_path / "receipt.json"
    archive.write_bytes(raw)
    receipt.write_text(saved)
    assert main(["verify-scala-source", str(archive), str(receipt)]) == 0
    with pytest.raises(ValueError, match="context"):
        import_scala_source(raw)


def test_cli_exports_the_replayed_account_and_policy(tmp_path, capsys):
    result = tmp_path / "import.json"
    assert main(["import-scala-source", str(tmp_path / "absent")]) != 0
    assert "--allow-export" in capsys.readouterr().err
    results = {}
    for part in ("result", "account", "projection"):
        path = result if part == "result" else tmp_path / (part + ".json")
        assert (
            main(
                [
                    "import-scala-source",
                    str(STATED),
                    "--allow-export",
                    "--part",
                    part,
                    "--output",
                    str(path),
                ]
            )
            == 0
        )
        results[part] = json.loads(path.read_text())
    assert results["account"] == results["result"]["account"]
    assert results["projection"] == results["result"]["summaries"]["projection"]["policy"]
    assert main(["verify-scala-source", str(STATED), str(result)]) == 0
    results["result"]["primary_membership"] = []
    result.write_text(json.dumps(results["result"]))
    assert main(["verify-scala-source", str(STATED), str(result)]) != 0


@pytest.mark.parametrize(
    "corruption",
    [
        "stolen-id",
        "foreign-premise",
        "cycle",
        "bare-inference",
        "point-explicit",
        "unattributed-human",
    ],
)
def test_live_claims_cannot_borrow_another_identity_or_assume_an_unbound_basis(corruption):
    wire = rich_wire()
    event = wire["graph"]["situations"][EVENT]["node"]["meta"]
    if corruption == "stolen-id":
        event["id"] = wire["graph"]["segments"][ROOT]["meta"]["id"]
    elif corruption == "foreign-premise":
        event["evidence"][0]["upstream"] = ["absent"]
    elif corruption == "cycle":
        event["evidence"][0]["upstream"] = [event["id"]]
    elif corruption == "bare-inference":
        event["status"] = "StructurallyDerived"
    elif corruption == "point-explicit":
        event["status"] = "SurfaceExplicit"
        event["evidence"][0].update(
            spans=[{"span": {"start": 0, "end": 0}}], upstream=["person-claim"]
        )
    else:
        event["status"] = "HumanAdjudicated"
    with pytest.raises(ValueError):
        import_scala_source(canonical(wire).encode())


def test_grounded_premise_chain_preserves_the_exact_original_basis():
    wire = rich_wire()
    event = wire["graph"]["situations"][EVENT]["node"]["meta"]
    event["status"] = "StructurallyDerived"
    event["evidence"][0].pop("spans")
    event["evidence"][0]["upstream"] = ["person-claim"]
    result = import_scala_source(canonical(wire).encode())
    meta = result.bindings.claim_metadata[event["id"]]
    assert meta.status == "structurally-derived" and meta.evidence[0].upstream == ("person-claim",)
    assert meta.evidence[0].spans is None
    assert result.bindings.claim_metadata["person-claim"].evidence[0].spans[0].end == 2


@pytest.mark.parametrize(
    "holder",
    [
        {"holder": "named", "entity": "person"},
        {"holder": "unattributed", "gap": "several-candidates"},
    ],
)
def test_archived_context_holder_and_attribute_remain_in_their_claim_scope(holder):
    w = rich_wire()
    graph = w["graph"]
    graph["contexts"]["possible"]["kind"] = {"type": "Belief", "holder": holder}
    person = graph["entities"]["person"]
    attr_meta = deepcopy(person["meta"])
    attr_meta["id"] = "attribute-claim"
    person["attributes"] = [
        {"context": "possible", "key": "fixture", "value": "ambermarker", "meta": attr_meta}
    ]
    person["label"]["alternatives"] = [{"value": "rival", "credence": person["meta"]["credence"]}]
    result = import_scala_source(canonical(w).encode())
    bindings = result.bindings
    assert bindings.holders["possible"].model_dump(exclude_none=True) == holder
    assert [
        (c.kind, c.parent)
        for c in result.account.contexts
        if c.id == result.account.states[0].context
    ] == [("believed", bindings.context_ids[WORLD])]
    desc = bindings.entity_descriptions["person"]
    assert (
        desc.attributes[0].context == "possible" and desc.attributes[0].claim == "attribute-claim"
    )
    assert desc.alternatives[0].credence.raw.value == 1.0
    assert bindings.claim_owners["attribute-claim"] == "entity-attribute:person:0"
    assert result.account.entities[0].label == "ambermarker"
