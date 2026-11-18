"""Sliding lexical feature tracks on the surface-token axis of one account document."""

from collections import deque
from fractions import Fraction
from itertools import accumulate
from typing import Annotated, Literal, Self

from pydantic import Field, FiniteFloat, model_validator

from ._base import Digest, Model, Name, _validate_instance
from .feature_windows import LexicalLedger, Lexicon
from .model import Document, Span, _utf16_offsets
from .recall_intake import _token_spans
from .rich_account import SupportedAccount, validate_supported_account
from .serialization import digest

type WindowReducer = Literal["sum", "mean", "maximum", "variance", "slope"]
type WindowStatus = Literal[
    "observed",
    "ineligible",
    "all-missing",
    "below-coverage",
    "insufficient-positions",
    "unrepresentable",
]


class SurfaceWindowSpec(Model):
    """Declare the token axis, scalar measurement and eligibility rule for a derived track."""

    schema_version: Literal["storymodel.surface-window-spec/v1"] = (
        "storymodel.surface-window-spec/v1"
    )
    document: Name
    width: Annotated[int, Field(gt=0)]
    step: Annotated[int, Field(gt=0)] = 1
    basis: Literal["lexical-tokens", "all-tokens"] = "lexical-tokens"
    edge: Literal["keep-partial", "pad", "drop-partial"] = "keep-partial"
    measure: Literal["length", "type-frequency", "lexicon"] = "length"
    lexicon: Lexicon | None = None
    reducer: WindowReducer = "mean"
    min_coverage: Annotated[FiniteFloat, Field(ge=0, le=1)] = 0.0
    fail_on_missing: bool = False

    @model_validator(mode="after")
    def check_policy(self) -> Self:
        if (self.measure == "lexicon") != (self.lexicon is not None):
            raise ValueError("lexicon measurements require exactly one lexicon")
        if self.fail_on_missing and self.min_coverage:
            raise ValueError("choose fail_on_missing or a minimum coverage")
        return self


class SurfaceSample(Model):
    """One occurrence in token order, including unmeasured and ineligible occurrences."""

    span: Span
    lexical: bool
    value: FiniteFloat | None


class SurfaceWindow(Model):
    """The half-open token range, UTF-16 support, counts and scalar result of one window."""

    token_start: int
    token_end: int
    support: Span
    complete: bool
    padding: int
    eligible: int
    observed: int
    status: WindowStatus
    value: FiniteFloat | None


class SurfaceWindowTrack(Model):
    """Both the raw observations and their reduction can be inspected against the account."""

    schema_version: Literal["storymodel.surface-windows/v1"] = "storymodel.surface-windows/v1"
    account_sha256: Digest
    spec: SurfaceWindowSpec
    samples: tuple[SurfaceSample, ...]
    windows: tuple[SurfaceWindow, ...]


def _samples(document: Document, spec: SurfaceWindowSpec) -> tuple[SurfaceSample, ...]:
    text = document.text
    ranges = _token_spans(text, (0, len(text)))
    ledger = LexicalLedger([text[start:end] for start, end in ranges])
    offsets = _utf16_offsets(text)
    result = []
    for index, (token, (start, end)) in enumerate(zip(ledger.tokens, ranges, strict=True)):
        value: float | None = None
        if token.normalized is not None:
            if spec.measure == "length":
                value = token.codepoint_length
            elif spec.measure == "type-frequency":
                value = ledger.type_frequency(index)
            else:
                assert spec.lexicon is not None
                value = spec.lexicon.entries.get(token.normalized)
        result.append(
            SurfaceSample(
                span=Span(start=offsets[start], end=offsets[end]),
                lexical=token.lexical,
                value=value,
            )
        )
    return tuple(result)


def _represent(value: Fraction) -> tuple[WindowStatus, float | None]:
    try:
        rounded = float(value)
    except OverflowError:
        return "unrepresentable", None
    if not rounded and value:
        return "unrepresentable", None
    return "observed", rounded


