"""Evidence for archive-built accounts through normal Python inference and CLI replay."""

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest
from test_segment_summaries import account as recall_account
from test_segment_summaries import spec

from storymodel.cli import main
from storymodel.local_evidence import infer_accounts
from storymodel.scala_source_import import (
    ScalaSourceImport,
    import_scala_source,
    verify_scala_source,
)
from storymodel.serialization import canonical

FIXTURES = Path(__file__).resolve().parents[1] / "evidence/scala-summary-import"
STATED = FIXTURES / "model-0.7.0-stated.json"
ROOT = "segment-summary-archive:root"
WORLD = "segment-summary-archive:world"
EVENT = "segment-summary-archive:event"


def rich_wire():
    """The pinned Scala validator and canonical writer produced this two-situation archive."""
    return json.loads((FIXTURES.parent / "scala-source-import/source-0.7.0.json").read_bytes())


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
    (agent,) = event.participants
    assert (agent.role, agent.entity) == ("agent", result.bindings.entity_ids["person"])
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
        "qualified-event",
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
    elif damage == "qualified-event":
        event["polarity"] = "Negative"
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


def test_unmapped_relation_layers_are_visible_and_replay_checks_receipt():
    w = rich_wire()
    edge = w["hierarchy"]["containment"][0]
    w["hierarchy"]["containment"].append(dict(edge, kind="Theme"))
    w["graph"]["relations"]["temporal"] = [
        {
            "from": EVENT,
            "to": "condition",
            "relation": "Before",
            "meta": dict(edge["meta"], id="before-claim"),
        }
    ]
    raw = canonical(w).encode()
    result = import_scala_source(raw)
    assert result.archive_only == {
        "graph.relations.temporal": 1,
        "hierarchy.auxiliaryMemberships": 1,
        "trajectory.steps": 1,
    }
    assert result.account.temporal_relations == ()
    with pytest.raises(ValueError, match="replay"):
        verify_scala_source(raw, result.model_copy(update={"archive_only": {}}))
    with pytest.raises(ValueError, match="replay"):
        verify_scala_source(raw + b" ", result)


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
