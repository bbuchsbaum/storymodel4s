"""Traditional Autobiographical Interview scores from checked fractional assessments.

Weights are non-negative *relative* weights at this module's boundary. The
scorer normalizes each axis when routing mass and preserves the submitted weights
in saved assessments. A missing ``count_mass`` is unavailable evidence; an observed zero is a real
zero and does not create a hard-count vote.
"""

from __future__ import annotations

import math
import sys
from collections import defaultdict
from collections.abc import Sequence
from fractions import Fraction
from typing import Annotated, Literal, Self

from pydantic import Field, TypeAdapter, field_serializer, model_validator

from ._base import Model, Name

type EpisodeScope = Literal[
    "target-specific", "other-specific", "extended", "repeated-or-categoric"
]
type AddressKind = Literal[
    "episode",
    "repetition",
    "general-knowledge",
    "unresolved",
    "autobiographical-fact",
    "self-knowledge",
    "relationship-knowledge",
    "life-period-knowledge",
    "habit-or-routine",
    "metacognitive",
    "editorial",
    "evaluation",
    "conversational-repair",
    "task-commentary",
    "association",
    "inference",
]
type Facet = Literal["event", "place", "time", "perceptual", "thought-emotion", "other"]
type Category = Literal[
    "internal-event",
    "internal-place",
    "internal-time",
    "internal-perceptual",
    "internal-thought-emotion",
    "external-event",
    "external-semantic",
    "repetition",
    "other",
]

Nonnegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
_CATEGORIES: tuple[Category, ...] = (
    "internal-event",
    "internal-place",
    "internal-time",
    "internal-perceptual",
    "internal-thought-emotion",
    "external-event",
    "external-semantic",
    "repetition",
    "other",
)
_INTERNAL_BY_FACET: dict[Facet, Category] = {
    "event": "internal-event",
    "place": "internal-place",
    "time": "internal-time",
    "perceptual": "internal-perceptual",
    "thought-emotion": "internal-thought-emotion",
    "other": "other",
}
_SEMANTIC_KINDS = {
    "general-knowledge",
    "autobiographical-fact",
    "self-knowledge",
    "relationship-knowledge",
    "life-period-knowledge",
    "habit-or-routine",
}


def _sum(values: Sequence[float], *, label: str) -> float:
    """Sum finite contributions with math.fsum, refusing overflow."""
    try:
        result = math.fsum(values)
    except OverflowError as error:
        raise ValueError(f"{label} is not representable as a finite float") from error
    if not math.isfinite(result):
        raise ValueError(f"{label} is not representable as a finite float")
    return result


def _as_float(value: Fraction) -> float:
    """Refuse a positive contribution too small to appear in the output."""
    number = float(value)
    if value and not number:
        raise ValueError("interview score underflows binary64")
    if 0 < number < sys.float_info.min and Fraction(number) != value:
        raise ValueError("interview score loses precision in the subnormal range")
    return number


def _fraction(numerator: float, total: float) -> float | None:
    if not total:
        return None
    result = numerator / total
    if numerator and not result:
        raise ValueError("interview fraction underflows binary64")
    return result


class AddressWeight(Model):
    """One possible memory address with an uncalibrated relative routing weight."""

    kind: AddressKind
    ref: Name | None = None
    weight: Nonnegative

    @model_validator(mode="after")
    def checked_reference(self) -> Self:
        if (self.kind in {"episode", "repetition"}) != (self.ref is not None):
            raise ValueError("only episode and repetition addresses require ref")
        return self


class Assessment(Model):
    """A checked detail score; ``None`` count mass means unavailable, never zero."""

    detail: Name
    count_mass: Nonnegative | None
    count_missing_reason: Name | None = None
    addresses: Annotated[tuple[AddressWeight, ...], Field(min_length=1)]
    facets: Annotated[dict[Facet, Nonnegative], Field(min_length=1)]
    calibration_model: Name | None = None

    @model_validator(mode="after")
    def checked_axes(self) -> Self:
        if self.count_mass is not None and self.count_missing_reason is not None:
            raise ValueError("only missing count mass can carry a missing reason")
        address_keys = [(item.kind, item.ref) for item in self.addresses]
        if len(set(address_keys)) != len(address_keys):
            raise ValueError("duplicate address")
        if not any(a.weight for a in self.addresses) or not any(self.facets.values()):
            raise ValueError("address and facet weights must have positive total mass")
        return self


