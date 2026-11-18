"""Sliding lexical feature tracks on the surface-token axis of one account document."""

from collections import deque
from collections.abc import Iterable
from fractions import Fraction
from itertools import accumulate
from typing import Annotated, Literal, Self, overload

from pydantic import Field, FiniteFloat, field_validator, model_validator

from ._base import Digest, Identified, Model, Name, _validate_instance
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
    "zero-total-weight",
]


class _WindowPolicy(Model):
    """Shared window geometry and coverage rules for raw and built-in measurements."""

    width: Annotated[int, Field(gt=0)]
    step: Annotated[int, Field(gt=0)] = 1
    basis: Literal["lexical-tokens", "all-tokens"] = "lexical-tokens"
    edge: Literal["keep-partial", "pad", "drop-partial"] = "keep-partial"
    min_coverage: Annotated[FiniteFloat, Field(ge=0, le=1)] = 0.0
    fail_on_missing: bool = False

    @model_validator(mode="after")
    def check_coverage(self) -> Self:
        if self.fail_on_missing and self.min_coverage:
            raise ValueError("choose fail_on_missing or a minimum coverage")
        return self


class SurfaceWindowSpec(_WindowPolicy):
    """Declare a lexical measurement for a derived track."""

    schema_version: Literal["storymodel.surface-window-spec/v1"] = (
        "storymodel.surface-window-spec/v1"
    )
    document: Name
    measure: Literal["length", "type-frequency", "lexicon"] = "length"
    lexicon: Lexicon | None = None
    reducer: WindowReducer = "mean"

    @model_validator(mode="after")
    def check_lexicon(self) -> Self:
        if (self.measure == "lexicon") != (self.lexicon is not None):
            raise ValueError("lexicon measurements require exactly one lexicon")
        return self


class TokenMeasurement(Model):
    """A provider reading for one exact UTF-16 token span."""

    span: Span
    status: Literal["observed", "missing", "ineligible"]
    value: FiniteFloat | None = None
    weight: Annotated[FiniteFloat, Field(ge=0)] | None = None
    reason: Name | None = None

    @model_validator(mode="after")
    def check_reading(self) -> Self:
        if self.status == "observed":
            if self.value is None or self.reason is not None:
                raise ValueError("an observed token requires a finite value and no missing reason")
        elif self.reason is None or self.value is not None or self.weight is not None:
            raise ValueError("a missing or ineligible token requires only its reason")
        return self


class TokenFeatureTrack(Identified):
    """Sparse provider observations, bound to their document, units and producer receipt."""

    namespace = "token-feature-track/v1"
    document: Name
    name: Name
    units: Name
    producer: Name
    receipt_sha256: Digest
    observations: tuple[TokenMeasurement, ...]

    @field_validator("observations")
    @classmethod
    def order_occurrences(
        cls, readings: tuple[TokenMeasurement, ...]
    ) -> tuple[TokenMeasurement, ...]:
        if len({r.span for r in readings}) != len(readings):
            raise ValueError("duplicate token measurement span")
        return tuple(sorted(readings, key=lambda r: (r.span.start, r.span.end)))


class MeasuredWindowSpec(_WindowPolicy):
    """Choose a window basis and a separate measurement population for a supplied scalar track."""

    schema_version: Literal["storymodel.surface-window-spec/v2"] = (
        "storymodel.surface-window-spec/v2"
    )
    track: TokenFeatureTrack
    eligibility: Literal["lexical-tokens", "all-tokens"] = "lexical-tokens"
    reducer: WindowReducer | Literal["weighted-mean"] = "mean"


class SurfaceSample(Model):
    """One occurrence in token order, including unmeasured and ineligible occurrences."""

    span: Span
    lexical: bool
    value: FiniteFloat | None

    @property
    def eligible(self) -> bool:
        """A built-in lexical measure applies to lexical tokens."""
        return self.lexical


class MeasuredSurfaceSample(SurfaceSample):
    """The outcome after applying eligibility; the recipe retains the original provider reading."""

    status: Literal["observed", "missing", "ineligible", "excluded"]
    reason: Name | None
    weight: FiniteFloat | None

    @property
    def eligible(self) -> bool:
        """A missing measurement still belongs to the reduction population."""
        return self.status in ("observed", "missing")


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


class MeasuredWindowTrack(Model):
    """A replayable window reduction of one sparse occurrence-bound measurement track."""

    schema_version: Literal["storymodel.surface-windows/v2"] = "storymodel.surface-windows/v2"
    account_sha256: Digest
    spec: MeasuredWindowSpec
    samples: tuple[MeasuredSurfaceSample, ...]
    windows: tuple[SurfaceWindow, ...]


def _tokenize(document: Document) -> tuple[LexicalLedger, tuple[Span, ...]]:
    text = document.text
    ranges = _token_spans(text, (0, len(text)))
    offsets = _utf16_offsets(text)
    return (
        LexicalLedger([text[start:end] for start, end in ranges]),
        tuple(Span(start=offsets[start], end=offsets[end]) for start, end in ranges),
    )


