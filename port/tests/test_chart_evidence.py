"""Verify occurrence binding, assessed support, gating and end-to-end chart pricing."""

import json
from pathlib import Path

import pytest
from test_local_evidence import one_pair, rich, segmented_source

from storymodel.chart_evidence import (
    AccountCharts,
    ChartAlignment,
    ChartEvidence,
    ChartObservation,
    project_situation_charts,
)
from storymodel.cli import main
from storymodel.local_evidence import (
    LocalCostPolicy,
    LocalEvidenceSpec,
    RecallSelection,
    SemanticCell,
    SemanticEstimate,
    derive_local_evidence,
    infer_accounts,
)
from storymodel.local_reference import LocalReferenceSpec, local_reference
from storymodel.proposition import Concept, ConceptKind, Polarity, PropositionChart
from storymodel.serialization import digest


def _chart(label="p", *, name="head", polarity=Polarity.POSITIVE):
    return PropositionChart(
        focus=name,
        concepts={name: Concept(kind=ConceptKind.PREDICATE, lemma=label)},
        polarity={name: polarity},
    )


def _inventory(account, pairs):
    owners = {s.id: s.evidence for s in account._situations()}
    owners.update({u.id: (u.support,) for u in account.units})
    return AccountCharts(
        account_sha256=digest(account.model_dump(mode="json")),
        observations=tuple(
            ChartObservation(
                owner=k,
                support=owners[k],
                chart=c,
                producer="synthetic-replay/v1",
                receipt_sha256=digest(c.model_dump(mode="json")),
            )
            for k, c in pairs
        ),
    )


def _request(unit, anchors, source_charts, recall_charts, **options):
    return LocalEvidenceSpec(
        schema_version="storymodel.local-evidence-spec/v2",
        units=(RecallSelection(unit=unit.id, targets=anchors),),
        charts=ChartEvidence(source=source_charts, recall=recall_charts),
        **options,
    )


def test_chart_distance_changes_price_but_a_conflict_gates_before_price():
    source, recall, target, unit, _ = one_pair()
    plain = LocalEvidenceSpec(units=(RecallSelection(unit=unit.id, targets=(target.id,)),))
    baseline = derive_local_evidence(source, recall, plain).cells[0]
    assert baseline.state.kind == "source" and "chart" not in baseline.eligible
    r = _inventory(recall, [(unit.id, _chart())])
    cfg = LocalCostPolicy(weights={"chart": 1}, function_prior={})
    cells = []
    for graph in (_chart(), _chart("q"), _chart(polarity=Polarity.NEGATIVE)):
        spec = _request(unit, (target.id,), _inventory(source, [(target.id, graph)]), r, costs=cfg)
        cells.append(derive_local_evidence(source, recall, spec).cells[0])
    exact, other, conflict = cells
    # Scala gives 0.15 for no matching heads and no partiality penalty.
    assert exact.total == exact.terms["chart"] == 0
    assert other.total == other.terms["chart"] == pytest.approx(0.85)
    assert exact.support == other.support == 1
    assert conflict.state.kind == "distorted" and conflict.state.facets == ("polarity",)
    assert conflict.chart.compared[0].comparison.structural_score == 1
    assert conflict.chart.compared[0].excluded_by == ("polarity",)
    assert conflict.chart.distance is None
    assert conflict.chart.missing_reason == "all-charted-members-contradict"
    assert conflict.total is None and conflict.excluded and conflict.support == 0
    assert "chart" in conflict.eligible and "chart" not in conflict.measured


def test_missing_chart_is_distinct_from_an_observed_empty_chart():
    source, recall, target, unit, _ = one_pair()
    absent = _inventory(recall, [])
    empty = PropositionChart(focus=None, concepts={})
    charted = _inventory(source, [(target.id, empty)])
    missing = derive_local_evidence(
        source, recall, _request(unit, (target.id,), charted, absent)
    ).cells[0]
    observed = derive_local_evidence(
        source,
        recall,
        _request(unit, (target.id,), charted, _inventory(recall, [(unit.id, empty)])),
    ).cells[0]
    assert missing.chart.missing_reason == "no-recall-chart" and missing.chart.distance is None
    assert missing.chart.charted_members == (target.id,) and "chart" not in missing.eligible
    assert observed.chart.distance == pytest.approx(0.85)
    assert "chart" in observed.measured and observed.chart.missing_reason is None


