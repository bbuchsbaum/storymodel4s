"""Local mention evidence, role decisions, and the boundary to referent identity."""

import pytest
from test_interview_chart_projection import inputs

from storymodel.chart_construction import (
    ChartConstructionPlan,
    SituationSelection,
    construct_chart_situations,
)
from storymodel.chart_evidence import AccountCharts, ChartAlignment, ChartObservation
from storymodel.model import Entity, Span, Support
from storymodel.proposition import (
    Concept,
    ConceptKind,
    NodeTarget,
    ParticipantRole,
    PropositionRelation,
    RoleAssignment,
    SourceRole,
)
from storymodel.serialization import digest


def base():
    _, _, graph, _, replay, _ = inputs()
    return graph, next(o for o in replay.charts.observations if o.chart.embedded)


def change(obs, **changes):
    return ChartObservation(**{**obs.model_dump(exclude={"id"}), **changes})


def build(graph, obs, *selections, policy="aligned-mentions/v1"):
    return construct_chart_situations(
        graph,
        AccountCharts(account_sha256=digest(graph.model_dump(mode="json")), observations=(obs,)),
        ChartConstructionPlan(
            selections=tuple(
                SituationSelection(observation=obs.id, concept=n, kind=k) for n, k in selections
            ),
            participants=policy,
        ),
    )


def test_recorded_graph_roles_have_local_mentions_and_preserve_exact_evidence_islands():
    graph, obs = base()
    packet = build(graph, obs, ("w", "state"), ("g", "event"))
    assert packet.schema_version == "storymodel.chart-construction/v2"
    (mention,) = packet.account.entities
    assert mention.label == "boy"
    assert mention.evidence[0].spans == (Span(start=4, end=7),)
    (want,) = packet.account.states
    (go,) = packet.account.events
    for s, predicate_span in [(want, (8, 13)), (go, (17, 19))]:
        (role,) = s.participants
        assert (role.entity, role.role) == (mention.id, "agent")
        assert {(p.start, p.end) for e in role.evidence for p in e.spans} == {
            (4, 7),
            predicate_span,
        }
        assert s.evidence == role.evidence
    assert [r.outcome for row in packet.rows for r in row.role_readings] == [
        "bound",
        "bound",
        "non-entity-target",
    ]
    (desire,) = packet.holder_proposals.contexts
    assert desire.context == go.context and desire.candidates == (mention.id,)
    assert desire.evidence == packet.account.contexts[1].evidence
    assert packet.holder_proposals.account_sha256 == digest(packet.account.model_dump(mode="json"))


def test_v1_wire_packet_is_unchanged_for_the_original_inventory():
    _, _, graph, _, replay, _ = inputs()
    obs = next(o for o in replay.charts.observations if o.chart.embedded)
    plan = ChartConstructionPlan(
        selections=tuple(
            SituationSelection(observation=obs.id, concept=n, kind=k)
            for n, k in [("w", "state"), ("g", "event")]
        )
    )
    packet = construct_chart_situations(graph, replay.charts, plan)
    # Exact original packet independently generated from git archive 8b93e50a2.
    assert (
        digest(packet.model_dump(mode="json"))
        == "5b4536b4007e4c9be2bdc231993506af19cdcc4739bb871b7586c85b20eaffab"
    )


@pytest.mark.parametrize(
    "case,reason",
    [
        ("no-marker", "missing-mention"),
        ("joint", "missing-mention"),
        ("shared", "ambiguous-mention"),
        ("separated", "nonlocal-mention"),
        ("multiple", "ambiguous-mention"),
    ],
)
def test_inadequate_filler_anchors_never_manufacture_a_holder(case, reason):
    graph, obs = base()
    (boy,) = obs.supports_for("b")
    others = tuple(a for a in obs.alignments if a.target != ("b",))
    extra = ()
    if case == "joint":
        extra = (ChartAlignment(target=("b", "w"), support=boy),)
    elif case == "shared":
        extra = (
            ChartAlignment(target=("b",), support=boy),
            ChartAlignment(target=("g",), support=boy),
        )
    elif case == "separated":
        extra = (
            ChartAlignment(
                target=("b",),
                support=Support(
                    document=boy.document, spans=(Span(start=4, end=5), Span(start=6, end=7))
                ),
            ),
        )
    elif case == "multiple":
        extra = (
            ChartAlignment(target=("b",), support=boy),
            ChartAlignment(target=("b",), support=obs.supports_for("w")[0]),
        )
    packet = build(graph, change(obs, alignments=others + extra), ("g", "event"))
    assert packet.rows[0].role_readings[0].outcome == reason
    assert not packet.account.entities and not packet.account.events[0].participants
    (proposal,) = packet.holder_proposals.contexts
    assert proposal.status == "unsupported" and not proposal.candidates


def test_existing_exact_mention_reused_and_conflicting_or_overlapping_mentions_stay_open():
    graph, obs = base()
    (boy,) = obs.supports_for("b")
    first = Entity.create(boy.document, "local mention", (boy,))
    other = Entity.create(boy.document, "other reading", (boy,))
    partial = Entity.create(
        boy.document,
        "longer mention",
        (Support(document=boy.document, spans=(Span(start=0, end=7),)),),
    )
    for entities, outcome in [
        ((first,), "bound"),
        ((first, other), "ambiguous-mention"),
        ((partial,), "overlapping-mention"),
    ]:
        packet = build(graph.model_copy(update={"entities": entities}), obs, ("g", "event"))
        assert packet.account.entities == entities
        row = packet.rows[0].role_readings[0]
        assert row.outcome == outcome and row.mention == (first.id if outcome == "bound" else None)


def test_edge_markers_are_retained_and_repeated_edges_share_one_graph_role():
    graph, obs = base()
    relation = next(r for r in obs.chart.relations if r.from_id == "g")
    alias = relation.model_copy(
        update={
            "role": RoleAssignment(
                source=SourceRole.named("actor"), normalized=ParticipantRole.AGENT
            )
        }
    )
    marker = Support(document=graph.documents[0].id, spans=(Span(start=14, end=16),))
    packet = build(
        graph,
        change(
            obs,
            chart=obs.chart.model_copy(update={"relations": (*obs.chart.relations, alias)}),
            alignments=(*obs.alignments, ChartAlignment(target=alias, support=marker)),
        ),
        ("g", "event"),
    )
    (role,) = packet.account.events[0].participants
    assert marker in role.evidence
    assert (
        packet.rows[0].role_readings[0].mention
        == packet.rows[0].role_readings[1].mention
        == role.entity
    )


def test_missing_or_uninterpreted_holder_cannot_disappear_beside_a_known_candidate():
    graph, obs = base()
    second = Concept(lemma="other", kind=ConceptKind.ENTITY)
    for normalized in (None, ParticipantRole.EXPERIENCER):
        edge = PropositionRelation(
            from_id="w",
            role=RoleAssignment(source=SourceRole.numbered(2), normalized=normalized),
            to=NodeTarget(id="other"),
        )
        chart = obs.chart.model_copy(
            update={
                "concepts": {**obs.chart.concepts, "other": second},
                "relations": (*obs.chart.relations, edge),
            }
        )
        packet = build(graph, change(obs, chart=chart), ("g", "event"), ("w", "state"))
        assert len(packet.account.states[0].participants) == 1
        (proposal,) = packet.holder_proposals.contexts
        assert proposal.status == "unsupported" and not proposal.candidates
