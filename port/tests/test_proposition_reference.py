import math

import pytest
from test_chart_evidence import _chart, _inventory
from test_local_evidence import rich
from test_local_reference import _measured_policy

from storymodel.chart_evidence import ChartEvidence
from storymodel.local_evidence import (
    LocalEvidenceSpec,
    RecallSelection,
    SemanticCell,
    SemanticEstimate,
)
from storymodel.local_reference import (
    LocalReferenceSpec,
    PropositionMeasurement,
    PropositionReferenceSpec,
    local_reference,
    proposition_reference,
)
from storymodel.model import Detail, Span, Support, Unit


def accounts():
    states = (
        ("alpha", 0, 2, "positive", "asserted", ()),
        ("beta", 3, 5, "positive", "asserted", ()),
    )
    return (
        rich("source", "AA BB", (), states),
        rich("recall", "AA BB CC", (("recall", 0, 5, None), ("recall", 6, 8, None)), states),
    )


def recipe(recall, *, selections=None, **evidence):
    return LocalReferenceSpec(
        evidence=LocalEvidenceSpec(
            schema_version="storymodel.local-evidence-spec/v4",
            units=selections or tuple(RecallSelection(unit=u.id) for u in recall.units),
            costs=_measured_policy(),
            **evidence,
        ),
        pricing="measured-semantic",
        population="admitted-source-targets",
    )


def test_each_claim_prices_only_its_own_cited_words_and_keeps_parent_identity():
    source, recall = accounts()
    result = proposition_reference(
        source, recall, PropositionReferenceSpec(reference=recipe(recall))
    )
    unit, empty = result.units
    assert (unit.unit, empty.unit) == tuple(u.id for u in recall.units)
    assert empty.claims == ()
    expected = {s.predicate: s.id for s in source.states}
    for claim, state in zip(unit.claims, recall.states, strict=True):
        assert (claim.situation, claim.evidence) == (state.id, state.evidence)
        assert claim.retrieval.unit == claim.reference.unit == unit.unit
        assert claim.retrieval.situation == state.id
        assert {c.unit for c in claim.cells} == {unit.unit}
        costs = {c.target: c.total for c in claim.cells}
        assert costs == {k: float(k != expected[state.predicate]) for k in expected.values()}
        weights = {m.state.anchor: m.weight for m in claim.reference.mass}
        assert weights[expected[state.predicate]] > 0.5
        assert math.fsum(weights.values()) == pytest.approx(1)
    with pytest.raises(ValueError, match="several situations"):
        local_reference(source, recall, recipe(recall))


def test_selection_can_keep_two_claims_on_one_target_or_preserve_an_empty_unit():
    source, recall = accounts()
    target = source.states[0].id
    unit = recall.units[0].id
    ids = tuple(s.id for s in reversed(recall.states))
    observed = SemanticEstimate(status="observed", value=0.2)
    spec = PropositionReferenceSpec(
        reference=recipe(recall, semantic="table"),
        situations={unit: ids},
        measurements=tuple(
            PropositionMeasurement(situation=k, target=target, estimate=observed) for k in ids
        ),
    )
    claims = proposition_reference(source, recall, spec).units[0].claims
    assert tuple(c.situation for c in claims) == ids
    assert [[(m.state.anchor, m.weight) for m in c.reference.mass] for c in claims] == [
        [(target, 1.0)],
        [(target, 1.0)],
    ]
    partly = spec.model_copy(update={"measurements": spec.measurements[:1]})
    first, second = proposition_reference(source, recall, partly).units[0].claims
    assert first.retrieval.observed == 1 and first.reference.status == "computed"
    assert second.retrieval.missing == 2 and second.reference.status == "unranked"
    assert second.reference.mass == ()
    none = PropositionReferenceSpec(reference=recipe(recall), situations={unit: ()})
    assert all(u.claims == () for u in proposition_reference(source, recall, none).units)