def test_chart_gate_precedence_keeps_modality_and_restores_a_faithful_mode():
    source = rich("source", "X", (), (("p", 0, 1, "negative", "intended", ()),))
    recall = rich(
        "recall", "R", (("recall", 0, 1, None),), (("p", 0, 1, "positive", "asserted", ()),)
    )
    target, unit = source.states[0], recall.units[0]
    q = _request(
        unit,
        (target.id,),
        _inventory(source, [(target.id, _chart())]),
        _inventory(recall, [(unit.id, _chart())]),
    )
    assert derive_local_evidence(source, recall, q).cells[0].state.facets == ("modality",)
    source2 = rich("source", "X", (), (("p", 0, 1, "negative", "asserted", ()),))
    target2 = source2.states[0]
    q2 = _request(
        unit, (target2.id,), _inventory(source2, [(target2.id, _chart())]), q.charts.recall
    )
    assert derive_local_evidence(source2, recall, q2).cells[0].state.kind == "source"


def test_projection_receipts_reject_foreign_escaped_or_modified_observations():
    source, recall, target, unit, recall_state = one_pair()
    s = project_situation_charts(source)
    r = project_situation_charts(recall)
    q = _request(unit, (target.id,), s, r)
    exact = derive_local_evidence(source, recall, q)
    assert exact.cells[0].chart.distance == 0
    record = s.observations[0]

    def changed(**kwargs):
        # Fresh content identity: a syntactically valid but falsely attributed observation.
        return ChartObservation.model_validate({**record.model_dump(exclude={"id"}), **kwargs})

    for inventory, reason in [
        (s.model_copy(update={"account_sha256": "0" * 64}), "different account revision"),
        (_inventory(recall, [(unit.id, _chart())]), "different account revision"),
        (
            s.model_copy(update={"observations": (changed(owner="another-occurrence"),)}),
            "unknown source",
        ),
        (
            s.model_copy(
                update={"observations": (changed(support=(unit.support,), alignments=()),)}
            ),
            "escapes",
        ),
        (
            s.model_copy(
                update={"observations": (changed(chart=_chart("forged"), alignments=()),)}
            ),
            "generated chart differs",
        ),
    ]:
        with pytest.raises(ValueError, match=reason):
            derive_local_evidence(
                source,
                recall,
                q.model_copy(update={"charts": ChartEvidence(source=inventory, recall=r)}),
            )
    duplicate = _inventory(recall, [(unit.id, _chart()), (recall_state.id, _chart())])
    with pytest.raises(ValueError, match="both recall unit and selected situation"):
        derive_local_evidence(
            source,
            recall,
            q.model_copy(update={"charts": ChartEvidence(source=s, recall=duplicate)}),
        )


def test_strict_table_uses_chart_content_but_ignores_concept_ids_and_receipts():
    source, scene, states = segmented_source(second_predicate="PP")
    # Two recall occurrences with identical input text, slots, and separate IDs.
    recall = rich("recall", "R R", (("recall", 0, 1, None), ("recall", 2, 3, None)), ())
    a, b = recall.units
    t = states[0].id
    src = _inventory(source, [(s.id, _chart()) for s in states])
    measurements = tuple(
        SemanticCell(unit=u.id, target=t, estimate=SemanticEstimate(status="observed", value=v))
        for u, v in ((a, 0.2), (b, 0.8))
    )

    def measure(second):
        spec = LocalEvidenceSpec(
            schema_version="storymodel.local-evidence-spec/v2",
            units=tuple(RecallSelection(unit=u.id) for u in (a, b)),
            charts=ChartEvidence(
                source=src, recall=_inventory(recall, [(a.id, _chart()), (b.id, second)])
            ),
            semantic="table",
            semantic_cells=measurements,
        )
        return local_reference(source, recall, LocalReferenceSpec(evidence=spec))

    with pytest.raises(ValueError, match="conflicting local reference measurements"):
        measure(_chart(name="renamed"))
    scored = measure(_chart("different", name="renamed"))
    assert [c.terms["semantic"] for c in scored.cells if c.target == t] == [0.2, 0.8]


def test_chart_spec_is_explicit_and_v1_keeps_its_existing_wire_shape():
    source, recall, target, unit, _ = one_pair()
    v1 = LocalEvidenceSpec(units=(RecallSelection(unit=unit.id, targets=(target.id,)),))
    assert "charts" not in v1.model_dump(mode="json")
    plain = derive_local_evidence(source, recall, v1).model_dump(mode="json")
    assert (
        plain["schema_version"] == "storymodel.local-evidence/v1"
        and "chart" not in plain["cells"][0]
    )
    with pytest.raises(ValueError, match="v2"):
        derive_local_evidence(
            source,
            recall,
            v1.model_copy(
                update={
                    "charts": ChartEvidence(
                        source=project_situation_charts(source),
                        recall=project_situation_charts(recall),
                    )
                }
            ),
        )


