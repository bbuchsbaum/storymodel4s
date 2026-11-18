from decimal import Decimal

import pytest

from storymodel.amr import AmrMarker, decode_penman
from storymodel.proposition import (
    ConceptKind,
    LiteralTarget,
    NodeTarget,
    ParticipantRole,
    Polarity,
    PropositionRelation,
)


def test_decode_penman_preserves_checked_chart_and_source_order_markers() -> None:
    chart, markers = decode_penman(
        "(b / boy~e.1 :ARG0-of~e.2 (s / sing-01~e.2 :ARG1 b~e.1) :mode imperative~e.3)"
    )

    assert chart.focus == "b"
    assert chart.concepts["b"].kind is ConceptKind.ENTITY
    assert chart.concepts["s"].kind is ConceptKind.PREDICATE
    assert chart.relations == (
        PropositionRelation(from_id="s", role=chart.relations[0].role, to=NodeTarget(id="b")),
        PropositionRelation(from_id="s", role=chart.relations[1].role, to=NodeTarget(id="b")),
        PropositionRelation(
            from_id="b",
            role=chart.relations[2].role,
            to=LiteralTarget.model_validate({"value": {"tag": "symbol", "value": "imperative"}}),
        ),
    )
    assert tuple((marker.target, marker.prefix, marker.indices) for marker in markers) == (
        (("b",), "e", (1,)),
        (chart.relations[0], "e", (2,)),
        (("s",), "e", (2,)),
        (("b",), "e", (1,)),
        (chart.relations[2], "e", (3,)),
    )


def test_role_target_and_polarity_markers_use_scala_targets() -> None:
    chart, markers = decode_penman(
        "(s / see-01 :ARG0~e.0 (i / i) :ARG1 (p / picture) :polarity~e.3 -~e.4)"
    )

    assert chart.polarity == {"s": Polarity.NEGATIVE}
    assert markers == (
        AmrMarker(chart.relations[0], "e", (0,)),
        AmrMarker(("s",), "e", (3,)),
        AmrMarker(("s",), "e", (4,)),
    )


def test_literals_inverse_reentrancy_and_embedding_match_supported_profile() -> None:
    chart, _ = decode_penman("(w / want-01 :ARG0 (b / boy) :ARG1 (g / go-02 :ARG0 b) :quant 1.5e3)")
    assert chart.relations[-1].to == LiteralTarget.model_validate(
        {"value": {"tag": "number", "value": Decimal("1.5E+3")}}
    )
    assert chart.embedded[0].container == "w"
    assert chart.embedded[0].content == "g"


def test_starter_lexicon_normalizes_only_tagged_numbered_roles() -> None:
    chart, _ = decode_penman(
        "(w / want-01 :ARG0 (b / boy) :ARG1 (g / go-02 :ARG0 b :ARG1 5) :ARG2 b)"
    )
    roles = {
        (relation.from_id, relation.role.source.value): relation.role.normalized
        for relation in chart.relations
    }
    assert roles[("w", 0)] is ParticipantRole.AGENT
    assert roles[("w", 1)] is ParticipantRole.PATIENT
    assert roles[("g", 0)] is ParticipantRole.AGENT
    assert roles[("g", 1)] is None
    assert roles[("w", 2)] is None


def test_long_defined_identifier_and_hash_in_multiline_literal_are_not_misparsed() -> None:
    chart, _ = decode_penman('(long-defined-id / say-01 :ARG1 "first\n# not a header")')
    assert chart.focus == "long-defined-id"
    assert chart.relations[0].to.value.value == "first\n# not a header"  # type: ignore[union-attr]


def test_default_profile_deduplicates_canonical_triples_without_losing_marker_target() -> None:
    chart, markers = decode_penman("(w / want-01 :ARG0 (b / boy) :ARG0~e.7 b)")
    assert len(chart.relations) == 1
    assert markers == (AmrMarker(chart.relations[0], "e", (7,)),)
    literals, _ = decode_penman("(w / want-01 :quant 1 :quant 1.0)")
    assert len(literals.relations) == 1
    extreme, _ = decode_penman("(w / want-01 :quant 1e999999999)")
    assert len(extreme.relations) == 1


def test_excessive_nesting_is_a_value_error_not_a_recursion_error() -> None:
    def nested(n):
        return "(n0 / node" + "".join(f" :ARG0 (n{i} / node" for i in range(1, n)) + ")" * n

    chart, _ = decode_penman(nested(512))
    assert len(chart.concepts) == 512
    with pytest.raises(ValueError, match="nesting"):
        decode_penman(nested(513))


@pytest.mark.parametrize(
    "text",
    [
        "(b / boy :ARG0 b2)",
        '(b / boy :ARG0-of "x")',
        "(b / boy :ARG0 (b / boy))",
        "(b / boy :ARG0 (c))",
        "(b / boy :bad..role x)",
    ],
)
def test_decode_penman_fails_closed_for_unsupported_or_invalid_graphs(text: str) -> None:
    with pytest.raises(ValueError):
        decode_penman(text)


def test_embedded_abstract_roleset_and_literal_domain_keep_their_meanings():
    held, _ = decode_penman("(w / want-01 :ARG1 (f / have-rel-role-91))")
    assert held.concepts["f"].kind is ConceptKind.SPECIAL
    assert [(e.container, e.kind, e.content) for e in held.embedded] == [("w", "desire", "f")]
    lexical, _ = decode_penman('(c / cold :domain "X")')
    assert lexical.concepts["c"].kind is ConceptKind.ENTITY
    predicative, _ = decode_penman("(c / cold :domain (w / water))")
    assert predicative.concepts["c"].kind is ConceptKind.PROPERTY


def test_entered_place_uses_the_starter_lexicon_patient_role():
    chart, _ = decode_penman("(e / enter-01 :ARG1 (r / room))")
    assert chart.relations[0].role.normalized == "patient"
