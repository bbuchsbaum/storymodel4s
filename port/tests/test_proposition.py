from decimal import Decimal
from itertools import permutations

import pytest

from storymodel.proposition import (
    UNKNOWN_TARGET,
    Concept,
    ConceptKind,
    EmbeddedProposition,
    EmbeddingKind,
    FrameRef,
    LiteralTarget,
    LiteralValue,
    NodeTarget,
    Polarity,
    PropositionChart,
    PropositionRelation,
    RoleAssignment,
    SourceRole,
    chart_content_key,
    compare_charts,
)


def relation(source: str, arg: int, target: str | object) -> PropositionRelation:
    return PropositionRelation(
        from_id=source,
        role=RoleAssignment(source=SourceRole.numbered(arg)),
        to=target if not isinstance(target, str) else NodeTarget(id=target),
    )


def chart(
    *, swapped: bool = False, polarity: Polarity = Polarity.POSITIVE, embedded: bool = False
) -> PropositionChart:
    relations = (
        relation("p", 0, "m" if swapped else "w"),
        relation("p", 1, "w" if swapped else "m"),
    )
    concepts = {
        "p": Concept(
            lemma="strike",
            kind=ConceptKind.PREDICATE,
            frame=FrameRef(namespace="propbank", id="strike-01"),
        ),
        "w": Concept(lemma="warrior", kind=ConceptKind.ENTITY),
        "m": Concept(lemma="young-man", kind=ConceptKind.ENTITY),
    }
    items = (
        (EmbeddedProposition(container="say", kind=EmbeddingKind.SPEECH, content="p"),)
        if embedded
        else ()
    )
    if embedded:
        concepts["say"] = Concept(lemma="say", kind=ConceptKind.PREDICATE)
    return PropositionChart(
        focus="p", concepts=concepts, relations=relations, polarity={"p": polarity}, embedded=items
    )


def test_identical_chart_is_perfect() -> None:
    report = compare_charts(chart(), chart())
    assert report.structural_score == 1.0
    assert not report.gated


def test_role_reversal_is_a_gate_but_not_a_lexical_mismatch() -> None:
    report = compare_charts(chart(), chart(swapped=True))
    assert report.role_reversal
    assert report.concept_match == 1.0


def test_polarity_and_embedding_are_explicit_gates() -> None:
    assert compare_charts(chart(), chart(polarity=Polarity.NEGATIVE)).polarity_conflict
    assert compare_charts(chart(), chart(embedded=True)).embedding_conflict


def test_unknown_partiality_is_penalized_not_gated() -> None:
    partial = PropositionChart(
        focus="p",
        concepts={
            "p": Concept(lemma="strike", kind=ConceptKind.PREDICATE),
            "m": Concept(lemma="young-man", kind=ConceptKind.ENTITY),
        },
        relations=(relation("p", 0, UNKNOWN_TARGET), relation("p", 1, "m")),
    )
    report = compare_charts(chart(), partial)
    assert report.partiality_penalty > 0
    assert not report.gated


def test_empty_and_focusless_charts_are_valid() -> None:
    empty = PropositionChart(focus=None, concepts={})
    focusless = PropositionChart(
        focus=None, concepts={"x": Concept(lemma="thing", kind=ConceptKind.ENTITY)}
    )
    assert compare_charts(empty, focusless).concept_match == 0


def test_chart_round_trips_through_strict_json_and_content_key_ignores_coordinates() -> None:
    original = chart()
    restored = PropositionChart.model_validate_json(original.model_dump_json())
    renamed = PropositionChart(
        focus="other",
        concepts={
            "other": original.concepts["p"],
            "one": original.concepts["w"],
            "two": original.concepts["m"],
        },
        relations=(relation("other", 0, "one"), relation("other", 1, "two")),
        polarity={"other": Polarity.POSITIVE},
    )
    assert restored == original
    assert chart_content_key(original) == chart_content_key(renamed)


@pytest.mark.parametrize(
    "build",
    [
        lambda: PropositionChart(focus="no", concepts={}),
        lambda: PropositionChart(
            focus=None,
            concepts={"x": Concept(lemma="x", kind=ConceptKind.ENTITY)},
            relations=(relation("x", 0, "missing"),),
        ),
        lambda: PropositionChart(
            focus=None,
            concepts={"x": Concept(lemma="x", kind=ConceptKind.ENTITY)},
            relations=(
                PropositionRelation(
                    from_id="x",
                    role=RoleAssignment(source=SourceRole.named("ARG0")),
                    to=UNKNOWN_TARGET,
                ),
            ),
        ),
        lambda: PropositionChart(
            focus=None,
            concepts={"x": Concept(lemma="x", kind=ConceptKind.ENTITY)},
            relations=(
                PropositionRelation(
                    from_id="x",
                    role=RoleAssignment(source=SourceRole.numbered(0)),
                    to=UNKNOWN_TARGET,
                ),
            )
            * 2,
        ),
    ],
)
def test_chart_boundary_refuses_invalid_references_roles_and_duplicates(build: object) -> None:
    with pytest.raises(ValueError):
        build()  # type: ignore[operator]