def test_cli_replays_charts_and_refuses_receipt_tampering_and_export_denial(tmp_path):
    source, recall, target, unit, _ = one_pair()
    q = _request(
        unit, (target.id,), project_situation_charts(source), project_situation_charts(recall)
    )
    result = infer_accounts(source, recall, q)
    paths = []
    for name, artifact in [("s", source), ("r", recall), ("q", q)]:
        p = tmp_path / f"{name}.json"
        p.write_text(artifact.model_dump_json())
        paths.append(str(p))
    out = tmp_path / "result.json"
    assert main(["infer-accounts", *paths, "--output", str(out)]) == 0
    assert json.loads(out.read_bytes()) == result.model_dump(mode="json")
    assert main(["verify-account-inference", *paths, str(out)]) == 0
    raw = json.loads(out.read_bytes())
    raw["evidence"]["cells"][0]["chart"]["distance"] = 0.75
    out.write_text(json.dumps(raw))
    assert main(["verify-account-inference", *paths, str(out)]) == 2
    Path(paths[1]).write_text(
        recall.model_copy(update={"export_permission": "denied"}).model_dump_json()
    )
    denied = tmp_path / "denied.json"
    assert main(["infer-accounts", *paths, "--output", str(denied)]) == 2 and not denied.exists()


def test_strict_reference_refuses_incompatible_tied_readings():
    from test_proposition import ambiguous_pair

    from storymodel.chart_evidence import AmbiguousChartGates

    a, b = ambiguous_pair()
    source, recall, target, unit, _ = one_pair()
    q = _request(
        unit, None, _inventory(source, [(target.id, b)]), _inventory(recall, [(unit.id, a)])
    )
    with pytest.raises(AmbiguousChartGates) as rejected:
        local_reference(source, recall, LocalReferenceSpec(evidence=q))
    assert rejected.value.unit == unit.id and rejected.value.member == target.id
    assert set(rejected.value.comparison.gate_readings) == {
        ("polarity-conflict",),
        ("role-reversal",),
    }


def test_generated_chart_keeps_contextual_content_embedded():
    from storymodel.model import Context
    from storymodel.proposition import EmbeddingKind
    from storymodel.rich_account import validate_rich_account

    source, recall, target, unit, _ = one_pair()
    root = source.contexts[0]
    reported = Context(side="source", kind="reported", parent=root.id, evidence=target.evidence)
    held = type(target).model_validate(
        {**target.model_dump(exclude={"id"}), "context": reported.id}
    )
    source = validate_rich_account(
        source.model_copy(update={"contexts": (root, reported), "states": (held,)})
    )
    graphs = project_situation_charts(source)
    graph = graphs.observations[0].chart
    assert graph.embedding_kinds("predicate") == {EmbeddingKind.SPEECH}
    q = _request(unit, (held.id,), graphs, project_situation_charts(recall))
    assert derive_local_evidence(source, recall, q).cells[0].state.facets == ("context",)


def test_strict_segment_measurements_distinguish_charts_on_their_members():
    from storymodel.source_transitions import SourceProjectionPolicy

    source = rich(
        "source",
        "AA AA",
        (("row", 0, 2, None), ("row", 3, 5, None)),
        (("p", 0, 2, "positive", "asserted", ()), ("p", 3, 5, "positive", "asserted", ())),
    )
    recall = rich("recall", "AA", (("recall", 0, 2, None),), ())
    unit = recall.units[0]
    rows = sorted(source.units, key=lambda r: r.support.spans[0].start)
    states = sorted(source.states, key=lambda s: s.evidence[0].spans[0].start)
    policy = SourceProjectionPolicy(
        memberships={s.id: r.id for s, r in zip(states, rows, strict=True)}
    )

    def measure(second):
        evidence = LocalEvidenceSpec(
            schema_version="storymodel.local-evidence-spec/v2",
            projection=policy,
            units=(RecallSelection(unit=unit.id),),
            semantic="table",
            semantic_cells=tuple(
                SemanticCell(
                    unit=unit.id, target=r.id, estimate=SemanticEstimate(status="observed", value=v)
                )
                for r, v in zip(rows, (0.2, 0.8), strict=True)
            ),
            charts=ChartEvidence(
                source=_inventory(source, [(states[0].id, _chart()), (states[1].id, second)]),
                recall=_inventory(recall, [(unit.id, _chart())]),
            ),
        )
        return local_reference(source, recall, LocalReferenceSpec(evidence=evidence, level=1))

    with pytest.raises(ValueError, match="conflicting local reference measurements"):
        measure(_chart(name="renamed"))
    result = measure(_chart("other"))
    assert {c.target: c.terms["semantic"] for c in result.cells} == {
        rows[0].id: 0.2,
        rows[1].id: 0.8,
    }


