"""Sliding lexical feature tracks on the surface-token axis of one account document."""

from bisect import bisect_left
from collections import deque
from collections.abc import Iterable, Sequence
from fractions import Fraction
from itertools import accumulate
from typing import Annotated, Literal, NamedTuple, Self, overload

from pydantic import Field, FiniteFloat, field_validator, model_validator

from ._base import Digest, Identified, Model, Name, _validate_instance
from .feature_reduction import Kernel, _distance_mean, _KernelStatus, _represent
from .feature_windows import LexicalLedger, Lexicon
from .model import Document, Span, _utf16_offsets
from .recall_intake import _paragraph_spans, _sentence_spans, _token_spans
from .rich_account import SupportedAccount, validate_supported_account
from .serialization import digest

type WindowBasis = Literal["lexical-tokens", "all-tokens", "sentences"]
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


class _ReductionPolicy(Model):
    """Coverage requirements shared by graph evidence and sliding windows."""

    min_coverage: Annotated[FiniteFloat, Field(ge=0, le=1)] = 0.0
    fail_on_missing: bool = False

    @model_validator(mode="after")
    def check_coverage(self) -> Self:
        if self.fail_on_missing and self.min_coverage:
            raise ValueError("choose fail_on_missing or a minimum coverage")
        return self


class _WindowPolicy(_ReductionPolicy):
    width: Annotated[int, Field(gt=0)]
    step: Annotated[int, Field(gt=0)] = 1
    basis: WindowBasis = "lexical-tokens"
    edge: Literal["keep-partial", "pad", "drop-partial"] = "keep-partial"


class SurfaceWindowSpec(_WindowPolicy):
    """Declare a lexical measurement for a derived track."""

    schema_version: Literal["storymodel.surface-window-spec/v1"] = (
        "storymodel.surface-window-spec/v1"
    )
    document: Name
    measure: Literal["length", "type-frequency", "lexicon"] = "length"
    lexicon: Lexicon | None = None
    reducer: WindowReducer | Kernel = "mean"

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
    reducer: WindowReducer | Literal["weighted-mean"] | Kernel = "mean"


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
    status: WindowStatus | Literal["outside-kernel-support"]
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


def _samples(
    document: Document, measure: Literal["length", "type-frequency"] | Lexicon
) -> tuple[SurfaceSample, ...]:
    ledger, spans = _tokenize(document)
    result = []
    for index, (token, span) in enumerate(zip(ledger.tokens, spans, strict=True)):
        value: float | None = None
        if token.normalized is not None:
            if measure == "length":
                value = token.codepoint_length
            elif measure == "type-frequency":
                value = ledger.type_frequency(index)
            else:
                assert isinstance(measure, Lexicon)
                value = measure.entries.get(token.normalized)
        result.append(
            SurfaceSample(
                span=span,
                lexical=token.lexical,
                value=value,
            )
        )
    return tuple(result)


def _measured_samples(
    document: Document,
    track: TokenFeatureTrack,
    eligibility: Literal["lexical-tokens", "all-tokens"],
) -> tuple[MeasuredSurfaceSample, ...]:
    ledger, spans = _tokenize(document)
    readings = {r.span: r for r in track.observations}
    result = []
    for token, span in zip(ledger.tokens, spans, strict=True):
        reading = readings.pop(span, None)
        weight = value = reason = None
        status: Literal["observed", "missing", "ineligible", "excluded"]
        if eligibility == "lexical-tokens" and not token.lexical:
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


type _Reducer = WindowReducer | Literal["weighted-mean"]
type _TokenRuns = tuple[tuple[int, int], ...]


class _Reduction(NamedTuple):
    eligible: int
    observed: int
    status: WindowStatus
    value: float | None


