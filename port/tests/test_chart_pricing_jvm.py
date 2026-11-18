"""Replay the retained JVM chart-pricing oracle through the public Python boundary."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from storymodel.accounts import make_account
from storymodel.chart_evidence import AccountCharts, ChartEvidence, ChartObservation
from storymodel.local_evidence import LocalEvidenceSpec, RecallSelection, derive_local_evidence
from storymodel.model import Context, Document, State, Support, Unit
from storymodel.proposition import (
    Concept,
    ConceptKind,
    EmbeddedProposition,
    EmbeddingKind,
    NodeTarget,
    ParticipantRole,
    Polarity,
    PropositionChart,
    PropositionRelation,
    RoleAssignment,
    SourceRole,
    compare_charts,
)
from storymodel.rich_account import RichAccount, validate_rich_account
from storymodel.serialization import digest
from storymodel.source_transitions import SourceProjectionPolicy

_ORACLE = Path(__file__).parents[1] / "evidence" / "chart-pricing" / "chart-pricing-jvm.json"


def _oracle() -> dict[str, object]:
    payload = json.loads(_ORACLE.read_text())
    assert payload["schema"] == "chart-pricing-jvm-oracle/v1"
    assert payload["sourceRevision"] == "bb91417c6"
    return payload


def _role(value: dict[str, object]) -> RoleAssignment:
    source = str(value["source"])
    if source.startswith("ARG"):
        role = SourceRole.numbered(int(source[3:]))
    else:
        role = SourceRole.named(source)
    normalized = value["normalized"]
    return RoleAssignment(
        source=role,
        normalized=None if normalized is None else ParticipantRole(str(normalized).lower()),
    )


def _chart(value: dict[str, object]) -> PropositionChart:
    concepts: dict[str, Concept] = {}
    embedded: list[EmbeddedProposition] = []
    for item in value["concepts"]:  # type: ignore[index]
        item = dict(item)
        identifier = str(item["id"])
        concepts[identifier] = Concept(
            kind=ConceptKind(str(item["kind"]).lower()), lemma=str(item["lemma"])
        )
        for index, kind in enumerate(item["embedding"]):
            container = f"holder-{identifier}-{index}"
            concepts[container] = Concept(kind=ConceptKind.SPECIAL, lemma="holder")
            embedded.append(
                EmbeddedProposition(
                    container=container,
                    kind=EmbeddingKind(str(kind).lower()),
                    content=identifier,
                )
            )
    relations = tuple(
        PropositionRelation(
            from_id=str(item["from"]),
            role=_role(dict(item["role"])),
            to=NodeTarget(id=str(dict(item["to"])["node"])),
        )
        for item in value["relations"]  # type: ignore[index]
    )
    return PropositionChart(
        focus=None,
        concepts=concepts,
        relations=relations,
        polarity={
            str(item["id"]): Polarity(str(item["polarity"]).lower())
            for item in value["concepts"]  # type: ignore[index]
            if item["polarity"] != "Unknown"
        },
        embedded=tuple(embedded),
    )


def _charts() -> dict[str, PropositionChart]:
    return {str(item["id"]): _chart(dict(item)) for item in _oracle()["inputs"]}  # type: ignore[index]


def test_compact_jvm_pairs_replay_under_both_policies() -> None:
    charts = _charts()
    for expected in _oracle()["comparisons"]:  # type: ignore[index]
        expected = dict(expected)
        report = compare_charts(
            charts[str(expected["left"])],
            charts[str(expected["right"])],
            order_free=expected["mode"] == "OrderFree",
        )
        assert report.concept_match == pytest.approx(expected["conceptMatch"])
        assert report.argument_match == pytest.approx(expected["argumentMatch"])
        assert report.partiality_penalty == pytest.approx(expected["partialityPenalty"])
        assert report.structural_score == pytest.approx(expected["structuralScore"])
        assert report.matched_predicates == tuple(map(tuple, expected["matchedPredicates"]))
        assert report.gate_readings == tuple(
            tuple(
                sorted(
                    name
                    for name, present in (
                        ("role-reversal", reading["roleReversal"]),
                        ("polarity-conflict", reading["polarityConflict"]),
                        ("embedding-conflict", reading["embeddingConflict"]),
                    )
                    if present
                )
            )
            for reading in expected["gateReadings"]
        )
        assert report.role_reversal is expected["roleReversal"]
        assert report.polarity_conflict is expected["polarityConflict"]
        assert report.embedding_conflict is expected["embeddingConflict"]
        assert report.gated is expected["gated"]


def _support(document: Document, start: int, end: int) -> Support:
    from storymodel.model import Span

    return Support(document=document.id, spans=(Span(start=start, end=end),))


def _inventory(account: RichAccount, owner: str, chart: PropositionChart) -> AccountCharts:
    supports = {s.id: s.evidence for s in account._situations()}
    supports.update({u.id: (u.support,) for u in account.units if u.kind == "recall"})
    return AccountCharts(
        account_sha256=digest(account.model_dump(mode="json")),
        observations=tuple(
            ChartObservation(
                owner=key,
                support=tuple(supports[key]),
                producer="test-chart-pricing-jvm",
                receipt_sha256="0" * 64,
                chart=value,
            )
            for key, value in ((owner, chart),)
        ),
    )


def test_jvm_leaf_reduction_and_gate_receipts_replay_through_accounts() -> None:
    charts = _charts()
    source_document = Document.create("chart-source", "source", "aa bb cc")
    recall_document = Document.create("chart-recall", "recall", "rr")
    source_root, recall_root = (
        Context(side="source", kind="narrated"),
        Context(side="recall", kind="narrated"),
    )
    scene = Unit(kind="scene", support=_support(source_document, 0, 8))
    rows = tuple(
        Unit(kind="row", parent=scene.id, support=_support(source_document, start, start + 2))
        for start in (0, 3, 6)
    )
    source_states = tuple(
        State(
            side="source",
            context=source_root.id,
            predicate="q",
            evidence=(_support(source_document, start, start + 2),),
            polarity="positive",
            modality="asserted",
        )
        for start in (0, 3, 6)
    )
    source = validate_rich_account(
        RichAccount(
            documents=(source_document,),
            units=(scene, *rows),
            contexts=(source_root,),
            states=source_states,
            recipe=make_account((source_document,), contexts=(source_root,)).recipe,
            export_permission="allowed",
        )
    )
    recall_unit = Unit(kind="recall", support=_support(recall_document, 0, 2))
    recall_state = State(
        side="recall",
        context=recall_root.id,
        predicate="q",
        evidence=(_support(recall_document, 0, 2),),
        polarity="positive",
        modality="asserted",
    )
    recall = validate_rich_account(
        RichAccount(
            documents=(recall_document,),
            units=(recall_unit,),
            contexts=(recall_root,),
            states=(recall_state,),
            recipe=make_account((recall_document,), contexts=(recall_root,)).recipe,
            export_permission="allowed",
        )
    )
    evidence = ChartEvidence(
        source=AccountCharts(
            account_sha256=digest(source.model_dump(mode="json")),
            observations=(
                _inventory(source, source.states[1].id, charts["straight"]).observations[0],
                _inventory(source, source.states[2].id, charts["reversed"]).observations[0],
            ),
        ),
        recall=_inventory(recall, recall.states[0].id, charts["straight"]),
    )
    result = derive_local_evidence(
        source,
        recall,
        LocalEvidenceSpec(
            schema_version="storymodel.local-evidence-spec/v2",
            units=(
                RecallSelection(
                    unit=recall.units[0].id,
                    situation=recall.states[0].id,
                    targets=(source.states[2].id, scene.id),
                ),
            ),
            projection=SourceProjectionPolicy(
                memberships={state.id: row.id for state, row in zip(source.states, rows)}
            ),
            charts=evidence,
        ),
    )
    assert result.schema_version == "storymodel.local-evidence/v2"
    reductions = {item["target"]: item for item in _oracle()["reductions"]}  # type: ignore[index]
    gates = {item["target"]: item for item in _oracle()["gates"]}  # type: ignore[index]
    oracle_targets = {
        "e5-find": source.states[2].id,
        "sc2-discovery": scene.id,
    }
    oracle_members = {
        "sit:e3-search": source.states[0].id,
        "sit:e4-enter": source.states[1].id,
        "sit:e5-find": source.states[2].id,
    }
    cells = {cell.state.anchor: cell for cell in result.cells}
    assert set(cells) == set(oracle_targets.values())
    for oracle_target, target in oracle_targets.items():
        expected_reduction = reductions[oracle_target]
        expected_gate = gates[oracle_target]
        cell = cells[target]
        reduction = cell.chart
        assert reduction is not None
        expected_members = tuple(oracle_members[key] for key in expected_reduction["leafOrder"])
        assert reduction.source_members == expected_members
        assert (
            len(reduction.charted_members)
            == expected_reduction["sourceChartCoverage"]["withEvidence"]
        )
        assert len(reduction.source_members) == expected_reduction["sourceChartCoverage"]["members"]
        assert len(reduction.compared) == len(expected_reduction["members"]) + len(
            expected_reduction["excluded"]
        )
        assert (
            sum(not member.excluded_by for member in reduction.compared)
            == expected_reduction["observedEstimateCoverage"]["eligible"]
        )
        assert (
            sum(
                member.comparison.structural_score is not None and not member.excluded_by
                for member in reduction.compared
            )
            == expected_reduction["observedEstimateCoverage"]["observed"]
        )
        expected_distance = expected_reduction["estimate"]
        if expected_distance["status"] == "observed":
            assert reduction.distance == pytest.approx(expected_distance["value"])
            assert reduction.missing_reason is None
        else:
            assert reduction.distance is None
            assert reduction.missing_reason == "all-charted-members-contradict"
        expected_exclusions = {
            oracle_members[item["member"]]: tuple(
                {"RoleReversal": "role-reversal"}[name] for name in item["contradictions"]
            )
            for item in expected_reduction["excluded"]
        }
        actual_exclusions = {
            member.member: member.excluded_by for member in reduction.compared if member.excluded_by
        }
        assert actual_exclusions == expected_exclusions
        assert cell.state.kind == ("source" if expected_gate["faithful"] else "distorted")
        assert cell.state.facets == tuple(
            {"RoleReversal": "role-reversal", "Polarity": "polarity", "Context": "context"}[facet]
            for facet in expected_gate["facets"]
        )