def test_grounded_projection_preserves_cited_roles_and_does_not_borrow_entity_mentions():
    from test_local_evidence import support

    source = rich(
        "source",
        "A Q A",
        (),
        (
            ("p", 0, 1, "positive", "asserted", (("agent", "A"),)),
            ("p", 4, 5, "positive", "asserted", ()),
        ),
    )
    from storymodel.model import Participation
    from storymodel.rich_account import validate_rich_account

    original, other = source.states
    entity = source.entities[0]
    right = support(source.documents[0], 4, 5)
    repeated = type(other).model_validate(
        {
            **other.model_dump(exclude={"id"}),
            "participants": (Participation(entity=entity.id, role="agent", evidence=(right,)),),
        }
    )
    source = validate_rich_account(source.model_copy(update={"states": (original, repeated)}))
    first, second = project_situation_charts(source).observations
    assert first.supports_for(entity.id) == entity.evidence
    assert second.supports_for(entity.id) == ()
    assert second.supports_for(second.chart.relations[0]) == (right,)
    assert second.supports_for("predicate") == (right,)


def test_external_alignment_checks_discontinuous_utf16_evidence_at_consumption():
    from test_local_evidence import support

    from storymodel.model import Span, Support
    from storymodel.proposition import NodeTarget, PropositionRelation, RoleAssignment, SourceRole

    graph = PropositionChart(
        focus="p", concepts={n: Concept(lemma=n, kind=ConceptKind.PREDICATE) for n in ("p", "q")}
    )
    source = rich("source", "X😀Z", (), (("p", 0, 4, "positive", "asserted", ()),))
    _, recall, _, unit, _ = one_pair()
    state = source.states[0]
    inventory = _inventory(source, [(state.id, graph)])
    obs = inventory.observations[0]
    doc = source.documents[0]
    parts = Support(document=doc.id, spans=(Span(start=0, end=1), Span(start=3, end=4)))

    def aligned(target, s):
        return ChartObservation.model_validate(
            {
                **obs.model_dump(exclude={"id"}),
                "alignments": (ChartAlignment(target=target, support=s),),
            }
        )

    valid = aligned(("q", "p"), parts)
    assert valid.supports_for("q") == valid.supports_for("p") == (parts,)
    assert valid.alignments[0].target == ("p", "q") and valid.id != obs.id
    for target, error in [
        (("missing",), "unknown concept"),
        (
            PropositionRelation(
                from_id="p",
                role=RoleAssignment(source=SourceRole.named("role")),
                to=NodeTarget(id="q"),
            ),
            "absent from chart",
        ),
    ]:
        with pytest.raises(ValueError, match=error):
            aligned(target, parts)

    def price(record):
        q = _request(
            unit,
            (state.id,),
            inventory.model_copy(update={"observations": (record,)}),
            _inventory(recall, [(unit.id, graph)]),
        )
        return derive_local_evidence(source, recall, q).cells[0]

    assert price(valid).terms == price(obs).terms
    with pytest.raises(ValueError, match="surrogate pair"):
        price(aligned(("p",), support(doc, 1, 2)))
    with pytest.raises(ValueError, match="surrogate pair"):
        price(
            ChartObservation.model_validate(
                {**obs.model_dump(exclude={"id"}), "support": (support(doc, 1, 2),)}
            )
        )
    with pytest.raises(ValueError, match="escapes"):
        ChartObservation.model_validate(
            {**valid.model_dump(exclude={"id"}), "support": (support(doc, 0, 1),)}
        )


def test_saved_v1_projection_replays_after_adding_element_evidence():
    from runpy import run_path

    control = run_path(str(Path(__file__).resolve().parents[1] / "examples/account_inference.py"))[
        "control"
    ]
    source = control("source", "AA PP BB\nAA QQ BB")
    current = project_situation_charts(source)
    old = ChartObservation.model_validate(
        {
            **current.observations[0].model_dump(exclude={"id", "alignments"}),
            "producer": "storymodel.accepted-situation-chart/v1",
            "receipt_sha256": "c51f1fb97ea0243670e6a649ef20f42589eea8a1c692e69d4fe635620ba3c380",
            "id": "chart-observation:"
            "92cb575ef78b09684d992f2d89ce66c2c9ae0d8680169d7d48765a1f0eeae7dc",
        }
    )
    inventory = AccountCharts(account_sha256=current.account_sha256, observations=(old,))
    restored = inventory.lookup(source, old.id)
    assert restored.chart == current.observations[0].chart
    assert "alignments" not in restored.model_dump(mode="json")
    assert restored.supports_for("predicate") == ()
