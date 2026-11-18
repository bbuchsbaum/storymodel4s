"""Surface quotation marks as checked UTF-16 spans, never inferred discourse meaning."""

from typing import Literal

from ._base import Model
from .model import Span


class QuotationDefect(Model):
    """One unpairable double-quotation mark, reported instead of repaired."""

    reason: Literal["unopened-close", "mismatched-close", "unclosed-open"]
    offset: int


def scan_quotations(text: str) -> tuple[Span, ...] | QuotationDefect:
    """Return outermost-first double-quotation spans on the text's UTF-16 axis."""
    stack: list[tuple[int, bool]] = []
    closed: list[Span] = []
    offset = 0
    for character in text:
        if character == '"':
            if stack and stack[-1][1]:
                start, _ = stack.pop()
                closed.append(Span(start=start, end=offset + 1))
            else:
                stack.append((offset, True))
        elif character == "“":
            stack.append((offset, False))
        elif character == "”":
            if not stack:
                return QuotationDefect(reason="unopened-close", offset=offset)
            if stack[-1][1]:
                return QuotationDefect(reason="mismatched-close", offset=offset)
            start, _ = stack.pop()
            closed.append(Span(start=start, end=offset + 1))
        offset += 1 + (ord(character) > 0xFFFF)
    if stack:
        return QuotationDefect(reason="unclosed-open", offset=stack[0][0])
    return tuple(sorted(closed, key=lambda span: (span.start, span.end)))


def enclosing_quotations(
    quotations: tuple[Span, ...], spans: tuple[Span, ...]
) -> tuple[Span, ...] | Span:
    """Return the shared outermost-first enclosure chain, or the quote crossed by the evidence."""
    if not spans:
        raise ValueError("quotation containment requires at least one evidence span")
    enclosing: list[Span] = []
    for quote in quotations:
        contained = tuple(quote.start <= span.start and span.end <= quote.end for span in spans)
        if all(contained):
            enclosing.append(quote)
        elif any(quote.start < span.end and span.start < quote.end for span in spans):
            return quote
    return tuple(enclosing)
