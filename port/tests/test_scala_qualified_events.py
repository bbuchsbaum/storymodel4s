"""Qualified occurrences survive archive reconstruction, replay and actual chart construction."""

import json
from hashlib import sha256
from pathlib import Path

import pytest
from test_chart_construction import plan, signed
from test_chart_participants import base, build, change

from storymodel.chart_construction import construct_chart_situations
from storymodel.chart_evidence import ChartObservation, project_situation_charts
from storymodel.model import Account, EventQualifiers
from storymodel.proposition import (
    ConceptKind,
    NodeTarget,
    ParticipantRole,
    PropositionRelation,
    RoleAssignment,
    SourceRole,
)
from storymodel.rich_account import situation_table, upgrade_account, validate_rich_account
from storymodel.scala_source_import import _import_source, import_scala_source, verify_scala_source
from storymodel.scala_summary_import import ScalaSummaryImportRequest, import_scala_summaries
from storymodel.serialization import canonical, digest

FIXTURES = Path(__file__).resolve().parents[1] / "evidence/scala-source-import"
QUALIFIED = FIXTURES / "qualified-event-0.7.0.json"
EVENT = "segment-summary-archive:event"


def test_jvm_qualified_event_binds_its_reading_and_citations_to_one_occurrence():
    raw = QUALIFIED.read_bytes()
    assert (
        sha256(raw).hexdigest()
        == "54c91e93af7e8eeba1987dcba38455ea7774deb61392cc9a698552b3651d95a3"
    )
    src = import_scala_source(raw)
    assert src.account.schema_version == "storymodel.account/v10"
    (event,) = src.account.events
    row = next(
        s for s in situation_table(src.account) if s.situation == src.bindings.situation_ids[EVENT]
    )
    assert (row.polarity, row.modality, row.aspect) == ("negative", "intended", "habitual")
    assert row.evidence == event.evidence and row.context == event.context
    assert verify_scala_source(raw, src) == src
    # A declaration is part of identity, so the first v10 event and v7 receipt are pinned.
    assert event.id == "event:556ba7c4177471e23493f74592f9e7c5cd7052cd97eb370d79dff52de696796c"
    assert (
        digest(src.model_dump(mode="json"))
        == "844469099c8d73923b3647a8f00ea623af01da2200df337942a29f81cfdab405"
    )
    request = ScalaSummaryImportRequest.for_source(
        src.account, raw, document=src.account.documents[0].id, bind_recovered_premises=True
    )
    assert request.schema_version.endswith("/v5")
    assert import_scala_summaries(src.account, raw, request).projection == src.summaries.projection
    with pytest.raises(ValueError, match="event qualifiers have no lossless"):
        _import_source(raw, "denied", "storymodel.scala-source-import/v6")


def test_previous_wheel_receipt_replays_while_new_reader_preserves_explicit_assertion():
    raw = (FIXTURES / "participant-roles-0.7.0.json").read_bytes()
    old = _import_source(raw, "denied", "storymodel.scala-source-import/v6")
    assert (
        digest(old.model_dump(mode="json"))
        == "79b3fe4618ea6ecc601b441cff5299e81f05bc93fb05b66f0f9b4e5d5386d331"
    )
    assert old.account.events[0].qualifiers is None and verify_scala_source(raw, old) == old
    src = import_scala_source(raw)
    assert src.account.events[0].qualifiers == EventQualifiers(
        polarity="positive", modality="asserted"
    )
    assert src.account.events[0].id != old.account.events[0].id
    assert {p.role for p in src.account.events[0].participants} == {"theme"}


@pytest.mark.parametrize(
    ("field", "value"), [("modality", "reported"), ("polarity", "FALSE"), ("aspect", "Instant")]
)
def test_archive_enum_spelling_and_vocabulary_are_checked(field, value):
    wire = json.loads(QUALIFIED.read_bytes())
    wire["graph"]["situations"][EVENT]["node"][field] = value
    with pytest.raises(ValueError):
        import_scala_source(canonical(wire).encode())


