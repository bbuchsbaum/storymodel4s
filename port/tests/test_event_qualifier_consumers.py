"""Qualified event consumers retain declarations without converting them into fidelity."""

from __future__ import annotations

import pytest
from test_alignment import control
from test_interview_projection import enriched, setup
from test_local_evidence import support
from test_rich_alignment import targets

from storymodel.accounts import make_account
from storymodel.alignment import align_account
from storymodel.chart_evidence import (
    AccountCharts,
    ChartEvidence,
    ChartObservation,
    project_situation_charts,
)
from storymodel.context_fidelity import _declared
from storymodel.interview_projection import project_interview_details
from storymodel.local_evidence import (
    LocalEvidenceSpec,
    RecallSelection,
    _contradictions,
    _situation_content,
    derive_local_evidence,
)
from storymodel.model import (
    Context,
    Document,
    Entity,
    Event,
    EventQualifiers,
    Participation,
    State,
    Unit,
)
from storymodel.proposition import ParticipantRole, Polarity
from storymodel.rich_account import (
    RichAccount,
    situation_table,
    upgrade_account,
    validate_rich_account,
)
from storymodel.serialization import digest
from storymodel.structural import StructuralProgram

POSITIVE = EventQualifiers(polarity="positive", modality="asserted")
NEGATIVE_INTENDED = EventQualifiers(polarity="negative", modality="intended")


def _events(source: EventQualifiers | None, recall: EventQualifiers | None, *, role="agent"):
    """One event on each side of a v10 account.

    Qualifiers are part of an event's identity, so each event is rebuilt and the recall
    detail is rebound to its new occurrence. `rich_control` cannot serve here: it turns
    every recall occurrence into a state.
    """
    # Roles outside the first six need v9, so the legacy control starts from an agent.
    legacy = control([("P", "X", "agent")], [("P", "X", "agent")])
    account = upgrade_account(legacy.model_copy(update={"schema_version": "storymodel.account/v3"}))
    rebuilt = {
        event.id: Event(
            side=event.side,
            context=event.context,
            predicate=event.predicate,
            participants=tuple(
                Participation(entity=p.entity, role=role, evidence=p.evidence)
                for p in event.participants
            ),
            evidence=event.evidence,
            qualifiers=source if event.side == "source" else recall,
        )
        for event in account.events
    }
    return validate_rich_account(
        account.model_copy(
            update={
                "schema_version": "storymodel.account/v10",
                "events": tuple(rebuilt.values()),
                "details": tuple(
                    detail.model_copy(update={"event": rebuilt[detail.event].id})
                    for detail in account.details
                ),
            }
        )
    )


def _side(account, side):
    return next(event for event in account.events if event.side == side)


def _one_side(paired, side):
    """Keep one side of a paired account, as chart projection and local evidence require."""
    return validate_rich_account(
        paired.model_copy(
            update={
                name: tuple(
                    row for row in getattr(paired, name) if getattr(row, "side", side) == side
                )
                for name in ("documents", "contexts", "events")
            }
            | {
                "units": tuple(
                    u for u in paired.units if u.kind == ("row" if side == "source" else "recall")
                ),
                "entities": tuple(
                    e
                    for e in paired.entities
                    if e.id in {p.entity for p in _side(paired, side).participants}
                ),
                "details": paired.details if side == "recall" else (),
                "inventories": paired.inventories if side == "recall" else (),
            }
        )
    )


def test_event_qualifiers_are_diagnostic_and_absence_is_unknown_not_agreement():
    perfective = POSITIVE.model_copy(update={"aspect": "perfective"})
    imperfective = NEGATIVE_INTENDED.model_copy(update={"aspect": "imperfective"})
    undeclared = align_account(_events(None, None))
    agreeing = align_account(_events(perfective, perfective))
    differing = align_account(_events(imperfective, perfective))
    one_sided = align_account(_events(None, perfective))

    def comparisons(result):
        (group,) = result.situations
        (candidate,) = group.candidates
        assert candidate.kind == "event" and candidate.eligible
        return tuple(
            getattr(candidate, name).comparison for name in ("polarity", "modality", "aspect")
        )

    assert comparisons(undeclared) == ("unknown",) * 3
    assert comparisons(one_sided) == ("unknown",) * 3
    assert comparisons(agreeing) == ("same-declared",) * 3
    assert comparisons(differing) == ("different-declared",) * 3
    candidate = differing.situations[0].candidates[0]
    assert (candidate.polarity.recall, candidate.polarity.source) == ("positive", "negative")
    assert (candidate.aspect.recall, candidate.aspect.source) == ("perfective", "imperfective")
    # Diagnostics cannot create, remove, or choose a reference hypothesis.
    assert targets(differing) == targets(agreeing) == targets(undeclared)
    assert targets(undeclared)[0][:2] == ("attempted", "resolved")