class ScorePolicy(Model):
    """A versioned projection of assessed addresses onto traditional AI columns."""

    version: Name = "ai-standard-0.1"
    internal_facets: frozenset[Facet] = frozenset(
        {"event", "place", "time", "perceptual", "thought-emotion"}
    )
    external_scopes: frozenset[EpisodeScope] = frozenset(
        {"other-specific", "extended", "repeated-or-categoric"}
    )
    repetition_rule: Literal["count-as-repetition", "ignore"] = "count-as-repetition"
    phase_handling: Literal["separate", "pooled"] = "separate"
    hard_count_rule: Literal["expected-rounded", "argmax-address"] = "expected-rounded"

    @field_serializer("internal_facets", "external_scopes", when_used="json")
    def sorted_members(self, values: frozenset[str]) -> list[str]:
        return sorted(values)


class Interval(Model):
    """A modal-support bound, not a calibrated credible interval."""

    low: Nonnegative
    high: Nonnegative


class ExpectedCount(Model):
    """A count-shaped raw expectation unless ``calibration_model`` names calibration."""

    point: Nonnegative
    interval: Interval
    calibration_model: Name | None

    @property
    def label(self) -> str:
        return (
            "raw-expectation"
            if self.calibration_model is None
            else f"calibrated:{self.calibration_model}"
        )


class Coverage(Model):
    """Observed count masses over all supplied details."""

    eligible: Annotated[int, Field(ge=0)]
    observed: Annotated[int, Field(ge=0)]
    missing_by_reason: dict[Name, int]


class Resolution(Model):
    """Observed count mass split into scored, unresolved, and policy-excluded arms."""

    total_mass: Nonnegative
    resolved_mass: Nonnegative
    unresolved_mass: Nonnegative
    excluded_mass: Nonnegative
    resolved_fraction: Nonnegative | None
    unresolved_fraction: Nonnegative | None
    excluded_fraction: Nonnegative | None
    excluded_by: dict[Literal["repetition-policy"], Nonnegative]


class ScoreSheet(Model):
    """Nine-category score sheet for one already selected assessment stratum."""

    policy: ScorePolicy
    expected: dict[Category, ExpectedCount]
    hard: dict[Category, Annotated[int, Field(ge=0)]]
    coverage: Coverage
    resolution: Resolution
    internal_ratio: Nonnegative | None


_EPISODES = TypeAdapter(dict[Name, EpisodeScope])


def _route(
    row: Assessment, episodes: dict[str, EpisodeScope], policy: ScorePolicy
) -> tuple[dict[Category, Fraction], Fraction, Fraction]:
    # Exact arithmetic within each detail avoids rounding away a small placed
    # share when most of a unit's mass is unresolved. Keep original weights intact.
    parts: dict[Category, Fraction] = defaultdict(Fraction)
    unresolved = excluded = Fraction(0)
    weights = [Fraction(a.weight) for a in row.addresses]
    total = sum(weights, Fraction(0))
    facets = {f: Fraction(w) for f, w in row.facets.items()}
    facet_total = sum(facets.values(), Fraction(0))
    for a, w in zip(row.addresses, weights, strict=True):
        share = w / total
        category: Category
        if a.kind == "episode":
            if a.ref is None or a.ref not in episodes:
                raise ValueError(f"unknown episode: {a.ref}")
            scope = episodes[a.ref]
            if scope == "target-specific":
                for f, fw in facets.items():
                    category = _INTERNAL_BY_FACET[f] if f in policy.internal_facets else "other"
                    parts[category] += share * fw / facet_total
                continue
            category = "external-event" if scope in policy.external_scopes else "other"
        elif a.kind == "unresolved":
            unresolved += share
            continue
        elif a.kind == "repetition":
            if policy.repetition_rule == "ignore":
                excluded += share
                continue
            category = "repetition"
        elif a.kind in _SEMANTIC_KINDS:
            category = "external-semantic"
        else:
            category = "other"
        parts[category] += share
    return {k: v for k, v in parts.items() if v}, unresolved, excluded


