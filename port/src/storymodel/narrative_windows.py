"""Centered reductions on a declared order of graph occurrences."""

from collections import defaultdict
from collections.abc import Iterable
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from heapq import heappop, heappush, merge
from math import exp, sqrt
from typing import Annotated, Literal, Self

from pydantic import Field, FiniteFloat, model_validator

from ._base import Digest, Model, Name, _validate_instance
from .evidence_features import FeatureOwner, _Family, _graph_inputs, _GraphFeatureSpec
from .model import Span
from .rich_account import SupportedAccount, validate_supported_account
from .serialization import digest
from .surface_windows import (
    MeasuredSurfaceSample,
    SurfaceSample,
    WindowStatus,
    _represent,
    _ScalarIndex,
    _TokenRuns,
)


class NarrativeKernel(Model):
    """A smoothing kernel whose bandwidth counts positions on the supplied narrative basis."""

    shape: Literal["rectangular", "triangular", "gaussian"]
    bandwidth: Annotated[FiniteFloat, Field(ge=0)]


class NarrativeWindowSpec(_GraphFeatureSpec):
    """Select a homogeneous ordered basis and the number of neighbors on either side."""

    schema_version: Literal["storymodel.narrative-window-spec/v1"] = (
        "storymodel.narrative-window-spec/v1"
    )
    family: _Family
    half_width: Annotated[int, Field(ge=0)]
    kernel: NarrativeKernel | None = None

    @model_validator(mode="after")
    def kernel_is_mean(self) -> Self:
        if self.kernel is not None and self.reducer != "mean":
            raise ValueError("narrative kernels require the mean reducer")
        return self


class DistanceRun(Model):
    """A half-open token range at one nearest-member distance from the center."""

    start: int
    end: int
    distance: int


class NarrativeWindow(Model):
    """The center, member slice, covered token ranges and score for a clipped window."""

    target: Name
    member_start: int
    member_end: int
    token_ranges: _TokenRuns
    distance_runs: tuple[DistanceRun, ...]
    eligible: int
    observed: int
    status: WindowStatus | Literal["no-overlapping-tokens", "outside-kernel-support"]
    value: FiniteFloat | None


class NarrativeWindowResult(Model):
    """The ordered member citations and account-bound measurements behind each summary."""

    schema_version: Literal["storymodel.narrative-windows/v1"] = "storymodel.narrative-windows/v1"
    account_sha256: Digest
    spec: NarrativeWindowSpec
    members: tuple[FeatureOwner, ...]
    samples: tuple[MeasuredSurfaceSample | SurfaceSample, ...]
    rows: tuple[NarrativeWindow, ...]

    def spans_for(self, target: str) -> tuple[Span, ...]:
        """Return the distinct source spans cited within this center's member slice."""
        row = next((r for r in self.rows if r.target == target), None)
        if row is None:
            raise ValueError("unknown narrative window center")
        spans = {
            s
            for m in self.members[row.member_start : row.member_end]
            for e in m.evidence
            for s in e.spans
        }
        return tuple(sorted(spans, key=lambda s: (s.start, s.end)))


def _union_runs(groups: Iterable[_TokenRuns]) -> _TokenRuns:
    combined: list[tuple[int, int]] = []
    for lo, hi in merge(*groups):
        if combined and lo <= combined[-1][1]:
            combined[-1] = combined[-1][0], max(combined[-1][1], hi)
        else:
            combined.append((lo, hi))
    return tuple(combined)


class _BasisRanges:
    """Query a member slice using unions of aligned blocks instead of revisiting every owner."""

    def __init__(self, members: tuple[FeatureOwner, ...]) -> None:
        self.members = members
        self.base = 1 << max(0, (len(members) - 1).bit_length())
        self.blocks: dict[int, _TokenRuns] = {}

    def _block(self, node: int) -> _TokenRuns:
        if node >= self.base:
            return self.members[node - self.base].token_ranges
        if node not in self.blocks:
            self.blocks[node] = _union_runs((self._block(2 * node), self._block(2 * node + 1)))
        return self.blocks[node]

    def between(self, lo: int, hi: int) -> _TokenRuns:
        if lo + 1 == hi:
            return self.members[lo].token_ranges
        left, right = self.base + lo, self.base + hi
        groups = []
        while left < right:
            if left % 2:
                groups.append(self._block(left))
                left += 1
            if right % 2:
                right -= 1
                groups.append(self._block(right))
            left //= 2
            right //= 2
        return _union_runs(groups)


def _distances(members: tuple[FeatureOwner, ...], center: int) -> tuple[DistanceRun, ...]:
    # The nearest member can change only at the endpoints of its token ranges.
    starts: dict[int, list[tuple[int, int]]] = defaultdict(list)
    endpoints: set[int] = set()
    for i, m in enumerate(members):
        for lo, hi in m.token_ranges:
            starts[lo].append((abs(i - center), hi))
            endpoints.update((lo, hi))
    points = sorted(endpoints)
    active: list[tuple[int, int]] = []
    runs: list[DistanceRun] = []
    for lo, hi in zip(points, points[1:]):
        for entry in starts.get(lo, ()):
            heappush(active, entry)
        while active and active[0][1] <= lo:
            heappop(active)
        if active:
            d = active[0][0]
            if runs and runs[-1].end == lo and runs[-1].distance == d:
                lo = runs.pop().start
            runs.append(DistanceRun(start=lo, end=hi, distance=d))
    return tuple(runs)