def test_chart_construction_keeps_qualified_focus_and_holds_embedded_content():
    account, charts, _ = signed("A B", [("A", "desire", "B")], {"A": "negative", "B": "positive"})
    (original,) = charts.observations
    q = EventQualifiers(polarity="negative", modality="intended", aspect="habitual")
    observation = ChartObservation(**{**original.model_dump(exclude={"id"}), "event_qualifiers": q})
    charts = charts.model_copy(update={"observations": (observation,)})
    readings = plan(observation.id, ("A", "event"), ("B", "event"))
    run = construct_chart_situations(
        account, charts, readings.model_copy(update={"event_qualifiers": "chart/v1"})
    )
    assert run.schema_version == "storymodel.chart-construction/v4"
    assert [(r.selection.concept, r.refusal) for r in run.rows] == [
        ("A", None),
        ("B", "qualified-governing-event"),
    ]
    (event,) = run.account.events
    assert event.qualifiers == q
    (projected,) = project_situation_charts(run.account).observations
    assert (
        projected.event_qualifiers == q
        and projected.chart.polarity_of(projected.chart.focus).value == "negative"
    )
    # Without the declared profile the same chart builds nothing, and says why.
    prior = construct_chart_situations(account, charts, readings)
    assert [(r.selection.concept, r.refusal) for r in prior.rows] == [
        ("A", "event-qualifiers-require-profile"),
        ("B", "qualified-governing-event"),
    ]
    assert prior.account == account
    # A declaration about an event cannot be spent on a state reading of the same concept.
    as_state = plan(observation.id, ("A", "state")).model_copy(
        update={"event_qualifiers": "chart/v1"}
    )
    (row,) = construct_chart_situations(account, charts, as_state).rows
    assert row.refusal == "qualified-event-kind-mismatch"


def test_asserted_positive_focus_does_not_hold_its_embedded_content():
    account, charts, _ = signed("A B", [("A", "desire", "B")], {"A": "positive", "B": "positive"})
    (original,) = charts.observations
    asserted = EventQualifiers(polarity="positive", modality="asserted")
    observation = ChartObservation(
        **{**original.model_dump(exclude={"id"}), "event_qualifiers": asserted}
    )
    charts = charts.model_copy(update={"observations": (observation,)})
    readings = plan(observation.id, ("A", "event"), ("B", "event")).model_copy(
        update={"event_qualifiers": "chart/v1"}
    )
    run = construct_chart_situations(account, charts, readings)
    assert [(r.selection.concept, r.refusal) for r in run.rows] == [("A", None), ("B", None)]
    by_predicate = {event.predicate: event.qualifiers for event in run.account.events}
    assert by_predicate["A"] == asserted
    # Only the focus carries the declaration; other events keep chart polarity alone.
    assert by_predicate["B"] == EventQualifiers(polarity="positive", modality="unknown")


def test_chart_polarity_alone_leaves_modality_unknown():
    account, charts, obs = signed("A B", [("A", "desire", "B")], {"A": "negative", "B": "positive"})
    readings = plan(obs, ("A", "event")).model_copy(update={"event_qualifiers": "chart/v1"})
    (event,) = construct_chart_situations(account, charts, readings).account.events
    assert event.qualifiers == EventQualifiers(polarity="negative", modality="unknown")


def test_the_v6_reader_refuses_an_aspect_on_an_otherwise_default_event():
    wire = json.loads(QUALIFIED.read_bytes())
    node = wire["graph"]["situations"][EVENT]["node"]
    node["polarity"], node["modality"] = "Positive", "Asserted"
    raw = canonical(wire).encode()
    assert import_scala_source(raw).account.events[0].qualifiers == EventQualifiers(
        polarity="positive", modality="asserted", aspect="habitual"
    )
    with pytest.raises(ValueError, match="event qualifiers have no lossless"):
        _import_source(raw, "denied", "storymodel.scala-source-import/v6")


def _desire(declared, *selections, profile=True, focus="positive"):
    account, charts, _ = signed("A B", [("A", "desire", "B")], {"A": focus, "B": "positive"})
    (observation,) = charts.observations
    if declared is not None:
        observation = ChartObservation(
            **{**observation.model_dump(exclude={"id"}), "event_qualifiers": declared}
        )
    readings = plan(observation.id, *selections)
    if profile:
        readings = readings.model_copy(update={"event_qualifiers": "chart/v1"})
    run = construct_chart_situations(
        account, charts.model_copy(update={"observations": (observation,)}), readings
    )
    return account, run


