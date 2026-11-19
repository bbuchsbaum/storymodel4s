"""Group membership has one meaning in the cast trajectory and the source transition model."""

import json
import math
from copy import deepcopy
from pathlib import Path

import pytest
from test_local_evidence import rich
from test_trajectory import case

from storymodel.cli import main
from storymodel.local_evidence import LocalEvidenceSpec, RecallSelection, infer_accounts
from storymodel.scala_source_import import _import_source, import_scala_source, verify_scala_source
from storymodel.serialization import canonical, digest
from storymodel.source_transitions import SourceProjectionPolicy, TransitionWeights, project_source
from storymodel.summary_resolution import SummaryResolutionRequest, resolve_summaries
from storymodel.trajectory import TrajectoryRequest, discourse_trajectory

FIXTURES = Path(__file__).resolve().parents[1] / "evidence/scala-source-import"
GROUPS = FIXTURES / "groups-0.7.0.json"
EVENT = "segment-summary-archive:event"


def continuity(projection):
    return {(e.source, e.target): e.weight for e in projection.edges if e.layer == "entity"}


def group_wire_with_explicit_agent():
    wire = json.loads(GROUPS.read_bytes())
    agent = next(r for r in wire["graph"]["relations"]["participants"] if r["entity"] == "person")
    assert agent["meta"]["status"] == "Hypothesized"
    agent["meta"]["status"] = "SurfaceExplicit"
    return wire


def test_one_expansion_handles_nested_groups_in_both_workflows():
    source, request, (a, b, _) = case()
    policy = SourceProjectionPolicy(
        recipe="account-source-layers/v5", entity_memberships=request.memberships
    )
    observed = continuity(project_source(source, policy))
    assert observed == {(a.id, b.id): 3 / 4, (b.id, a.id): 3 / 4}
    trajectory = discourse_trajectory(source, request)
    assert trajectory.steps[0].entity_turnover == 1 / 4
    assert not continuity(project_source(source, policy.model_copy(update={"entity_fanout": 0})))
    assert not continuity(
        project_source(source, SourceProjectionPolicy(recipe="account-source-layers/v3"))
    )
    resolved = resolve_summaries(source, SummaryResolutionRequest.for_account(source, {}, policy))
    assert resolved.projection.policy.entity_memberships == request.memberships
    assert continuity(resolved.projection) == observed


def test_projection_checks_membership_even_when_no_entity_edges_can_be_emitted():
    source, request, _ = case()
    member = request.memberships[0]
    for forged in (
        member.model_copy(update={"member": "foreign"}),
        member.model_copy(update={"group": member.member}),
        member.model_copy(update={"evidence": ()}),
    ):
        with pytest.raises(ValueError):
            project_source(
                source,
                SourceProjectionPolicy(
                    recipe="account-source-layers/v5", entity_fanout=0, entity_memberships=(forged,)
                ),
            )
    for raw in (
        {"recipe": "account-source-layers/v5"},
        {"recipe": "account-source-layers/v3", "entity_memberships": []},
    ):
        with pytest.raises(ValueError):
            SourceProjectionPolicy.model_validate_json(json.dumps(raw))


@pytest.mark.parametrize("historical", [True, False])
def test_jvm_member_group_matrix_drives_inference_without_adding_a_participant_role(historical):
    raw = (
        GROUPS.read_bytes() if historical else canonical(group_wire_with_explicit_agent()).encode()
    )
    result = import_scala_source(raw)
    if historical:
        (kept,) = result.retained_participants
        assert kept.meta.id == "agent-claim" and kept.retention_reason == "hypothesized-role"
        assert not continuity(result.summaries.projection)
        result = _import_source(raw, "denied", "storymodel.scala-source-import/v5")
    account, policy = result.account, result.summaries.projection.policy
    ids, entities = result.bindings.situation_ids, result.bindings.entity_ids
    first, second, unrelated = ids[EVENT], ids["outcome"], ids["condition"]
    assert continuity(result.summaries.projection) == {
        (first, second): 2 / 3,
        (second, first): 2 / 3,
    }
    assert result.retained_entity_relations == ()
    assert "graph.relations.entityRelations" not in result.archive_only
    assert len(policy.entity_memberships) == 2
    for m in policy.entity_memberships:
        assert result.bindings.claim_metadata[m.origin].status == "surface-explicit"
    trajectory = discourse_trajectory(
        account,
        TrajectoryRequest(axis=account.documents[0].id, memberships=policy.entity_memberships),
    )
    casts = {row.situation: row for row in trajectory.occurrences}
    assert casts[first].participants == (entities["person"],)
    assert casts[second].participants == (entities["group"],)
    assert set(casts[second].expanded) == {entities[k] for k in ("person", "peer", "group")}
    assert verify_scala_source(raw, result) == result
    recall = rich("recall", "AA BB", (("recall", 0, 2, None), ("recall", 3, 5, None)), ())
    spec = LocalEvidenceSpec(
        units=tuple(
            RecallSelection(unit=u.id, targets=(first, second, unrelated)) for u in recall.units
        ),
        projection=policy,
        transitions=TransitionWeights(theta={"same-entity-thread": math.log(3)}),
    )
    for grouping, expected in (
        (policy, 3),
        (policy.model_copy(update={"entity_memberships": ()}), 1),
    ):
        run = infer_accounts(account, recall, spec.model_copy(update={"projection": grouping}))
        seq = run.evidence.sequence.request
        start = next(c.state.id for c in seq.rows[0].costs if c.state.anchor == first)
        moves = {
            e.to_state: e.probability for e in seq.transitions[0].edges if e.from_state == start
        }

        def probability(target):
            return moves[next(c.state.id for c in seq.rows[1].costs if c.state.anchor == target)]

        assert probability(second) / probability(unrelated) == pytest.approx(expected)


