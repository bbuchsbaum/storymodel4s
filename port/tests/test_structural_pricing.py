"""Integration boundaries between sparse WL profiles and local chart pricing."""

from __future__ import annotations

import pytest
from test_chart_evidence import _chart, _inventory
from test_local_evidence import one_pair, rich, segmented_source

from storymodel.chart_evidence import ChartEvidence
from storymodel.local_evidence import (
    LocalCostPolicy,
    LocalEvidenceSpec,
    RecallSelection,
    SemanticCell,
    SemanticEstimate,
    derive_local_evidence,
)
from storymodel.local_reference import LocalReferenceSpec, local_reference
from storymodel.proposition import (
    Concept,
    ConceptKind,
    EmbeddedProposition,
    EmbeddingKind,
    Polarity,
    PropositionChart,
    chart_content_key,
)
from storymodel.source_transitions import SourceProjectionPolicy
from storymodel.structural import StructuralProgram


def _structural_request(
    unit: str,
    targets: tuple[str, ...] | None,
    source_charts,
    recall_charts,
    *,
    costs: LocalCostPolicy | None = None,
    projection: SourceProjectionPolicy | None = None,
) -> LocalEvidenceSpec:
    return LocalEvidenceSpec(
        schema_version="storymodel.local-evidence-spec/v3",
        units=(RecallSelection(unit=unit, targets=targets),),
        charts=ChartEvidence(source=source_charts, recall=recall_charts),
        structural=StructuralProgram(),
        costs=costs or LocalCostPolicy(weights={"structural": 1}, function_prior={}),
        projection=projection or SourceProjectionPolicy(),
    )


def _embedding_chart(*, crossed: bool) -> PropositionChart:
    """Same historical content projection, but different labelled embedding connectivity."""
    concepts = {
        "predicate": Concept(lemma="say", kind=ConceptKind.PREDICATE),
        "holder-a": Concept(lemma="holder-a", kind=ConceptKind.SPECIAL),
        "holder-b": Concept(lemma="holder-b", kind=ConceptKind.SPECIAL),
    }
    return PropositionChart(
        focus="predicate",
        concepts=concepts,
        embedded=(
            EmbeddedProposition(
                container="holder-b" if crossed else "holder-a",
                kind=EmbeddingKind.SPEECH,
                content="predicate",
            ),
        ),
    )


def test_structural_pricing_distinguishes_missing_empty_and_measured_maximum() -> None:
    source, recall, target, unit, _ = one_pair()
    nonempty = _chart()
    source_charts = _inventory(source, [(target.id, nonempty)])

    absent = derive_local_evidence(
        source,
        recall,
        _structural_request(unit.id, (target.id,), source_charts, _inventory(recall, [])),
    ).cells[0]
    assert absent.chart.structural.distance is None
    assert absent.chart.structural.missing_reason == "no-recall-chart"
    assert not absent.chart.eligible
    assert "structural" not in absent.eligible
    assert absent.support is None

    empty = PropositionChart(focus=None, concepts={})
    empty_cell = derive_local_evidence(
        source,
        recall,
        _structural_request(
            unit.id,
            (target.id,),
            source_charts,
            _inventory(recall, [(unit.id, empty)]),
        ),
    ).cells[0]
    assert empty_cell.chart.structural.distance is None
    assert empty_cell.chart.structural.missing_reason == "empty-recall-chart"
    assert "structural" not in empty_cell.measured
    assert empty_cell.excluded
    assert empty_cell.support == 0

    source_empty = derive_local_evidence(
        source,
        recall,
        _structural_request(
            unit.id,
            (target.id,),
            _inventory(source, [(target.id, empty)]),
            _inventory(recall, [(unit.id, nonempty)]),
        ),
    ).cells[0]
    assert source_empty.chart.structural.distance is None
    assert source_empty.chart.structural.missing_reason == "empty-source-chart"
    assert "structural" in source_empty.eligible
    assert "structural" not in source_empty.measured
    assert source_empty.support == 0

    maximum = derive_local_evidence(
        source,
        recall,
        _structural_request(
            unit.id,
            (target.id,),
            _inventory(source, [(target.id, _chart("source-only"))]),
            _inventory(recall, [(unit.id, _chart("recall-only"))]),
        ),
    ).cells[0]
    assert maximum.chart.structural.distance == 1.0
    assert maximum.terms["structural"] == 1.0
    assert "structural" in maximum.measured


def test_contradiction_precedes_structural_profile_preparation(monkeypatch) -> None:
    source, recall, target, unit, _ = one_pair()

    def forbidden(self: StructuralProgram, chart: PropositionChart):
        raise AssertionError("a contradicted chart pair must not prepare an WL profile")

    monkeypatch.setattr(StructuralProgram, "features", forbidden)
    result = derive_local_evidence(
        source,
        recall,
        _structural_request(
            unit.id,
            (target.id,),
            _inventory(source, [(target.id, _chart(polarity=Polarity.NEGATIVE))]),
            _inventory(recall, [(unit.id, _chart(polarity=Polarity.POSITIVE))]),
        ),
    ).cells[0]
    assert result.state.facets == ("polarity",)
    assert result.chart.structural.distance is None
    assert result.chart.structural.missing_reason == "all-charted-members-contradict"