def test_events_before_v10_report_no_qualifier_comparison_and_no_aspect_field():
    legacy = control([("P", "X", "agent")], [("P", "X", "agent")])
    account = upgrade_account(legacy.model_copy(update={"schema_version": "storymodel.account/v3"}))
    (candidate,) = align_account(account).situations[0].candidates
    assert candidate.polarity.comparison == candidate.modality.comparison == "not-applicable"
    assert candidate.aspect is None and "aspect" not in candidate.model_dump(mode="json")


def test_local_distortion_observes_event_declarations_including_negative_intended():
    def contents(source, recall):
        account = _events(source, recall)
        documents = {document.id: document.text for document in account.documents}
        labels = {entity.id: entity.label for entity in account.entities}
        contexts = {context.id: context.kind for context in account.contexts}
        return tuple(
            _situation_content(_side(account, side), labels, contexts, documents, False)
            for side in ("recall", "source")
        )

    assert _contradictions(*contents(NEGATIVE_INTENDED, POSITIVE), True, False) == (
        "polarity",
        "modality",
    )
    assert _contradictions(*contents(POSITIVE, POSITIVE), True, False) == ()
    # An undeclared event stays unknown: it neither contradicts nor confirms a declaration.
    assert _contradictions(*contents(None, POSITIVE), True, False) == ()
    recall, source = contents(None, NEGATIVE_INTENDED)
    assert (source.polarity, source.modality) == ("unknown", "unknown")
    assert (recall.polarity, recall.modality) == ("negative", "intended")
    # The Scala cost model reads necessity as assertion and probability as possibility.
    for declared, read in (("necessary", "asserted"), ("probable", "possible")):
        recall, _ = contents(None, EventQualifiers(polarity="positive", modality=declared))
        assert recall.modality == read


def test_chart_projection_retains_event_qualifiers_exact_head_polarity_and_expanded_roles():
    qualifier = EventQualifiers(polarity="negative", modality="intended", aspect="habitual")
    for side, declared in (("source", (qualifier, None)), ("recall", (None, qualifier))):
        account = _one_side(_events(*declared, role="theme"), side)
        charts = project_situation_charts(account)
        (observation,) = charts.observations
        assert observation.producer == "storymodel.accepted-situation-chart/v4"
        assert observation.event_qualifiers == qualifier
        assert observation.chart.polarity_of(observation.chart.focus).value == "negative"
        # The v4 recipe keeps the v9 role vocabulary; it does not fall back to the v2 subset.
        (relation,) = observation.chart.relations
        assert relation.role.normalized == ParticipantRole.THEME
        assert charts._bind(account, side) == {observation.owner: observation}
        # A v4 projection is recomputed like its predecessors; an altered copy is refused.
        altered = ChartObservation(**observation.model_dump(exclude={"id", "alignments"}))
        with pytest.raises(ValueError, match="generated chart differs"):
            charts.model_copy(update={"observations": (altered,)})._bind(account, side)

        # A recorded chart on the accepted event must repeat that event's own declaration.
        def recorded(event_qualifiers, chart=observation.chart):
            return AccountCharts(
                account_sha256=digest(account.model_dump(mode="json")),
                observations=(
                    ChartObservation(
                        owner=observation.owner,
                        support=observation.support,
                        producer="recorded-parser/v1",
                        receipt_sha256="0" * 64,
                        chart=chart,
                        event_qualifiers=event_qualifiers,
                    ),
                ),
            )

        assert recorded(qualifier)._bind(account, side)
        asserted = observation.chart.model_copy(
            update={"polarity": {observation.chart.focus: Polarity.POSITIVE}}
        )
        with pytest.raises(ValueError, match="differs from the accepted event"):
            recorded(POSITIVE, asserted)._bind(account, side)
        # A parser's chart records no declaration. It binds when its focus carries the
        # declared polarity. Chart comparison reads polarity from the chart, so one that is
        # silent or says otherwise would replace the event's denial and is refused.
        assert recorded(None)._bind(account, side)
        silent = observation.chart.model_copy(update={"polarity": {}})
        for chart in (silent, asserted):
            with pytest.raises(ValueError, match="accepted event's declared polarity"):
                recorded(None, chart)._bind(account, side)
        # Recipes before v4 cannot describe a declaration, so their label is refused.
        relabelled = ChartObservation(
            **{
                **observation.model_dump(exclude={"id"}),
                "producer": "storymodel.accepted-situation-chart/v3",
            }
        )
        with pytest.raises(ValueError, match="requires chart projection v4"):
            charts.model_copy(update={"observations": (relabelled,)})._bind(account, side)