@pytest.mark.parametrize(
    "kind",
    [
        "SameAs",
        "PartOf",
        {"type": "Custom", "namespace": "test", "label": "associate"},
        "hypothesis",
        "premise",
        "point",
    ],
)
def test_other_relations_and_unsupported_memberships_do_not_extend_the_cast(kind):
    wire = group_wire_with_explicit_agent()
    edges = wire["graph"]["relations"]["entityRelations"]
    record = next(e for e in edges if e["from"] == "person")
    if kind == "hypothesis":
        record["meta"]["status"] = "Hypothesized"
    elif kind == "premise":
        record["meta"]["evidence"][0]["upstream"] = ["person-claim"]
    elif kind == "point":
        record["meta"]["evidence"][0]["spans"] = [{"span": {"start": 0, "end": 0}}]
    else:
        record["relation"] = kind
    result = import_scala_source(canonical(wire).encode())
    (held,) = result.retained_entity_relations
    assert held.meta.id == record["meta"]["id"] and (held.source, held.target) == (
        "person",
        "group",
    )
    assert held.model_dump(mode="json")["relation"] == record["relation"]
    assert result.archive_only["graph.relations.entityRelations"] == 1
    assert continuity(result.summaries.projection) == {}
    assert len(result.bindings.entity_ids) == len(wire["graph"]["entities"])


def test_retained_entity_and_live_claim_ids_cannot_collide():
    w = json.loads(GROUPS.read_bytes())
    edge = w["graph"]["relations"]["entityRelations"][0]
    w["graph"]["relations"]["entityRelations"].append(dict(deepcopy(edge), relation="SameAs"))
    with pytest.raises(ValueError, match="duplicate"):
        import_scala_source(canonical(w).encode())


def test_distinct_people_can_share_a_group_without_inheriting_one_anothers_roles():
    wire = group_wire_with_explicit_agent()
    graph = wire["graph"]
    peer_role = deepcopy(graph["relations"]["participants"][0])
    peer_role.update(situation="condition", entity="peer", role="Agent")
    meta = deepcopy(graph["situations"]["condition"]["node"]["meta"])
    meta["id"] = "peer-role"
    peer_role["meta"] = meta
    graph["relations"]["participants"].append(peer_role)
    result = import_scala_source(canonical(wire).encode())
    ids = result.bindings.situation_ids
    edges = continuity(result.summaries.projection)
    assert edges[ids[EVENT], ids["condition"]] == 1 / 3
    flow = discourse_trajectory(
        result.account,
        TrajectoryRequest(
            axis=result.account.documents[0].id,
            memberships=result.summaries.projection.policy.entity_memberships,
        ),
    )
    peer = next(o for o in flow.occurrences if o.situation == ids["condition"])
    assert peer.participants == (result.bindings.entity_ids["peer"],)
    assert set(peer.expanded) == {result.bindings.entity_ids[k] for k in ("peer", "group")}


def test_v2_cli_receipt_honors_its_original_entity_coverage(tmp_path):
    wire = json.loads((FIXTURES / "relations-0.7.0.json").read_bytes())
    wire["graph"]["relations"]["entityRelations"] = [
        {
            "from": "person",
            "relation": "MemberOf",
            "to": "absent",
            "meta": wire["graph"]["entities"]["person"]["meta"],
        }
    ]
    raw = canonical(wire).encode()
    old = _import_source(raw, "allowed", "storymodel.scala-source-import/v2")
    # Captured from 017fcc09e before the reader changed.
    assert (
        digest(old.model_dump(mode="json"))
        == "3383a0dbeecd77878eef18986516ecea14eb374d770114fd9a45b99356389073"
    )
    archive, receipt = tmp_path / "archive.json", tmp_path / "receipt.json"
    archive.write_bytes(raw)
    receipt.write_text(old.model_dump_json())
    assert main(["verify-scala-source", str(archive), str(receipt)]) == 0
    with pytest.raises(ValueError, match="existing entities"):
        import_scala_source(raw)