def _samples(document: Document, spec: SurfaceWindowSpec) -> tuple[SurfaceSample, ...]:
    ledger, spans = _tokenize(document)
    result = []
    for index, (token, span) in enumerate(zip(ledger.tokens, spans, strict=True)):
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
                span=span,
                lexical=token.lexical,
                value=value,
            )
        )
    return tuple(result)


def _measured_samples(
    document: Document, spec: MeasuredWindowSpec
) -> tuple[MeasuredSurfaceSample, ...]:
    ledger, spans = _tokenize(document)
    readings = {r.span: r for r in spec.track.observations}
    result = []
    for token, span in zip(ledger.tokens, spans, strict=True):
        reading = readings.pop(span, None)
        weight = value = reason = None
        status: Literal["observed", "missing", "ineligible", "excluded"]
        if spec.eligibility == "lexical-tokens" and not token.lexical:
            status, reason = "excluded", "nonlexical-token"
        elif reading is None:
            status, reason = "missing", "unsupplied"
        else:
            status, value, reason = reading.status, reading.value, reading.reason
            if status == "observed":
                weight = 1.0 if reading.weight is None else reading.weight
        result.append(
            MeasuredSurfaceSample(
                span=span,
                lexical=token.lexical,
                value=value,
                status=status,
                reason=reason,
                weight=weight,
            )
        )
    if readings:
        raise ValueError(
            "measurement span does not match a complete token in the selected document"
        )
    return tuple(result)


def _scale(values: Iterable[float]) -> tuple[int, list[int]]:
    """Represent finite binary64 values exactly on a common power-of-two denominator."""
    ratios = [value.as_integer_ratio() for value in values]
    scale = max((d for _, d in ratios), default=1)
    return scale, [n * (scale // d) for n, d in ratios]


def _represent(value: Fraction) -> tuple[WindowStatus, float | None]:
    try:
        rounded = float(value)
    except OverflowError:
        return "unrepresentable", None
    if not rounded and value:
        return "unrepresentable", None
    return "observed", rounded


def _reduce_windows(
    samples: tuple[SurfaceSample, ...],
    spec: SurfaceWindowSpec | MeasuredWindowSpec,
    *,
    sample_weights: Iterable[float] = (),
) -> tuple[SurfaceWindow, ...]:
    axis = [i for i, s in enumerate(samples) if s.lexical or spec.basis == "all-tokens"]
    eligible = list(accumulate((int(s.eligible) for s in samples), initial=0))
    observed = list(accumulate((int(s.value is not None) for s in samples), initial=0))

    # Binary64 values share a power-of-two denominator. Exact integer prefix sums avoid
    # cancellation when subtracting two prefixes, even after a very large earlier sample.
    scale, scaled_values = _scale(s.value if s.value is not None else 0.0 for s in samples)
    weight_sums: list[int] = []
    weighted_sums: list[int] = []
    if spec.reducer == "weighted-mean":
        _, weights = _scale(sample_weights)
        weight_sums = list(accumulate(weights, initial=0))
        weighted_sums = list(
            accumulate((v * w for v, w in zip(scaled_values, weights, strict=True)), initial=0)
        )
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
        elif spec.reducer == "weighted-mean" and weight_sums[hi] == weight_sums[lo]:
            status = "zero-total-weight"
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
            elif spec.reducer == "weighted-mean":
                exact = Fraction(
                    weighted_sums[hi] - weighted_sums[lo],
                    scale * (weight_sums[hi] - weight_sums[lo]),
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


@overload
def surface_windows(account: SupportedAccount, spec: SurfaceWindowSpec) -> SurfaceWindowTrack: ...


@overload
def surface_windows(account: SupportedAccount, spec: MeasuredWindowSpec) -> MeasuredWindowTrack: ...


def surface_windows(
    account: SupportedAccount, spec: SurfaceWindowSpec | MeasuredWindowSpec
) -> SurfaceWindowTrack | MeasuredWindowTrack:
    """Reduce built-in or supplied measurements over actual token occurrences in one document."""
    account = validate_supported_account(account)
    if isinstance(spec, MeasuredWindowSpec):
        spec = _validate_instance(MeasuredWindowSpec, spec)
        document_id = spec.track.document
    else:
        spec = _validate_instance(SurfaceWindowSpec, spec)
        document_id = spec.document
    document = next((d for d in account.documents if d.id == document_id), None)
    if document is None:
        raise ValueError("window document is outside the supplied account")
    account_sha = digest(account.model_dump(mode="json"))
    if isinstance(spec, MeasuredWindowSpec):
        measured = _measured_samples(document, spec)
        return MeasuredWindowTrack(
            account_sha256=account_sha,
            spec=spec,
            samples=measured,
            windows=_reduce_windows(
                measured,
                spec,
                sample_weights=(s.weight if s.weight is not None else 0.0 for s in measured),
            ),
        )
    samples = _samples(document, spec)
    return SurfaceWindowTrack(
        account_sha256=account_sha,
        spec=spec,
        samples=samples,
        windows=_reduce_windows(samples, spec),
    )