def _wide_gaussian_mean(
    bins: dict[int, tuple[int, int]], nearest: int, bandwidth: float, scale: int
) -> tuple[WindowStatus, float | None]:
    # Binary64 spans about 632 decimal orders from its largest value to its smallest.
    # Extra digits keep cancellation across that range from hiding a finite reading.
    with localcontext(Context(prec=700)):
        width_squared = 2 * Decimal.from_float(bandwidth) ** 2
        numerator = Decimal(0)
        mass = Decimal(0)
        for d, (count, total) in bins.items():
            exponent = Decimal(nearest * nearest - d * d) / width_squared
            # Even a maximum binary64 reading times every addressable token at this
            # weight contributes less than half the smallest binary64 subnormal.
            if exponent < -2000:
                continue
            weight = exponent.exp()
            numerator += weight * total
            mass += weight * count
        if not numerator:
            # Exact within-distance cancellations have already been grouped in bins.
            if any(total for _, total in bins.values()):
                return "unrepresentable", None
            return "observed", 0.0
        value = float(numerator / (scale * mass))
        return ("observed", value) if value else ("unrepresentable", None)


def _kernel_mean(
    index: _ScalarIndex, kernel: NarrativeKernel, runs: tuple[DistanceRun, ...]
) -> tuple[WindowStatus | Literal["outside-kernel-support"], float | None]:
    # Count and sum observed values once at each distance, retaining exact binary64 inputs.
    bins: dict[int, tuple[int, int]] = {}
    for run in runs:
        n = index.observed[run.end] - index.observed[run.start]
        if n:
            count, total = bins.get(run.distance, (0, 0))
            bins[run.distance] = (
                count + n,
                total + index.value_sums[run.end] - index.value_sums[run.start],
            )
    nearest = min(bins)
    bw = kernel.bandwidth
    if bw == 0:
        n, total = bins[nearest]
        return _represent(Fraction(total, n * index.scale))
    weighted = Fraction()
    mass = Fraction()
    absolute_sum = Fraction()
    for d, (count, total) in bins.items():
        weight: Fraction
        if kernel.shape == "rectangular":
            weight = Fraction(int(d <= bw))
        elif kernel.shape == "triangular":
            weight = max(Fraction(), 1 - Fraction(d) / Fraction(bw))
        else:
            # Subtract the nearest observed squared distance before exponentiating.
            # This common factor cancels in a mean; the nearest bin always has weight 1.
            z = sqrt(d * d - nearest * nearest) / bw
            exponent = -0.5 * z * z
            weight = Fraction(exp(exponent))
            # Tiny weights can multiply large readings. Recompute in a wider exponent
            # range even if other bins have ordinary weights.
            if exponent < -700 and total:
                return _wide_gaussian_mean(bins, nearest, bw, index.scale)
            absolute_sum += weight * abs(total)
        weighted += weight * total
        mass += weight * count
    if not mass:
        return "outside-kernel-support", None
    if kernel.shape == "gaussian" and absolute_sum and abs(weighted) * 1000 < absolute_sum:
        return _wide_gaussian_mean(bins, nearest, bw, index.scale)
    return _represent(weighted / (mass * index.scale))


def narrative_windows(
    account: SupportedAccount, spec: NarrativeWindowSpec
) -> NarrativeWindowResult:
    """Pool the union of evidence in each centered neighborhood of the caller's ordered basis."""
    account = validate_supported_account(account)
    spec = _validate_instance(NarrativeWindowSpec, spec)
    samples, members = _graph_inputs(account, spec)
    if any(m.family != spec.family for m in members):
        raise ValueError("every narrative window member must belong to its declared family")
    index = _ScalarIndex(samples, spec.reducer)
    rows = []
    basis_ranges = _BasisRanges(members)
    previous_bounds: tuple[int, int] | None = None
    runs: _TokenRuns = ()
    for center, member in enumerate(members):
        lo = max(0, center - spec.half_width)
        hi = min(len(members), center + spec.half_width + 1)
        if previous_bounds != (lo, hi):
            runs = basis_ranges.between(lo, hi)
            previous_bounds = lo, hi
        reduced = index.reduce(runs, spec, member.target)
        distances: tuple[DistanceRun, ...] = ()
        status: WindowStatus | Literal["no-overlapping-tokens", "outside-kernel-support"] = (
            reduced.status if runs else "no-overlapping-tokens"
        )
        value = reduced.value
        if spec.kernel is not None:
            distances = _distances(members[lo:hi], center - lo)
            if status in ("observed", "unrepresentable"):
                status, value = _kernel_mean(index, spec.kernel, distances)
        rows.append(
            NarrativeWindow(
                target=member.target,
                member_start=lo,
                member_end=hi,
                token_ranges=runs,
                distance_runs=distances,
                eligible=reduced.eligible,
                observed=reduced.observed,
                status=status,
                value=value,
            )
        )
    return NarrativeWindowResult(
        account_sha256=digest(account.model_dump(mode="json")),
        spec=spec,
        members=members,
        samples=samples,
        rows=tuple(rows),
    )