def test_proposition_measurements_reject_wrong_scope_and_duplicates():
    source, recall = accounts()
    unit = recall.units[0].id
    claim = recall.states[0].id
    estimate = SemanticEstimate(status="observed", value=0.5)
    cell = SemanticCell(unit=unit, target=source.states[0].id, estimate=estimate)
    measured = PropositionMeasurement(situation=claim, target=cell.target, estimate=estimate)
    reference = recipe(recall, semantic="table")
    with pytest.raises(ValueError, match="unit-owned"):
        PropositionReferenceSpec(reference=recipe(recall, semantic="table", semantic_cells=(cell,)))
    with pytest.raises(ValueError, match="duplicate proposition measurement"):
        PropositionReferenceSpec(reference=reference, measurements=(measured, measured))
    with pytest.raises(ValueError, match="table semantics"):
        PropositionReferenceSpec(reference=recipe(recall), measurements=(measured,))
    for wrong in [
        measured.model_copy(update={"situation": unit}),
        measured.model_copy(update={"target": claim}),
    ]:
        with pytest.raises(ValueError, match="outside selected situations or source anchors"):
            proposition_reference(
                source, recall, PropositionReferenceSpec(reference=reference, measurements=(wrong,))
            )
    with pytest.raises(ValueError, match="outside selected situations"):
        proposition_reference(
            source,
            recall,
            PropositionReferenceSpec(
                reference=reference, situations={unit: ()}, measurements=(measured,)
            ),
        )


def test_overlapping_utterances_require_unambiguous_assignment_and_holes_exclude_claims():
    source, recall = accounts()
    doc = recall.documents[0].id
    whole = recall.units[0]
    # The second claim ends in the unit but starts in its gap.
    gapped = Unit(
        kind="recall",
        support=Support(document=doc, spans=(Span(start=0, end=2), Span(start=4, end=5))),
    )
    recall = recall.model_copy(update={"units": (whole, gapped)})
    spec = recipe(recall)
    with pytest.raises(ValueError, match="selected in several units"):
        proposition_reference(source, recall, PropositionReferenceSpec(reference=spec))
    first, second = recall.states
    override = PropositionReferenceSpec(reference=spec, situations={whole.id: (second.id,)})
    result = proposition_reference(source, recall, override)
    assert [[c.situation for c in u.claims] for u in result.units] == [[second.id], [first.id]]
    with pytest.raises(ValueError, match="all evidence within"):
        proposition_reference(
            source,
            recall,
            PropositionReferenceSpec(
                reference=spec, situations={whole.id: (), gapped.id: (second.id,)}
            ),
        )


def test_parent_chart_stays_with_owner_and_each_claim_uses_only_its_chart():
    source, recall = accounts()
    unit = recall.units[0].id
    first, _ = recall.states
    recall_charts = _inventory(recall, [(unit, _chart("whole")), (first.id, _chart("alpha"))])
    source_charts = _inventory(source, [(s.id, _chart(s.predicate)) for s in source.states])
    reference = recipe(recall, charts=ChartEvidence(source=source_charts, recall=recall_charts))
    owner = proposition_reference(
        source, recall, PropositionReferenceSpec(reference=reference)
    ).units[0]
    parent_chart, child_chart = recall_charts.observations
    assert owner.unit_chart == parent_chart.id
    left, right = owner.claims
    assert {c.chart.recall_observation for c in left.cells} == {child_chart.id}
    assert {c.chart.recall_observation for c in right.cells} == {None}


def test_only_perceptual_details_linked_to_the_claim_contribute_to_its_cost():
    source, recall = accounts()
    unit = recall.units[0]
    first, second = recall.states
    recall = recall.model_copy(
        update={
            "details": (
                Detail(
                    unit=unit.id,
                    kind="perceptual",
                    content="AA",
                    support=first.evidence[0],
                    event=first.id,
                    address="target",
                ),
                Detail(
                    unit=unit.id,
                    kind="perceptual",
                    content="BB",
                    support=second.evidence[0],
                    address="target",
                ),
            )
        }
    )
    spec = PropositionReferenceSpec(
        reference=LocalReferenceSpec(
            evidence=LocalEvidenceSpec(units=(RecallSelection(unit=unit.id),))
        )
    )
    left, right = proposition_reference(source, recall, spec).units[0].claims
    assert {c.target: c.terms["sensory"] for c in left.cells} == {
        source.states[0].id: 0.0,
        source.states[1].id: 1.0,
    }
    assert all(
        "sensory" not in c.terms and c.missing["sensory"] == "all-missing" for c in right.cells
    )
