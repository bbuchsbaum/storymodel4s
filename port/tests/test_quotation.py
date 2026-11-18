"""Quotation scan and containment preserve the Scala core's UTF-16 boundary."""

import pytest

from storymodel.model import Span
from storymodel.quotation import QuotationDefect, enclosing_quotations, scan_quotations


def quotations(text: str) -> tuple[Span, ...]:
    result = scan_quotations(text)
    assert isinstance(result, tuple)
    return result


def test_scan_pairs_straight_and_curly_marks_in_utf16_and_outermost_order() -> None:
    text = '😀 "outer “inner” end" tail'
    quoted = quotations(text)
    assert quoted == (Span(start=3, end=22), Span(start=10, end=17))
    assert tuple(
        text.encode("utf-16-le")[2 * span.start : 2 * span.end].decode("utf-16-le")
        for span in quoted
    ) == ('"outer “inner” end"', "“inner”")


def test_scan_reports_the_first_typed_defect_or_outermost_opening() -> None:
    assert scan_quotations("x ”") == QuotationDefect(reason="unopened-close", offset=2)
    assert scan_quotations('x "y”') == QuotationDefect(reason="mismatched-close", offset=4)
    assert scan_quotations("“outer “inner”") == QuotationDefect(reason="unclosed-open", offset=0)
    assert scan_quotations("'single' don't") == ()


def test_containment_returns_shared_outermost_first_chain_or_the_straddled_quote() -> None:
    outer, inner = quotations('"outer “inner” end"')
    assert enclosing_quotations((outer, inner), (Span(start=8, end=13),)) == (outer, inner)
    assert (
        enclosing_quotations((outer, inner), (Span(start=8, end=13), Span(start=15, end=18)))
        == inner
    )
    (single,) = quotations('a "quoted" b')
    assert enclosing_quotations((single,), (Span(start=0, end=5),)) == single


def test_discontinuous_islands_require_identical_chains_but_ignore_gap_only_quotes() -> None:
    (middle,) = quotations("alpha “middle” omega")
    assert enclosing_quotations((middle,), (Span(start=0, end=5), Span(start=15, end=20))) == ()
    # The middle quotation is wholly in the gap; neither evidence island overlaps it.
    (first,) = quotations('"left" gap right')
    assert enclosing_quotations((first,), (Span(start=1, end=5), Span(start=8, end=11))) == first


def test_enclosing_outer_quote_does_not_hide_a_crossed_inner_mark() -> None:
    outer, inner = quotations("“A “B” C”")
    assert enclosing_quotations((outer, inner), (Span(start=1, end=5),)) == inner
    assert enclosing_quotations((outer, inner), (Span(start=4, end=5),)) == (outer, inner)


def test_missing_evidence_has_no_containment_decision() -> None:
    with pytest.raises(ValueError, match="evidence span"):
        enclosing_quotations(quotations("“A”"), ())