def test_recorded_event_qualifiers_cannot_be_attached_to_an_accepted_state():
    account = _events(None, None)
    source = _side(account, "source")
    state = State(
        side="source",
        context=source.context,
        predicate=source.predicate,
        participants=source.participants,
        evidence=source.evidence,
        polarity="positive",
        modality="asserted",
    )
    only_source = validate_rich_account(
        account.model_copy(
            update={
                "documents": tuple(d for d in account.documents if d.side == "source"),
                "contexts": tuple(c for c in account.contexts if c.side == "source"),
                "units": tuple(u for u in account.units if u.kind == "row"),
                "entities": tuple(
                    e for e in account.entities if e.id in {p.entity for p in source.participants}
                ),
                "events": (),
                "states": (state,),
                "details": (),
                "inventories": (),
            }
        )
    )
    (projected,) = project_situation_charts(only_source).observations
    assert projected.event_qualifiers is None
    forged = AccountCharts(
        account_sha256=digest(only_source.model_dump(mode="json")),
        observations=(
            ChartObservation(
                owner=state.id,
                support=projected.support,
                producer="recorded-parser/v1",
                receipt_sha256="0" * 64,
                chart=projected.chart,
                event_qualifiers=POSITIVE,
            ),
        ),
    )
    with pytest.raises(ValueError, match="differs from the accepted event"):
        forged._bind(only_source, "source")


def test_assessor_questions_show_event_declarations_only_where_they_can_exist():
    habitual = NEGATIVE_INTENDED.model_copy(update={"aspect": "habitual"})
    account = _events(habitual, None)
    source, recall = _side(account, "source"), _side(account, "recall")
    assert _declared(source, "storymodel.account/v10") == {
        "polarity": "negative",
        "modality": "intended",
        "aspect": "habitual",
    }
    # Null is an undeclared event. It is neither the declared value "unknown" nor an assertion.
    assert _declared(recall, "storymodel.account/v10") == {"polarity": None, "modality": None}
    # Before v10 no event can declare anything, so earlier prompts keep their exact fields.
    assert _declared(recall, "storymodel.account/v9") == {}
    state = State(
        side="recall",
        context=recall.context,
        predicate=recall.predicate,
        evidence=recall.evidence,
        polarity="negative",
        modality="possible",
    )
    for version in ("storymodel.account/v4", "storymodel.account/v10"):
        assert _declared(state, version) == {"polarity": "negative", "modality": "possible"}


@pytest.mark.parametrize(
    ("version", "qualifiers", "kinds"),
    [
        # Before v10 an event cannot declare qualifiers, and the earlier reading is kept.
        ("storymodel.account/v9", None, ["participant", "perceptual"]),
        ("storymodel.account/v10", POSITIVE, ["participant", "perceptual"]),
        # From v10 an undeclared, denied, unrealized or unknown event is not an experience.
        ("storymodel.account/v10", None, ["event", "participant"]),
        ("storymodel.account/v10", NEGATIVE_INTENDED, ["event", "participant"]),
        (
            "storymodel.account/v10",
            EventQualifiers(polarity="negative", modality="asserted"),
            ["event", "participant"],
        ),
        (
            "storymodel.account/v10",
            EventQualifiers(polarity="positive", modality="intended"),
            ["event", "participant"],
        ),
        (
            "storymodel.account/v10",
            EventQualifiers(polarity="unknown", modality="asserted"),
            ["event", "participant"],
        ),
    ],
)
def test_v10_experience_projection_requires_explicit_positive_assertion(version, qualifiers, kinds):
    args, _, graph = setup(("hear BB",))
    support = graph.units[0].support
    holder = Entity.create(graph.documents[0].id, "other", (support,))
    hearing = Event(
        side="recall",
        context=graph.contexts[0].id,
        predicate="hear",
        evidence=(support,),
        participants=(Participation(entity=holder.id, role="experiencer", evidence=(support,)),),
        qualifiers=qualifiers,
    )
    account = enriched(graph, schema_version=version, events=(hearing,), entities=(holder,))
    projected = project_interview_details(*args, account, experience_predicates=True)
    assert sorted(detail.kind for detail in projected.account.details) == kinds


