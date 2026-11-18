"""Distance-weighted means on observed scalar feature measurements."""

from decimal import Context, Decimal, localcontext
from fractions import Fraction
from functools import lru_cache
from math import exp, sqrt
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat

from ._base import Model


class Kernel(Model):
    """Shape and bandwidth of a mean weighted by distance from a window center."""

    shape: Literal["rectangular", "triangular", "gaussian"]
    bandwidth: Annotated[FiniteFloat, Field(ge=0)]


type _KernelStatus = Literal["observed", "unrepresentable", "outside-kernel-support"]


def _represent(value: Fraction) -> tuple[Literal["observed", "unrepresentable"], float | None]:
    try:
        rounded = float(value)
    except OverflowError:
        return "unrepresentable", None
    if not rounded and value:
        return "unrepresentable", None
    return "observed", rounded


@lru_cache(maxsize=1024)
def _wide_gaussian_weight(squared_offset: int, bandwidth: float, units: int) -> Decimal:
    # The same distance recurs across sliding windows. Cache only geometry, never readings.
    with localcontext(Context(prec=700)):
        width_squared = 2 * (units * Decimal.from_float(bandwidth)) ** 2
        exponent = -Decimal(squared_offset) / width_squared
        # Even the largest reading times every addressable token at this weight
        # contributes less than half the smallest binary64 subnormal.
        return Decimal(0) if exponent < -2000 else exponent.exp()


def _wide_gaussian_mean(
    bins: dict[int, tuple[int, int]], nearest: int, bandwidth: float, scale: int, units: int
) -> tuple[Literal["observed", "unrepresentable"], float | None]:
    # Binary64 spans about 632 decimal orders from its largest value to its smallest.
    # Extra digits keep cancellation across that range from hiding a finite reading.
    with localcontext(Context(prec=700)):
        numerator = Decimal(0)
        mass = Decimal(0)
        for d, (count, total) in bins.items():
            weight = _wide_gaussian_weight(d * d - nearest * nearest, bandwidth, units)
            numerator += weight * total
            mass += weight * count
        if not numerator:
            # Exact within-distance cancellations have already been grouped in bins.
            if any(total for _, total in bins.values()):
                return "unrepresentable", None
            return "observed", 0.0
        value = float(numerator / (scale * mass))
        return ("observed", value) if value else ("unrepresentable", None)


def _distance_mean(
    bins: dict[int, tuple[int, int]], kernel: Kernel, scale: int, *, units: int = 1
) -> tuple[_KernelStatus, float | None]:
    """Pool observed counts and scaled sums in integer distance ticks."""
    nearest = min(bins)
    bw = kernel.bandwidth
    if bw == 0:
        n, total = bins[nearest]
        return _represent(Fraction(total, n * scale))
    weighted = Fraction()
    mass = Fraction()
    absolute_sum = Fraction()
    for d, (count, total) in bins.items():
        weight: Fraction
        if kernel.shape == "rectangular":
            weight = Fraction(int(Fraction(d, units) <= bw))
        elif kernel.shape == "triangular":
            weight = max(Fraction(), 1 - Fraction(d, units) / Fraction(bw))
        else:
            # Subtract the nearest observed squared distance before exponentiating.
            # This common factor cancels in a mean; the nearest bin always has weight 1.
            z = (sqrt(d * d - nearest * nearest) / units) / bw
            exponent = -0.5 * z * z
            weight = Fraction(exp(exponent))
            # Tiny weights can multiply large readings. Recompute in a wider exponent
            # range even if other bins have ordinary weights.
            if exponent < -700 and total:
                return _wide_gaussian_mean(bins, nearest, bw, scale, units)
            absolute_sum += weight * abs(total)
        weighted += weight * total
        mass += weight * count
    if not mass:
        return "outside-kernel-support", None
    if kernel.shape == "gaussian" and absolute_sum and abs(weighted) * 1000 < absolute_sum:
        return _wide_gaussian_mean(bins, nearest, bw, scale, units)
    return _represent(weighted / (mass * scale))