def _reduce_windows(
    samples: tuple[SurfaceSample, ...], spec: SurfaceWindowSpec
) -> tuple[SurfaceWindow, ...]:
    axis = [i for i, s in enumerate(samples) if s.lexical or spec.basis == "all-tokens"]
    eligible = list(accumulate((int(s.lexical) for s in samples), initial=0))
    observed = list(accumulate((int(s.value is not None) for s in samples), initial=0))

    # Binary64 values share a power-of-two denominator. Exact integer prefix sums avoid
    # cancellation when subtracting two prefixes, even after a very large earlier sample.
    ratios = [s.value.as_integer_ratio() if s.value is not None else (0, 1) for s in samples]
    scale = max((d for _, d in ratios), default=1)
    scaled_values = [n * (scale // d) for n, d in ratios]
    value_sums = list(accumulate(scaled_values, initial=0))
    value_squares = (
        list(accumulate((y * y for y in scaled_values), initial=0))
        if spec.reducer == "variance"
        else []
    )
    position_sums: list[int] = []
    position_squares: list[int] = []
    cross_products: list[int] = []
    if spec.reducer == "slope":
        positions = [i if s.value is not None else 0 for i, s in enumerate(samples)]
        position_sums = list(accumulate(positions, initial=0))
        position_squares = list(accumulate((x * x for x in positions), initial=0))
        cross_products = list(accumulate((i * y for i, y in enumerate(scaled_values)), initial=0))

    maxima: deque[int] = deque()
    scanned = 0
    windows = []
    for start in range(0, len(axis), spec.step):
        stop = min(start + spec.width, len(axis))
        short = start + spec.width - stop
        if short and spec.edge == "drop-partial":
            break
        lo, hi = axis[start], axis[stop - 1] + 1
        if spec.reducer == "maximum":
            while maxima and maxima[0] < lo:
                maxima.popleft()
            for i in range(max(scanned, lo), hi):
                if samples[i].value is not None:
                    while maxima and scaled_values[maxima[-1]] <= scaled_values[i]:
                        maxima.pop()
                    maxima.append(i)
            scanned = hi
        n, total = observed[hi] - observed[lo], eligible[hi] - eligible[lo]
        status: WindowStatus
        value: float | None = None
        if not total:
            status = "ineligible"
        elif spec.fail_on_missing and n < total:
            raise ValueError(f"window [{lo}, {hi}) has {total - n} missing eligible measurements")
        elif n / total < spec.min_coverage:
            status = "below-coverage"
        elif not n:
            status = "all-missing"
        elif spec.reducer == "slope" and n < 2:
            status = "insufficient-positions"
        else:
            sum_y = value_sums[hi] - value_sums[lo]
            if spec.reducer == "slope":
                sum_x = position_sums[hi] - position_sums[lo]
                exact = Fraction(
                    n * (cross_products[hi] - cross_products[lo]) - sum_x * sum_y,
                    scale * (n * (position_squares[hi] - position_squares[lo]) - sum_x * sum_x),
                )
            elif spec.reducer == "variance":
                exact = Fraction(
                    n * (value_squares[hi] - value_squares[lo]) - sum_y * sum_y, (n * scale) ** 2
                )
            elif spec.reducer == "maximum":
                exact = Fraction(scaled_values[maxima[0]], scale)
            else:
                exact = Fraction(sum_y, scale * n if spec.reducer == "mean" else scale)
            status, value = _represent(exact)
        windows.append(
            SurfaceWindow(
                token_start=lo,
                token_end=hi,
                support=Span(start=samples[lo].span.start, end=samples[hi - 1].span.end),
                eligible=total,
                observed=n,
                status=status,
                value=value,
                complete=not short,
                padding=short if spec.edge == "pad" else 0,
            )
        )
    return tuple(windows)


def surface_windows(account: SupportedAccount, spec: SurfaceWindowSpec) -> SurfaceWindowTrack:
    """Compute sliding summaries over the named document's actual token occurrences."""
    account = validate_supported_account(account)
    spec = _validate_instance(SurfaceWindowSpec, spec)
    document = next((d for d in account.documents if d.id == spec.document), None)
    if document is None:
        raise ValueError("window document is outside the supplied account")
    samples = _samples(document, spec)
    return SurfaceWindowTrack(
        account_sha256=digest(account.model_dump(mode="json")),
        spec=spec,
        samples=samples,
        windows=_reduce_windows(samples, spec),
    )