def test_structural_term_reads_the_projected_head_polarity():
    """A projected chart carries the declared polarity, and the kernel labels predicates with it.

    Declared against undeclared therefore differs at one price whichever polarity was
    declared, exactly as a state of unknown polarity differs from a positive state.
    """
    unknown = EventQualifiers(polarity="unknown", modality="unknown")
    negative = EventQualifiers(polarity="negative", modality="asserted")

    def priced(source, recall):
        paired = _events(source, recall)
        s, r = _one_side(paired, "source"), _one_side(paired, "recall")
        spec = LocalEvidenceSpec(
            schema_version="storymodel.local-evidence-spec/v4",
            units=(RecallSelection(unit=r.units[0].id),),
            charts=ChartEvidence(
                source=project_situation_charts(s), recall=project_situation_charts(r)
            ),
            structural=StructuralProgram(),
        )
        cell = next(
            c for c in derive_local_evidence(s, r, spec).cells if c.target == s.events[0].id
        )
        return cell.state.facets, cell.terms.get("structural")

    for same in ((None, None), (POSITIVE, POSITIVE), (negative, negative), (unknown, None)):
        assert priced(*same) == ((), 0.0)
    facets, one_sided = priced(POSITIVE, None)
    assert facets == () and one_sided > 0
    assert priced(None, POSITIVE) == priced(negative, None) == ((), one_sided)
    # A declared conflict is a facet, and an excluded pair has no structural estimate.
    assert priced(negative, POSITIVE) == (("polarity",), None)


@pytest.mark.parametrize(
    ("declared", "state"),
    [
        (None, ("source", ())),
        (EventQualifiers(polarity="positive", modality="unknown"), ("source", ())),
        (POSITIVE, ("distorted", ("context",))),
        (EventQualifiers(polarity="positive", modality="necessary"), ("distorted", ("context",))),
    ],
)
def test_only_an_asserted_recall_event_conflicts_with_reported_source_content(declared, state):
    source_text = Document.create("reported", "source", "PP")
    root = Context(side="source", kind="narrated")
    cited = support(source_text, 0, 2)
    reported = Context(side="source", kind="reported", parent=root.id, evidence=(cited,))
    target = Event(side="source", context=reported.id, predicate="PP", evidence=(cited,))
    source = validate_rich_account(
        RichAccount(
            schema_version="storymodel.account/v9",
            documents=(source_text,),
            units=(),
            contexts=(root, reported),
            events=(target,),
            recipe=make_account((source_text,), contexts=(root, reported)).recipe,
            export_permission="allowed",
        )
    )
    recall_text = Document.create("recall-PP", "recall", "PP")
    world = Context(side="recall", kind="narrated")
    said = support(recall_text, 0, 2)
    unit = Unit(kind="recall", support=said)
    event = Event(
        side="recall", context=world.id, predicate="PP", evidence=(said,), qualifiers=declared
    )
    recall = validate_rich_account(
        RichAccount(
            schema_version="storymodel.account/v10",
            documents=(recall_text,),
            units=(unit,),
            contexts=(world,),
            events=(event,),
            recipe=make_account((recall_text,), contexts=(world,)).recipe,
            export_permission="allowed",
        )
    )
    spec = LocalEvidenceSpec(
        units=(RecallSelection(unit=unit.id, situation=event.id, targets=(target.id,)),)
    )
    (cell,) = derive_local_evidence(source, recall, spec).cells
    assert (cell.state.kind, cell.state.facets) == state


def test_an_event_without_an_aspect_keeps_the_field_off_the_wire():
    account = _events(POSITIVE, None)
    rows = {row.situation: row.model_dump(mode="json") for row in situation_table(account)}
    declared, undeclared = (rows[_side(account, side).id] for side in ("source", "recall"))
    assert (declared["polarity"], declared["modality"]) == ("positive", "asserted")
    assert (undeclared["polarity"], undeclared["modality"]) == (None, None)
    assert "aspect" not in declared and "aspect" not in undeclared
    # A null aspect on the wire would change the identity of every event without one.
    wire = _side(account, "source").model_dump(mode="json")["qualifiers"]
    assert wire == {"polarity": "positive", "modality": "asserted"}