def test_frameless_numbered_normalization_is_refused() -> None:
    from storymodel.proposition import ParticipantRole

    with pytest.raises(ValueError, match="needs a frame"):
        PropositionChart(
            focus=None,
            concepts={"p": Concept(lemma="run", kind=ConceptKind.PREDICATE)},
            relations=(
                PropositionRelation(
                    from_id="p",
                    role=RoleAssignment(
                        source=SourceRole.numbered(0), normalized=ParticipantRole.AGENT
                    ),
                    to=UNKNOWN_TARGET,
                ),
            ),
        )


def test_typed_literal_equality_uses_decimal_and_rejects_float() -> None:
    assert LiteralValue.number(Decimal("1.0")) == LiteralValue.number(Decimal("1.00"))
    with pytest.raises(TypeError):
        LiteralValue.number(1.0)  # type: ignore[arg-type]
    left = PropositionChart(
        focus=None,
        concepts={"p": Concept(lemma="be", kind=ConceptKind.PREDICATE)},
        relations=(
            PropositionRelation(
                from_id="p",
                role=RoleAssignment(source=SourceRole.named("value")),
                to=LiteralTarget(value=LiteralValue.number(Decimal("1.0"))),
            ),
        ),
    )
    right = PropositionChart(
        focus=None,
        concepts={"q": Concept(lemma="be", kind=ConceptKind.PREDICATE)},
        relations=(
            PropositionRelation(
                from_id="q",
                role=RoleAssignment(source=SourceRole.named("value")),
                to=LiteralTarget(value=LiteralValue.number(Decimal("1.00"))),
            ),
        ),
    )
    assert compare_charts(left, right).argument_match == 1.0


def test_numeric_literal_json_roundtrip_is_exact_and_rejects_nonfinite() -> None:
    for number in (
        Decimal("1.00"),
        Decimal("1.123456789012345678901234567890123456789"),
        Decimal("1e1000000"),
    ):
        value = LiteralValue.number(number)
        assert LiteralValue.model_validate_json(value.model_dump_json()).value == number
    with pytest.raises(ValueError):
        LiteralValue.model_validate_json('{"tag":"number","value":"NaN"}')
    with pytest.raises(ValueError):
        LiteralValue.model_validate_json('{"tag":"number","value":"not-a-number"}')


def test_source_role_is_checked_at_its_own_boundary() -> None:
    with pytest.raises(ValueError):
        SourceRole(tag="named", value="place", namespace="nope")
    with pytest.raises(ValueError):
        SourceRole(tag="bad", value="x")
    with pytest.raises(ValueError):
        SourceRole(tag="extension", value="x", namespace="two words")


def ambiguous_pair() -> tuple[PropositionChart, PropositionChart]:
    a = PropositionChart(
        focus="p",
        concepts={
            "p": Concept(
                lemma="run", kind=ConceptKind.PREDICATE, frame=FrameRef(namespace="pb", id="run-02")
            ),
            "p2": Concept(
                lemma="run", kind=ConceptKind.PREDICATE, frame=FrameRef(namespace="pb", id="run-01")
            ),
            "m": Concept(lemma="man", kind=ConceptKind.ENTITY),
            "d": Concept(lemma="dog", kind=ConceptKind.ENTITY),
        },
        relations=(relation("p", 0, "m"), relation("p", 1, "d")),
        polarity={"p": Polarity.POSITIVE},
    )
    b = PropositionChart(
        focus="n",
        concepts={
            "n": Concept(
                lemma="run", kind=ConceptKind.PREDICATE, frame=FrameRef(namespace="pb", id="run-01")
            ),
            "r": Concept(
                lemma="run", kind=ConceptKind.PREDICATE, frame=FrameRef(namespace="pb", id="run-01")
            ),
            "c": Concept(lemma="cat", kind=ConceptKind.ENTITY),
            "b": Concept(lemma="bird", kind=ConceptKind.ENTITY),
            "d": Concept(lemma="dog", kind=ConceptKind.ENTITY),
            "m": Concept(lemma="man", kind=ConceptKind.ENTITY),
        },
        relations=(
            relation("n", 0, "c"),
            relation("n", 1, "b"),
            relation("r", 0, "d"),
            relation("r", 1, "m"),
        ),
        polarity={"n": Polarity.NEGATIVE},
    )
    return a, b


