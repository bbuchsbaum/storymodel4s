from decimal import Decimal

import pytest
from pydantic import ValidationError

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
from storymodel.structural import StructuralProfile, StructuralProgram


def _chart(
    *, swapped: bool = False, relation_count: int = 1, literal: object | None = None
) -> PropositionChart:
    concepts = {
        "p": Concept(lemma="give", kind=ConceptKind.PREDICATE),
        "a": Concept(lemma="alice", kind=ConceptKind.ENTITY),
        "b": Concept(lemma="book", kind=ConceptKind.ENTITY),
    }
    target = (
        LiteralTarget(value=literal) if isinstance(literal, LiteralValue) else NodeTarget(id="b")
    )
    relations = tuple(
        PropositionRelation(
            from_id="p",
            role=RoleAssignment(source=SourceRole.numbered((index + (1 if swapped else 0)) % 2)),
            to=target if index == 0 else NodeTarget(id="a"),
        )
        for index in range(relation_count)
    )
    return PropositionChart(
        focus="p", concepts=concepts, relations=relations, polarity={"p": Polarity.POSITIVE}
    )


def test_identical_and_permuted_charts_have_zero_distance_and_id_free_fingerprint() -> None:
    program = StructuralProgram()
    original = _chart()
    renamed = PropositionChart(
        focus="x",
        concepts={
            "z": original.concepts["b"],
            "y": original.concepts["a"],
            "x": original.concepts["p"],
        },
        relations=(
            PropositionRelation(
                from_id="x", role=original.relations[0].role, to=NodeTarget(id="z")
            ),
        ),
        polarity={"x": Polarity.POSITIVE},
    )
    left, right = program.features(original), program.features(renamed)
    assert left.fingerprint == right.fingerprint
    assert left.distance(right) == 0.0


def test_orientation_role_and_parallel_multiplicity_are_observable() -> None:
    program = StructuralProgram()
    base = program.features(_chart())
    reversed_relation = PropositionChart(
        focus="p",
        concepts=_chart().concepts,
        polarity=_chart().polarity,
        relations=(
            PropositionRelation(
                from_id="a",
                role=RoleAssignment(source=SourceRole.numbered(0)),
                to=NodeTarget(id="p"),
            ),
        ),
    )
    assert base.distance(program.features(reversed_relation)) > 0.0
    assert base.distance(program.features(_chart(swapped=True))) > 0.0
    assert base.distance(program.features(_chart(relation_count=2))) > 0.0


def test_literals_unknowns_and_actual_types_remain_distinct() -> None:
    program = StructuralProgram(rounds=1)
    text = program.features(_chart(literal=LiteralValue.text("1")))
    symbol = program.features(_chart(literal=LiteralValue.symbol("1")))
    number = program.features(_chart(literal=LiteralValue.number(Decimal("1.0"))))
    assert text.distance(symbol) > 0.0
    assert text.distance(number) > 0.0
    unknown = PropositionChart(
        focus="p",
        concepts=_chart().concepts,
        relations=(
            PropositionRelation(
                from_id="p",
                role=RoleAssignment(source=SourceRole.numbered(0)),
                to=UNKNOWN_TARGET,
            ),
        ),
    )
    assert text.distance(program.features(unknown)) > 0.0


def test_round_mismatch_is_not_a_measurement_and_profiles_are_immutable() -> None:
    chart = _chart()
    one = StructuralProgram(rounds=1).features(chart)
    two = StructuralProgram(rounds=2).features(chart)
    assert one.distance(two) is None
    with pytest.raises(TypeError):
        one.counts["forged"] = 1  # type: ignore[index]
    with pytest.raises((ValidationError, ValueError)):
        StructuralProgram(rounds=-1)


def test_query_only_colours_are_safe_and_empty_is_a_zero_row() -> None:
    program = StructuralProgram()
    base = program.features(_chart())
    extra = program.features(_chart(literal=LiteralValue.text("unseen")))
    assert 0.0 < base.distance(extra) <= 1.0
    empty = program.features(PropositionChart(focus=None, concepts={}))
    assert empty.empty
    assert not base.empty
    assert empty.distance(empty) == 1.0
    assert empty.distance(base) == 1.0


def test_frame_components_cannot_alias_at_a_namespace_delimiter() -> None:
    from storymodel.proposition import FrameRef

    def framed(namespace: str, identifier: str) -> StructuralProfile:
        node = Concept(
            lemma="p",
            kind=ConceptKind.PREDICATE,
            frame=FrameRef(namespace=namespace, id=identifier),
        )
        return StructuralProgram().features(PropositionChart(focus="x", concepts={"x": node}))

    assert framed("a:b", "c").distance(framed("a", "b:c")) == 1.0
