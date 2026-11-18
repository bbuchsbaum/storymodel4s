"""Replay the pinned Scala/grakern WL kernel oracle through the portable API."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from storymodel.proposition import (
    UNKNOWN_TARGET,
    Concept,
    ConceptKind,
    LiteralTarget,
    LiteralValue,
    NodeTarget,
    Polarity,
    PropositionChart,
    PropositionRelation,
    RoleAssignment,
    SourceRole,
)
from storymodel.structural import StructuralProgram

_ORACLE = Path(__file__).parents[1] / "evidence" / "structural" / "wl-grakern-jvm.json"


def _oracle() -> dict[str, object]:
    payload = json.loads(_ORACLE.read_text())
    assert payload["schema"] == "structural-wl-grakern-jvm-oracle/v1"
    assert payload["sourceRevision"] == "60396c210c51e83b8729d79a30dec1c81e2500a3"
    assert payload["grakernRevision"] == "0329c43c88a0b71e9aa4456723bb16bac2fa3841"
    receipt = json.loads(_ORACLE.with_name("jvm-run-60396c210.json").read_text())
    assert receipt["sourceRevision"] == payload["sourceRevision"]
    assert receipt["grakernRevision"] == payload["grakernRevision"]
    assert json.loads(receipt["stdout"]) == {
        row["id"]: {"kernel": row["kernel"], "distance": row["distance"]}
        for row in payload["cases"]
    }
    return payload


def _transitive(predicate: str, agent: str, patient: str) -> PropositionChart:
    return PropositionChart(
        focus="p",
        concepts={
            "p": Concept(lemma=predicate, kind=ConceptKind.PREDICATE),
            "a": Concept(lemma=agent, kind=ConceptKind.ENTITY),
            "b": Concept(lemma=patient, kind=ConceptKind.ENTITY),
        },
        relations=(
            PropositionRelation(
                from_id="p",
                role=RoleAssignment(source=SourceRole.numbered(0)),
                to=NodeTarget(id="a"),
            ),
            PropositionRelation(
                from_id="p",
                role=RoleAssignment(source=SourceRole.numbered(1)),
                to=NodeTarget(id="b"),
            ),
        ),
        polarity={"p": Polarity.POSITIVE},
    )


def _orientation_changed() -> PropositionChart:
    chart = _transitive("find", "anna", "brother")
    return chart.model_copy(
        update={
            "relations": (
                PropositionRelation(
                    from_id="a",
                    role=RoleAssignment(source=SourceRole.numbered(0)),
                    to=NodeTarget(id="p"),
                ),
                chart.relations[1],
            )
        }
    )


def _leaves(number: str, unknown: bool) -> PropositionChart:
    return PropositionChart(
        focus="p",
        concepts={
            "p": Concept(lemma="count", kind=ConceptKind.PREDICATE),
            "a": Concept(lemma="canoe", kind=ConceptKind.ENTITY),
        },
        relations=(
            PropositionRelation(
                from_id="p",
                role=RoleAssignment(source=SourceRole.numbered(0)),
                to=NodeTarget(id="a"),
            ),
            PropositionRelation(
                from_id="p",
                role=RoleAssignment(source=SourceRole.named("quant")),
                to=LiteralTarget(value=LiteralValue.number(Decimal(number))),
            ),
            PropositionRelation(
                from_id="p",
                role=RoleAssignment(source=SourceRole.named("location")),
                to=UNKNOWN_TARGET if unknown else LiteralTarget(value=LiteralValue.text("harbour")),
            ),
        ),
        polarity={"p": Polarity.POSITIVE},
    )


def _multiplicity(third: str) -> PropositionChart:
    return PropositionChart(
        focus=None,
        concepts={
            "a": Concept(lemma="same", kind=ConceptKind.ENTITY),
            "b": Concept(lemma="same", kind=ConceptKind.ENTITY),
            "c": Concept(lemma=third, kind=ConceptKind.ENTITY),
        },
    )


def _pair(case_id: str) -> tuple[PropositionChart, PropositionChart]:
    straight = _transitive("find", "anna", "brother")
    if case_id.startswith("identity"):
        return straight, straight
    if case_id == "empty_empty":
        empty = PropositionChart(focus=None, concepts={})
        return empty, empty
    if case_id == "arg_filler_swap_r2":
        return straight, _transitive("find", "brother", "anna")
    if case_id == "source_orientation_change_r2":
        return straight, _orientation_changed()
    if case_id == "unrelated_r2":
        return straight, _transitive("hear", "anna", "scream")
    if case_id == "number_change_r2":
        return _leaves("5", True), _leaves("6", True)
    if case_id == "unknown_to_literal_r2":
        return _leaves("5", True), _leaves("5", False)
    if case_id == "novel_query_r2":
        return _transitive("invent", "zeta", "quux"), straight
    if case_id.startswith("multiplicity_r"):
        return _multiplicity("same"), _multiplicity("other")
    raise AssertionError(f"unknown JVM oracle case: {case_id}")


@pytest.mark.parametrize("case", _oracle()["cases"], ids=lambda item: item["id"])
def test_structural_program_replays_jvm_distance(case: dict[str, object]) -> None:
    """The port consumes JVM distances; the raw JVM kernels remain in the evidence receipt."""
    left, right = _pair(str(case["id"]))
    program = StructuralProgram(rounds=int(case["rounds"]))
    observed = program.features(left).distance(program.features(right))
    assert observed is not None
    assert observed == pytest.approx(float(case["distance"]), abs=1e-12)


def test_empty_chart_behavior_is_wrapper_distance_not_chart_pricing() -> None:
    """Zero WL diagonals have kernel 0, hence this distance wrapper reports 1."""
    empty = PropositionChart(focus=None, concepts={})
    profile = StructuralProgram(rounds=2).features(empty)
    assert profile.empty
    assert profile.distance(profile) == 1.0


def test_round_zero_multiplicity_oracle_has_distinguishing_counts() -> None:
    """The golden's 6+2 over sqrt(12*8) cannot be a set-only feature match."""
    case = next(item for item in _oracle()["cases"] if item["id"] == "multiplicity_r0")
    assert (case["subtreeDot"], case["assignmentIntersection"]) == (6, 2)
    assert (case["leftSelf"], case["rightSelf"]) == (12, 8)
