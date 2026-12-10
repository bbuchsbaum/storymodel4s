"""Qualified occurrences survive archive reconstruction, replay and actual chart construction."""

import json
from hashlib import sha256
from pathlib import Path

import pytest
from test_chart_construction import plan, signed

from storymodel.chart_construction import construct_chart_situations
from storymodel.chart_evidence import ChartObservation, project_situation_charts
from storymodel.model import EventQualifiers
from storymodel.rich_account import situation_table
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