class _ScalarIndex:
    """Exact prefix moments on original token ordinals, reusable across disjoint selections."""

    def __init__(self, samples: tuple[SurfaceSample, ...], reducer: _Reducer) -> None:
        self.reducer = reducer
        self.samples = samples
        self.eligible = list(accumulate((int(s.eligible) for s in samples), initial=0))
        self.observed = list(accumulate((int(s.value is not None) for s in samples), initial=0))
        self.scale, self.values = _scale(s.value if s.value is not None else 0.0 for s in samples)
        self.value_sums = list(accumulate(self.values, initial=0))
        if reducer == "variance":
            self.value_squares = list(accumulate((v * v for v in self.values), initial=0))
        if reducer == "slope":
            positions = [i if s.value is not None else 0 for i, s in enumerate(samples)]
            self.position_sums = list(accumulate(positions, initial=0))
            self.position_squares = list(accumulate((x * x for x in positions), initial=0))
            self.cross_products = list(
                accumulate((i * y for i, y in enumerate(self.values)), initial=0)
            )
        if reducer == "weighted-mean":
            _, weights = _scale(
                s.weight if isinstance(s, MeasuredSurfaceSample) and s.weight is not None else 0.0
                for s in samples
            )
            self.weight_sums = list(accumulate(weights, initial=0))
            self.weighted_sums = list(
                accumulate((v * w for v, w in zip(self.values, weights, strict=True)), initial=0)
            )

    def reduce(
        self, runs: _TokenRuns, policy: _ReductionPolicy, label: str, *, maximum: int | None = None
    ) -> _Reduction:
        # Runs are ordered, disjoint, half-open ranges of real token ordinals.
        def summed(prefix: list[int]) -> int:
            if len(runs) == 1:
                lo, hi = runs[0]
                return prefix[hi] - prefix[lo]
            return sum(prefix[hi] - prefix[lo] for lo, hi in runs)

        total, n = summed(self.eligible), summed(self.observed)
        if not total:
            return _Reduction(total, n, "ineligible", None)
        if policy.fail_on_missing and n < total:
            raise ValueError(f"{label} has {total - n} missing eligible measurements")
        if n / total < policy.min_coverage:
            return _Reduction(total, n, "below-coverage", None)
        if not n:
            return _Reduction(total, n, "all-missing", None)
        sum_y = summed(self.value_sums)
        if self.reducer == "slope":
            if n < 2:
                return _Reduction(total, n, "insufficient-positions", None)
            sum_x = summed(self.position_sums)
            exact = Fraction(
                n * summed(self.cross_products) - sum_x * sum_y,
                self.scale * (n * summed(self.position_squares) - sum_x * sum_x),
            )
        elif self.reducer == "variance":
            exact = Fraction(n * summed(self.value_squares) - sum_y * sum_y, (n * self.scale) ** 2)
        elif self.reducer == "weighted-mean":
            weight = summed(self.weight_sums)
            if not weight:
                return _Reduction(total, n, "zero-total-weight", None)
            exact = Fraction(summed(self.weighted_sums), self.scale * weight)
        elif self.reducer == "maximum":
            if maximum is None:
                maximum = max(
                    self.values[i]
                    for lo, hi in runs
                    for i in range(lo, hi)
                    if self.samples[i].value is not None
                )
            exact = Fraction(maximum, self.scale)
        else:
            exact = Fraction(sum_y, self.scale * n if self.reducer == "mean" else self.scale)
        status, value = _represent(exact)
        return _Reduction(total, n, status, value)


