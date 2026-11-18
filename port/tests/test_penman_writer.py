from decimal import Decimal

import pytest

from storymodel._penman_writer import format_chart
from storymodel.amr import decode_penman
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


def relation(source: str, role: SourceRole, target: object) -> PropositionRelation:
    return PropositionRelation(from_id=source, role=RoleAssignment(source=role), to=target)


def test_writer_covers_incoming_tree_edges_cycles_reentrancy_and_primary_of() -> None:
    chart = PropositionChart(
        focus="top:id",
        concepts={
            "top:id": Concept(lemma="boy", kind=ConceptKind.ENTITY),
            "s": Concept(lemma="sing", kind=ConceptKind.PREDICATE),
            "thing": Concept(lemma="thing", kind=ConceptKind.ENTITY),
        },
        relations=(
            relation("s", SourceRole.numbered(0), NodeTarget(id="top:id")),
            relation("s", SourceRole.named("consist-of"), NodeTarget(id="thing")),
            relation("thing", SourceRole.named("mod"), NodeTarget(id="s")),
        ),
    )
    text, variables = format_chart(chart)
    assert text.startswith("(x1 / boy :ARG0-of (")
    assert ":consist-of " in text
    assert variables == {"s": "s", "thing": "x", "top:id": "x1"}
    decoded, _ = decode_penman(text)
    assert len(decoded.concepts) == 3
    assert len(decoded.relations) == 3


def test_writer_escapes_literals_maps_unknowns_and_skips_unknown_fillers() -> None:
    chart = PropositionChart(
        focus=None,
        concepts={
            "a": Concept(lemma="ask", kind=ConceptKind.PREDICATE),
            "q": Concept(lemma="?", kind=ConceptKind.UNKNOWN),
        },
        relations=(
            relation(
                "a",
                SourceRole.named("value"),
                LiteralTarget(value=LiteralValue.text('a\\b\n"c\t\r')),
            ),
            relation(
                "a",
                SourceRole.named("quant"),
                LiteralTarget(value=LiteralValue.number(Decimal("1.5E+3"))),
            ),
            relation("a", SourceRole.named("ARGX"), UNKNOWN_TARGET),
            relation("a", SourceRole.named("mod"), NodeTarget(id="q")),
        ),
        polarity={"a": Polarity.NEGATIVE},
    )
    text, _ = format_chart(chart)
    assert ':value "a\\\\b\\n\\"c\\t\r"' in text
    assert ":polarity -" in text
    assert "amr-unknown" in text
    decoded, _ = decode_penman(text)
    assert decoded.polarity["a"] is Polarity.NEGATIVE
    assert len(decoded.relations) == 3
    text_target = next(item.to for item in decoded.relations if item.role.source.value == "value")
    assert text_target.value.value == 'a\\b\n"c\t\r'  # type: ignore[union-attr]


@pytest.mark.parametrize(
    "chart",
    [
        PropositionChart(
            focus=None,
            concepts={
                "a": Concept(lemma="a", kind=ConceptKind.ENTITY),
                "b": Concept(lemma="b", kind=ConceptKind.ENTITY),
            },
        ),
        PropositionChart(
            focus="a",
            concepts={"a": Concept(lemma="a", kind=ConceptKind.ENTITY)},
            relations=(
                relation(
                    "a",
                    SourceRole.named("ARG0-of"),
                    LiteralTarget(value=LiteralValue.symbol("x")),
                ),
            ),
        ),
        PropositionChart(
            focus="a",
            concepts={"a": Concept(lemma="a", kind=ConceptKind.ENTITY)},
            relations=(
                relation(
                    "a", SourceRole.named("mode"), LiteralTarget(value=LiteralValue.symbol("x"))
                ),
            ),
        ),
    ],
)
def test_writer_refuses_disconnected_directional_and_ambiguous_atoms(
    chart: PropositionChart,
) -> None:
    with pytest.raises(ValueError):
        format_chart(chart)


def test_writer_handles_deep_chart_iteratively() -> None:
    count = 600
    concepts = {f"n{i}": Concept(lemma="node", kind=ConceptKind.ENTITY) for i in range(count)}
    relations = tuple(
        relation(f"n{i}", SourceRole.numbered(0), NodeTarget(id=f"n{i + 1}"))
        for i in range(count - 1)
    )
    text, _ = format_chart(PropositionChart(focus="n0", concepts=concepts, relations=relations))
    assert text.count("(") == count


def test_writer_uses_only_reader_approved_inverse_role_spellings() -> None:
    def chart(role: SourceRole) -> PropositionChart:
        return PropositionChart(
            focus="b",
            concepts={
                "a": Concept(lemma="a", kind=ConceptKind.ENTITY),
                "b": Concept(lemma="b", kind=ConceptKind.ENTITY),
            },
            relations=(relation("a", role, NodeTarget(id="b")),),
        )

    foo_text, _ = format_chart(chart(SourceRole.named("foo-of")))
    extension_text, _ = format_chart(chart(SourceRole.extension("ns", "foo-of")))
    assert ":foo-of-of " in foo_text
    assert ":ns.foo-of-of " in extension_text
    with pytest.raises(ValueError, match="disconnected"):
        format_chart(chart(SourceRole.named("consist")))


def test_writer_coalesces_equivalent_amr_projection_edges() -> None:
    chart = PropositionChart(
        focus="a",
        concepts={"a": Concept(lemma="a", kind=ConceptKind.ENTITY)},
        relations=(
            relation(
                "a", SourceRole.named("polarity"), LiteralTarget(value=LiteralValue.symbol("-"))
            ),
        ),
        polarity={"a": Polarity.NEGATIVE},
    )
    text, _ = format_chart(chart)
    assert text.count(":polarity -") == 1


def test_writer_order_does_not_depend_on_relation_tuple_order() -> None:
    concepts = {
        "a": Concept(lemma="a", kind=ConceptKind.ENTITY),
        "b": Concept(lemma="b", kind=ConceptKind.ENTITY),
        "c": Concept(lemma="c", kind=ConceptKind.ENTITY),
    }
    relations = (
        relation("a", SourceRole.numbered(0), NodeTarget(id="c")),
        relation("a", SourceRole.numbered(0), NodeTarget(id="b")),
    )
    forward, _ = format_chart(PropositionChart(focus="a", concepts=concepts, relations=relations))
    reverse, _ = format_chart(
        PropositionChart(focus="a", concepts=concepts, relations=tuple(reversed(relations)))
    )
    assert forward == reverse


def test_writer_leaves_number_shaped_symbols_for_the_lossy_boundary() -> None:
    chart = PropositionChart(
        focus="a",
        concepts={"a": Concept(lemma="a", kind=ConceptKind.ENTITY)},
        relations=(
            relation(
                "a", SourceRole.named("value"), LiteralTarget(value=LiteralValue.symbol("1.0"))
            ),
        ),
    )
    text, _ = format_chart(chart)
    assert ":value 1.0" in text