def test_order_free_retains_ambiguous_gate_readings() -> None:
    a, b = ambiguous_pair()
    strict = compare_charts(a, b, order_free=True)
    assert ("polarity-conflict",) in strict.gate_readings
    assert ("role-reversal",) in strict.gate_readings
    assert strict.gated and not strict.polarity_conflict and not strict.role_reversal


def test_content_key_handles_many_interchangeable_leaf_fillers() -> None:
    concepts = {"p": Concept(lemma="list", kind=ConceptKind.PREDICATE)}
    concepts.update(
        {f"leaf-{index}": Concept(lemma="thing", kind=ConceptKind.ENTITY) for index in range(24)}
    )
    chart = PropositionChart(
        focus="p",
        concepts=concepts,
        relations=tuple(relation("p", 0, f"leaf-{index}") for index in range(24)),
    )
    assert chart_content_key(chart)


def test_rectangular_assignment_matches_exhaustive_controls() -> None:
    from storymodel.proposition import _max_assignment

    def exhaustive(matrix: list[list[int]]) -> int:
        rows, cols = len(matrix), len(matrix[0])
        if rows > cols:
            matrix = [[matrix[row][column] for row in range(rows)] for column in range(cols)]
            rows, cols = cols, rows
        return max(
            sum(matrix[row][column] for row, column in enumerate(choice))
            for choice in permutations(range(cols), rows)
        )

    for matrix in (
        [[3, 1, 2], [2, 4, 0]],
        [[3, 2], [1, 4], [5, 0]],
        [[0, 7, 1, 2]],
    ):
        assert _max_assignment(matrix) == exhaustive(matrix)


def test_custom_normalization_respects_ontology_and_round_trips():
    from storymodel.proposition import CustomParticipantRole

    def local(raw, namespace):
        normalized = CustomParticipantRole(namespace=namespace, label="same")
        edge = PropositionRelation(
            from_id="h",
            role=RoleAssignment(source=SourceRole.named(raw), normalized=normalized),
            to=LiteralTarget(value=LiteralValue.symbol("x")),
        )
        return PropositionChart(
            focus="h",
            concepts={"h": Concept(lemma="say", kind=ConceptKind.PREDICATE)},
            relations=(edge,),
        )

    a, b, c = local("first", "one"), local("second", "one"), local("second", "two")
    assert compare_charts(a, b, order_free=True).argument_match == 1
    assert compare_charts(a, c, order_free=True).argument_match == 0
    assert chart_content_key(b) != chart_content_key(c)
    assert PropositionChart.model_validate_json(a.model_dump_json()) == a
    with pytest.raises(ValueError, match="exact decimal strings"):
        LiteralValue.model_validate_json('{"tag":"number","value":1.00000000000000000000000001}')


def test_historical_binary64_sum_can_break_a_decimal_tie_before_the_gate_count():
    head = Concept(kind=ConceptKind.PREDICATE, lemma="p")

    def filler(i, score):
        return Concept(
            kind=ConceptKind.ENTITY,
            lemma=f"x{i}" if score != 8 else f"y{i}",
            gloss=f"g{i}",
            frame=FrameRef(namespace="f", id="other" if score == 6 else "sense")
            if score != 8
            else None,
        )

    a = PropositionChart(
        focus="p",
        concepts={"p": head, **{f"x{i}": filler(i, 10) for i in range(3)}},
        relations=tuple(relation("p", i, f"x{i}") for i in range(3)),
        polarity={"p": Polarity.POSITIVE},
    )
    nodes = {"a": head, "z": head}
    edges = []
    for h, scores in (("a", (6, 10, 8)), ("z", (10, 8, 6))):
        for i, score in enumerate(scores):
            nodes[f"{h}{i}"] = filler(i, score)
            edges.append(relation(h, i, f"{h}{i}"))
    b = PropositionChart(
        focus="a",
        concepts=nodes,
        relations=tuple(edges),
        polarity={"a": Polarity.NEGATIVE, "z": Polarity.POSITIVE},
    )
    # Left association yields 2.4000000000000004 and 2.4. Integer tenths yield 24 for each.
    assert compare_charts(a, b).matched_predicates == (("p", "a"),)
    assert compare_charts(a, b, order_free=True).matched_predicates == (("p", "z"),)