class _TokenKernelIndex:
    """Query one kernel over sliding half-open intervals of document token ordinals."""

    def __init__(self, scalar: _ScalarIndex, kernel: Kernel) -> None:
        self.scalar = scalar
        self.kernel = kernel
        self.width_num, self.width_den = kernel.bandwidth.as_integer_ratio()
        if kernel.bandwidth == 0 or kernel.shape == "gaussian":
            self.positions = [i for i, s in enumerate(scalar.samples) if s.value is not None]
        elif kernel.shape == "triangular":
            self.position_counts = list(
                accumulate(
                    (i if s.value is not None else 0 for i, s in enumerate(scalar.samples)),
                    initial=0,
                )
            )
            self.position_values = list(
                accumulate((i * v for i, v in enumerate(scalar.values)), initial=0)
            )

    def mean(self, lo: int, hi: int) -> tuple[_KernelStatus, float | None]:
        center = lo + hi - 1  # Twice the center ordinal, including half-token centers.
        if self.kernel.bandwidth == 0 or self.kernel.shape == "gaussian":
            start = bisect_left(self.positions, lo)
            end = bisect_left(self.positions, hi, start)
            if self.kernel.bandwidth == 0:
                pivot = bisect_left(self.positions, (center + 1) // 2, start, end)
                start, end = max(start, pivot - 1), min(end, pivot + 1)
            bins: dict[int, tuple[int, int]] = {}
            for offset in range(start, end):
                i = self.positions[offset]
                distance = abs(2 * i - center)
                count, total = bins.get(distance, (0, 0))
                bins[distance] = count + 1, total + self.scalar.values[i]
            return _distance_mean(bins, self.kernel, self.scalar.scale, units=2)

        # Compact kernels query exact prefix sums inside their positive or boundary support.
        radius = 2 * self.width_num // self.width_den
        left = max(lo, (center - radius + 1) // 2)
        right = min(hi, (center + radius) // 2 + 1)
        if self.kernel.shape == "rectangular":
            mass = self.scalar.observed[right] - self.scalar.observed[left]
            total = self.scalar.value_sums[right] - self.scalar.value_sums[left]
        else:
            mid = center // 2 + 1

            def triangle(prefix: list[int], moment: list[int]) -> int:
                # Sum x_i * (2*b - |2*i - center|), scaled by the bandwidth denominator.
                a, b = prefix[mid] - prefix[left], prefix[right] - prefix[mid]
                distance_sum = center * (a - b) + 2 * (
                    moment[right] - 2 * moment[mid] + moment[left]
                )
                return 2 * self.width_num * (a + b) - self.width_den * distance_sum

            mass = triangle(self.scalar.observed, self.position_counts)
            total = triangle(self.scalar.value_sums, self.position_values)
        if not mass:
            return "outside-kernel-support", None
        return _represent(Fraction(total, mass * self.scalar.scale))


def _basis_bounds(
    document: Document, samples: tuple[SurfaceSample, ...], basis: WindowBasis
) -> tuple[Sequence[int], Sequence[int]]:
    """First and last token ordinal of each position on the requested axis."""
    if basis == "all-tokens":
        tokens = range(len(samples))
        return tokens, tokens
    if basis == "lexical-tokens":
        lexical = [i for i, sample in enumerate(samples) if sample.lexical]
        return lexical, lexical
    offsets = _utf16_offsets(document.text)
    first, last = [], []
    cursor = 0
    for paragraph in _paragraph_spans(document.text):
        for start, end in _sentence_spans(document.text, paragraph):
            lo, hi = offsets[start], offsets[end]
            while cursor < len(samples) and samples[cursor].span.end <= lo:
                cursor += 1
            begin = cursor
            while cursor < len(samples) and samples[cursor].span.start < hi:
                cursor += 1
            if begin < cursor:
                first.append(begin)
                last.append(cursor - 1)
    return first, last


def _reduce_windows(
    document: Document,
    samples: tuple[SurfaceSample, ...],
    spec: SurfaceWindowSpec | MeasuredWindowSpec,
) -> tuple[SurfaceWindow, ...]:
    first, last = _basis_bounds(document, samples, spec.basis)
    reducer = spec.reducer
    index = _ScalarIndex(samples, "mean" if isinstance(reducer, Kernel) else reducer)
    kernel_index = _TokenKernelIndex(index, reducer) if isinstance(reducer, Kernel) else None
    maxima: deque[int] = deque()
    scanned = 0
    windows = []
    for start in range(0, len(first), spec.step):
        stop = min(start + spec.width, len(first))
        short = start + spec.width - stop
        if short and spec.edge == "drop-partial":
            break
        lo, hi = first[start], last[stop - 1] + 1
        if spec.reducer == "maximum":
            while maxima and maxima[0] < lo:
                maxima.popleft()
            for i in range(max(scanned, lo), hi):
                if samples[i].value is not None:
                    while maxima and index.values[maxima[-1]] <= index.values[i]:
                        maxima.pop()
                    maxima.append(i)
            scanned = hi
        reduced = index.reduce(
            ((lo, hi),),
            spec,
            f"window [{lo}, {hi})",
            maximum=index.values[maxima[0]] if maxima else None,
        )
        status: WindowStatus | Literal["outside-kernel-support"] = reduced.status
        value = reduced.value
        if kernel_index is not None and status in ("observed", "unrepresentable"):
            status, value = kernel_index.mean(lo, hi)
        windows.append(
            SurfaceWindow(
                token_start=lo,
                token_end=hi,
                support=Span(start=samples[lo].span.start, end=samples[hi - 1].span.end),
                eligible=reduced.eligible,
                observed=reduced.observed,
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
        measured = _measured_samples(document, spec.track, spec.eligibility)
        return MeasuredWindowTrack(
            account_sha256=account_sha,
            spec=spec,
            samples=measured,
            windows=_reduce_windows(document, measured, spec),
        )
    if spec.measure == "lexicon":
        assert spec.lexicon is not None
        samples = _samples(document, spec.lexicon)
    else:
        samples = _samples(document, spec.measure)
    return SurfaceWindowTrack(
        account_sha256=account_sha,
        spec=spec,
        samples=samples,
        windows=_reduce_windows(document, samples, spec),
    )