def compute_scores(
    rows: Sequence[Assessment], episodes: dict[str, EpisodeScope], policy: ScorePolicy | None = None
) -> ScoreSheet:
    """Project one stratum of assessments into scored, unresolved and excluded count mass."""
    rules = ScorePolicy() if policy is None else ScorePolicy.model_validate(policy)
    catalog = _EPISODES.validate_python(episodes, strict=True)
    if list(catalog.values()).count("target-specific") > 1:
        raise ValueError("designate at most one target-specific episode")
    observations = tuple(Assessment.model_validate(r) for r in rows)
    if len({r.detail for r in observations}) != len(observations):
        raise ValueError("duplicate assessment for a detail")
    models = {r.calibration_model for r in observations}
    calibration = next(iter(models)) if len(models) == 1 else None
    points: dict[Category, list[float]] = defaultdict(list)
    lows: dict[Category, list[float]] = defaultdict(list)
    highs: dict[Category, list[float]] = defaultdict(list)
    votes: dict[Category, int] = defaultdict(int)
    placed, unknown, ignored = [], [], []
    missing: dict[str, int] = defaultdict(int)
    for row in observations:
        shares, unresolved, excluded = _route(row, catalog, rules)
        if row.count_mass is None:
            if row.count_missing_reason is not None:
                missing[row.count_missing_reason] += 1
            continue
        count = Fraction(row.count_mass)
        resolved = _as_float(count * sum(shares.values(), Fraction(0)))
        placed.append(resolved)
        unknown.append(_as_float(count * unresolved))
        ignored.append(_as_float(count * excluded))
        if not resolved:
            continue
        mode = min(shares, key=lambda c: (-shares[c], c))
        votes[mode] += 1
        for c, share in shares.items():
            point = _as_float(count * share)
            points[c].append(point)
            highs[c].append(resolved)
            if c == mode:
                lows[c].append(point)

    expected, hard = {}, {}
    for c in _CATEGORIES:
        point = _sum(points[c], label="category count")
        expected[c] = ExpectedCount(
            point=point,
            interval=Interval(
                low=_sum(lows[c], label="modal bound"), high=_sum(highs[c], label="support bound")
            ),
            calibration_model=calibration,
        )
        # Adding 0.5 before flooring rounds the representable value just below 0.5 up.
        integer = math.floor(point)
        hard[c] = (
            integer + int(point - integer >= 0.5)
            if rules.hard_count_rule == "expected-rounded"
            else votes[c]
        )
    resolved_mass = _sum(placed, label="placed mass")
    unresolved_mass = _sum(unknown, label="unresolved mass")
    excluded_mass = _sum(ignored, label="policy-excluded mass")
    total = _sum(
        [r.count_mass for r in observations if r.count_mass is not None], label="total mass"
    )
    internal = _sum(
        [e.point for c, e in expected.items() if c.startswith("internal-")], label="internal mass"
    )
    scored = _sum([e.point for e in expected.values()], label="scored mass")
    return ScoreSheet(
        policy=rules,
        expected=expected,
        hard=hard,
        coverage=Coverage(
            eligible=len(observations), observed=len(placed), missing_by_reason=dict(missing)
        ),
        resolution=Resolution(
            total_mass=total,
            resolved_mass=resolved_mass,
            unresolved_mass=unresolved_mass,
            excluded_mass=excluded_mass,
            resolved_fraction=_fraction(resolved_mass, total),
            unresolved_fraction=_fraction(unresolved_mass, total),
            excluded_fraction=_fraction(excluded_mass, total),
            excluded_by={"repetition-policy": excluded_mass / total} if excluded_mass else {},
        ),
        internal_ratio=_fraction(internal, scored),
    )
