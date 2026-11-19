"""Local mention evidence, role decisions, and the boundary to referent identity."""

import pytest
from test_interview_chart_projection import inputs

from storymodel.chart_construction import (
    ChartConstructionPlan,
    SituationSelection,
    construct_chart_situations,
)
from storymodel.chart_evidence import (
    AccountCharts,
    ChartAlignment,
    ChartObservation,
    project_situation_charts,
)
from storymodel.model import Entity, Span, Support
from storymodel.proposition import (
    Concept,
    ConceptKind,
    CustomParticipantRole,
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


def test_v2_entity_role_profile_binds_new_standard_roles_and_roundtrips_v9():
    graph, obs = base()
    theme = PropositionRelation(
        from_id="g",
        role=RoleAssignment(source=SourceRole.named("theme"), normalized=ParticipantRole.THEME),
        to=NodeTarget(id="b"),
    )
    packet = build(
        graph,
        change(
            obs,
            chart=obs.chart.model_copy(update={"relations": (*obs.chart.relations, theme)}),
        ),
        ("g", "event"),
        policy="aligned-mentions/v2",
    )
    assert packet.schema_version == "storymodel.chart-construction/v3"
    assert packet.account.schema_version == "storymodel.account/v9"
    event = packet.account.events[0]
    assert {(p.entity, p.role) for p in event.participants} == {
        (packet.account.entities[0].id, "agent"),
        (packet.account.entities[0].id, "theme"),
    }
    projected = project_situation_charts(packet.account)
    assert projected.observations[0].producer == "storymodel.accepted-situation-chart/v3"
    assert {r.role.normalized for r in projected.observations[0].chart.relations} == {
        ParticipantRole.AGENT,
        ParticipantRole.THEME,
    }
    projected_observation = projected.observations[0]
    assert projected.lookup(packet.account, projected_observation.id) == projected_observation


def test_v2_profile_keeps_legacy_only_construction_at_the_minimum_account_version():
    graph, obs = base()
    packet = build(graph, obs, ("g", "event"), policy="aligned-mentions/v2")
    assert packet.schema_version == "storymodel.chart-construction/v3"
    assert packet.account.schema_version == "storymodel.account/v5"
    assert packet.account.events[0].participants[0].role == "agent"


def test_v2_role_profile_keeps_time_manner_and_custom_roles_explicitly_unbound():
    graph, obs = base()
    time = PropositionRelation(
        from_id="g",
        role=RoleAssignment(source=SourceRole.named("time"), normalized=ParticipantRole.TIME),
        to=NodeTarget(id="b"),
    )
    custom = PropositionRelation(
        from_id="g",
        role=RoleAssignment(
            source=SourceRole.extension("fixture", "relation"),
            normalized=CustomParticipantRole(namespace="fixture", label="relation"),
        ),
        to=NodeTarget(id="b"),
    )
    packet = build(
        graph,
        change(
            obs,
            chart=obs.chart.model_copy(update={"relations": (*obs.chart.relations, time, custom)}),
        ),
        ("g", "event"),
        policy="aligned-mentions/v2",
    )
    readings = {reading.relation: reading.outcome for reading in packet.rows[0].role_readings}
    assert readings[time] == readings[custom] == "unsupported-role"
    assert {participant.role for participant in packet.account.events[0].participants} == {"agent"}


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
    for source, normalized in (
        (SourceRole.numbered(2), None),
        (SourceRole.named("experiencer"), None),
        (SourceRole.numbered(2), ParticipantRole.EXPERIENCER),
    ):
        edge = PropositionRelation(
            from_id="w",
            role=RoleAssignment(source=source, normalized=normalized),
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


def test_holder_mention_survives_when_the_container_is_unselected_and_child_has_no_agent():
    graph, obs = base()
    chart = obs.chart.model_copy(
        update={"relations": tuple(r for r in obs.chart.relations if r.from_id != "g")}
    )
    packet = build(graph, change(obs, chart=chart), ("g", "event"))
    (entity,) = packet.account.entities
    assert entity.label == "boy" and not packet.account.states
    assert not packet.account.events[0].participants
    assert packet.holder_proposals.contexts[0].candidates == (entity.id,)


def test_batch_wide_overlaps_refuse_both_new_mentions_and_keep_unrelated_sibling():
    graph, obs = base()
    extra = {
        "short": Concept(lemma="fragment", kind=ConceptKind.ENTITY),
        "other": Concept(lemma="other", kind=ConceptKind.ENTITY),
    }
    extras = tuple(
        PropositionRelation(
            from_id="g",
            role=RoleAssignment(source=SourceRole.numbered(i), normalized=role),
            to=NodeTarget(id=n),
        )
        for i, (n, role) in enumerate(
            [("short", ParticipantRole.PATIENT), ("other", ParticipantRole.LOCATION)], start=1
        )
    )
    for relations in [(*obs.chart.relations, *extras), (*extras[::-1], *obs.chart.relations[::-1])]:
        chart = obs.chart.model_copy(
            update={"concepts": {**obs.chart.concepts, **extra}, "relations": relations}
        )
        alignments = tuple(
            ChartAlignment(
                target=(n,),
                support=Support(document=graph.documents[0].id, spans=(Span(start=lo, end=hi),)),
            )
            for n, lo, hi in [("short", 4, 5), ("other", 0, 3)]
        )
        packet = build(
            graph,
            change(obs, chart=chart, alignments=(*obs.alignments, *alignments)),
            ("g", "event"),
            ("w", "state"),
        )
        readings = {r.relation.to.id: r.outcome for r in packet.rows[0].role_readings}
        assert readings == {
            "short": "overlapping-mention",
            "b": "overlapping-mention",
            "other": "bound",
        }
        assert [e.label for e in packet.account.entities] == ["The"]
        assert packet.holder_proposals.contexts[0].status == "unsupported"


def test_checked_existing_entity_can_supply_a_discontinuous_mention_without_inventing_a_label():
    graph, obs = base()
    anchor = Support(
        document=graph.documents[0].id, spans=(Span(start=4, end=5), Span(start=6, end=7))
    )
    chart = change(
        obs,
        alignments=tuple(a for a in obs.alignments if a.target != ("b",))
        + (ChartAlignment(target=("b",), support=anchor),),
    )
    before = build(graph, chart, ("g", "event"))
    assert before.rows[0].role_readings[0].outcome == "nonlocal-mention"
    existing = Entity.create(anchor.document, "recorded mention", (anchor,))
    after = build(graph.model_copy(update={"entities": (existing,)}), chart, ("g", "event"))
    assert after.account.entities == (existing,)
    assert after.rows[0].role_readings[0].mention == existing.id
    assert after.holder_proposals.contexts[0].candidates == (existing.id,)


def test_a_refused_predicate_never_contributes_role_or_holder_entities():
    graph, obs = base()
    packet = build(graph, obs, ("b", "event"))
    assert packet.rows[0].refusal == "unsupported-concept-kind"
    assert packet.rows[0].role_readings is None
    assert not packet.holder_proposals.contexts and packet.account == graph