def test_scene_reduction_uses_best_leaf_and_prepares_each_profile_once(monkeypatch) -> None:
    source, scene, states = segmented_source(second_predicate="PP")
    recall = rich(
        "recall", "PP", (("recall", 0, 2, None),), (("PP", 0, 2, "positive", "asserted", ()),)
    )
    unit = recall.units[0]
    rows = source.units[1:]
    calls: list[str] = []
    original = StructuralProgram.features

    def counted(self: StructuralProgram, chart: PropositionChart):
        calls.append(chart.focus or "empty")
        return original(self, chart)

    monkeypatch.setattr(StructuralProgram, "features", counted)
    policy = SourceProjectionPolicy(
        memberships={state.id: row.id for state, row in zip(states, rows)}
    )
    result = derive_local_evidence(
        source,
        recall,
        _structural_request(
            unit.id,
            (scene.id, states[0].id),
            _inventory(source, [(states[0].id, _chart()), (states[1].id, _chart("other"))]),
            _inventory(recall, [(unit.id, _chart())]),
            projection=policy,
        ),
    )
    cells = {cell.target: cell for cell in result.cells}
    assert cells[scene.id].chart.source_members == tuple(state.id for state in states)
    assert cells[scene.id].chart.structural.distance == 0.0
    distances = {
        member.member: member.structural.distance for member in cells[scene.id].chart.compared
    }
    assert distances == {
        states[0].id: 0.0,
        states[1].id: 1.0,
    }
    assert cells[states[0].id].chart.structural.distance == 0.0
    assert len(calls) == 3


def test_strict_table_only_separates_embedding_topology_when_structural_can_price() -> None:
    source, recall, target, _, _ = one_pair()
    recall = rich(
        "recall",
        "RR RR",
        (("recall", 0, 2, None), ("recall", 3, 5, None)),
        (),
    )
    first, second = recall.units
    straight, crossed = _embedding_chart(crossed=False), _embedding_chart(crossed=True)
    assert straight != crossed
    assert chart_content_key(straight) == chart_content_key(crossed)
    assert (
        StructuralProgram().features(straight).fingerprint
        != StructuralProgram().features(crossed).fingerprint
    )

    source_charts = _inventory(source, [(target.id, straight)])
    recall_charts = _inventory(recall, [(first.id, straight), (second.id, crossed)])
    measurements = tuple(
        SemanticCell(
            unit=unit.id,
            target=target.id,
            estimate=SemanticEstimate(status="observed", value=value),
        )
        for unit, value in ((first, 0.2), (second, 0.8))
    )

    def reference(costs: LocalCostPolicy, pricing: str):
        evidence = LocalEvidenceSpec(
            schema_version="storymodel.local-evidence-spec/v3",
            units=(RecallSelection(unit=first.id), RecallSelection(unit=second.id)),
            charts=ChartEvidence(source=source_charts, recall=recall_charts),
            structural=StructuralProgram(),
            semantic="table",
            semantic_cells=measurements,
            costs=costs,
        )
        return local_reference(
            source,
            recall,
            LocalReferenceSpec(
                evidence=evidence,
                pricing=pricing,  # type: ignore[arg-type]
                population="admitted-source-targets",
            ),
        )

    weighted = reference(
        LocalCostPolicy(weights={"structural": 1}, function_prior={}), "local-features"
    )
    assert {cell.unit: cell.terms["semantic"] for cell in weighted.cells} == {
        first.id: 0.2,
        second.id: 0.8,
    }
    semantic_only = LocalCostPolicy(
        weights={"semantic": 1, "structural": 0}, function_prior={}, distortion_penalty=0
    )
    for pricing in ("local-features", "measured-semantic"):
        with pytest.raises(ValueError, match="equal content pairs carry conflicting"):
            reference(semantic_only, pricing)


def test_structural_program_version_guards_require_chart_enabled_v3() -> None:
    source, recall, target, unit, _ = one_pair()
    charts = ChartEvidence(
        source=_inventory(source, [(target.id, _chart())]),
        recall=_inventory(recall, [(unit.id, _chart())]),
    )
    with pytest.raises(ValueError, match="v2 or v3"):
        LocalEvidenceSpec(units=(RecallSelection(unit=unit.id),), charts=charts)
    with pytest.raises(ValueError, match="v3"):
        LocalEvidenceSpec(
            schema_version="storymodel.local-evidence-spec/v2",
            units=(RecallSelection(unit=unit.id),),
            charts=charts,
            structural=StructuralProgram(),
        )
    with pytest.raises(ValueError, match="structural program"):
        LocalEvidenceSpec(
            schema_version="storymodel.local-evidence-spec/v3",
            units=(RecallSelection(unit=unit.id),),
            charts=charts,
        )


def test_scene_uses_farther_compatible_event_when_closer_event_contradicts() -> None:
    source, scene, states = segmented_source()
    _, recall, _, unit, _ = one_pair()
    base = _chart()
    query = base.model_copy(
        update={
            "concepts": {**base.concepts, "shared": Concept(lemma="x", kind=ConceptKind.ENTITY)}
        }
    )
    conflict = query.model_copy(update={"polarity": {"head": Polarity.NEGATIVE}})
    far = _chart("unrelated")
    program = StructuralProgram()
    profile = program.features(query)
    assert profile.distance(program.features(conflict)) == 0.5
    assert profile.distance(program.features(far)) == 1
    spec = _structural_request(
        unit.id,
        (scene.id,),
        _inventory(source, [(states[0].id, conflict), (states[1].id, far)]),
        _inventory(recall, [(unit.id, query)]),
        projection=SourceProjectionPolicy(
            memberships={
                state.id: row.id for state, row in zip(states, source.units[1:], strict=True)
            }
        ),
    )
    cell = derive_local_evidence(source, recall, spec).cells[0]
    members = {member.member: member for member in cell.chart.compared}
    assert members[states[0].id].excluded_by == ("polarity",)
    assert members[states[0].id].structural is None
    assert members[states[1].id].structural.distance == cell.terms["structural"] == 1