@pytest.mark.parametrize(
    ("modality", "refusal"),
    [
        ("asserted", None),
        ("unknown", None),
        ("possible", "qualified-governing-event"),
        ("probable", "qualified-governing-event"),
        ("necessary", "qualified-governing-event"),
        ("reported", "qualified-governing-event"),
        ("desired", "qualified-governing-event"),
        ("intended", "qualified-governing-event"),
        ("counterfactual", "qualified-governing-event"),
    ],
)
def test_only_a_stated_unasserted_modality_withdraws_governed_content(modality, refusal):
    declared = EventQualifiers(polarity="positive", modality=modality)
    _, run = _desire(declared, ("A", "event"), ("B", "event"))
    assert [(r.selection.concept, r.refusal) for r in run.rows] == [("A", None), ("B", refusal)]
    focus = next(event for event in run.account.events if event.predicate == "A")
    assert focus.qualifiers == declared
    assert len(run.account.events) == (1 if refusal else 2)


@pytest.mark.parametrize(
    ("focus", "embedded"),
    [("positive", None), ("negative", "unaffirmed-embedding"), ("unknown", "unaffirmed-embedding")],
)
def test_a_declared_unknown_modality_builds_exactly_what_no_declaration_builds(focus, embedded):
    selections = (("A", "event"), ("B", "event"))
    _, silent = _desire(None, *selections, focus=focus)
    _, stated = _desire(
        EventQualifiers(polarity=focus, modality="unknown"), *selections, focus=focus
    )
    # Same rows, same reasons: a focus that is not affirmed withholds its content either way.
    assert [r.refusal for r in silent.rows] == [r.refusal for r in stated.rows] == [None, embedded]
    # The construction receipt names its inventory, so compare what was built.
    assert stated.account.events == silent.account.events
    assert len(silent.account.events) == (1 if embedded else 2)
    assert stated.account.contexts == silent.account.contexts
    assert silent.account.recipe.name == "construct-chart-situations/v4"
    assert silent.account.schema_version == "storymodel.account/v10"


def test_a_positive_declaration_also_requires_the_profile():
    account, run = _desire(
        EventQualifiers(polarity="positive", modality="intended"), ("A", "event"), profile=False
    )
    assert [r.refusal for r in run.rows] == ["event-qualifiers-require-profile"]
    assert run.account == account


def test_a_recorded_declaration_must_describe_a_predicate_focus_of_the_same_polarity():
    _, charts, _ = signed("A B", [("A", "desire", "B")], {"A": "negative", "B": "positive"})
    (original,) = charts.observations
    fields = original.model_dump(exclude={"id"})
    denied = EventQualifiers(polarity="negative", modality="asserted")
    assert ChartObservation(**{**fields, "event_qualifiers": denied}).event_qualifiers == denied
    refusal = "predicate focus with matching polarity"
    with pytest.raises(ValueError, match=refusal):
        ChartObservation(
            **{**fields, "event_qualifiers": denied.model_copy(update={"polarity": "positive"})}
        )
    focus = original.chart.concepts[original.chart.focus]
    as_entity = original.chart.model_copy(
        update={
            "concepts": {
                **original.chart.concepts,
                original.chart.focus: focus.model_copy(update={"kind": ConceptKind.ENTITY}),
            }
        }
    )
    with pytest.raises(ValueError, match=refusal):
        ChartObservation(
            **{**original.model_dump(exclude={"id", "chart"}), "chart": as_entity},
            event_qualifiers=denied,
        )


def test_an_expanded_role_does_not_lower_a_v10_account_to_v9():
    graph, observation = base()
    rich = upgrade_account(graph) if isinstance(graph, Account) else graph
    v10 = validate_rich_account(
        rich.model_copy(update={"schema_version": "storymodel.account/v10"})
    )
    theme = PropositionRelation(
        from_id="g",
        role=RoleAssignment(source=SourceRole.named("theme"), normalized=ParticipantRole.THEME),
        to=NodeTarget(id="b"),
    )
    chart = observation.chart.model_copy(
        update={"relations": (*observation.chart.relations, theme)}
    )
    packet = build(
        v10, change(observation, chart=chart), ("g", "event"), policy="aligned-mentions/v2"
    )
    assert {p.role for e in packet.account.events for p in e.participants} >= {"theme"}
    assert packet.account.schema_version == "storymodel.account/v10"
