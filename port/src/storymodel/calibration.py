"""Deterministic score calibration and calibration-error summaries."""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Sequence
from typing import Annotated, Literal, NamedTuple, Self, SupportsFloat

from pydantic import Field, model_validator

from ._base import Model
from .sequence import Finite, Probability

_EPSILON = 1e-9
# min() takes the first tied minimum. Order by displacement from log(T)=0
# so a flat likelihood preserves the identity mapping on future observations.
_TEMPERATURE_GRID = tuple(math.exp(step / 10.0) for step in sorted(range(-29, 31), key=abs))


class StorySplit(NamedTuple):
    """Indices into the caller's samples, in their original order."""

    held_out: str
    train: tuple[int, ...]
    test: tuple[int, ...]


def leave_story_out(stories: Sequence[str]) -> Iterator[StorySplit]:
    """Yield one complete story per test fold, retaining one fold of indices at a time."""
    if isinstance(stories, (str, bytes)):
        raise ValueError("expected a sequence of story identifiers")
    groups = tuple(stories)
    if any(not isinstance(s, str) or not s for s in groups):
        raise ValueError("story identifiers must be nonempty strings")
    for held_out in sorted(set(groups)):
        train: list[int] = []
        test: list[int] = []
        for i, story in enumerate(groups):
            (test if story == held_out else train).append(i)
        yield StorySplit(held_out, tuple(train), tuple(test))


class CalibrationFit(Model):
    """A checked, deterministic mapping from raw scores to probabilities."""

    method: Literal["temperature", "platt"]
    temperature: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None
    slope: Finite | None = None
    intercept: Finite | None = None

    @model_validator(mode="after")
    def _valid_parameters(self) -> Self:
        if self.method == "temperature":
            if self.temperature is None or self.slope is not None or self.intercept is not None:
                raise ValueError("temperature calibration requires only a temperature")
        elif self.temperature is not None or self.slope is None or self.intercept is None:
            raise ValueError("Platt calibration requires only slope and intercept")
        return self

    @property
    def name(self) -> str:
        """Return the compact, human-readable fitted-model label."""
        if self.method == "temperature":
            assert self.temperature is not None
            return f"temperature(T={self.temperature:.4f})"
        assert self.slope is not None and self.intercept is not None
        return f"platt(a={self.slope:.4f},b={self.intercept:.4f})"

    def predict(self, score: float) -> float:
        """Convert one score to a probability after revalidating this public boundary."""
        checked = type(self).model_validate(self)
        checked_score = _finite_number("score", score)
        if checked.method == "temperature":
            if not 0.0 <= checked_score <= 1.0:
                raise ValueError("temperature calibration requires a score in [0, 1]")
            assert checked.temperature is not None
            logit = _logit(checked_score)
            return _sigmoid(_finite_result(logit / checked.temperature))
        assert checked.slope is not None and checked.intercept is not None
        return _sigmoid(_finite_result(checked.slope * checked_score + checked.intercept))


class CalibrationBin(Model):
    """One occupied calibration bin, retaining its observable sufficient statistics."""

    count: Annotated[int, Field(gt=0)]
    mean_probability: Probability
    fraction_positive: Probability


class CalibrationMetrics(Model):
    """Calibration summaries, with undefined aggregate values represented explicitly."""

    count: Annotated[int, Field(ge=0)]
    brier: Probability | None
    clipped_nll: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None
    ece: Probability | None
    bins: tuple[CalibrationBin, ...] = ()

    @model_validator(mode="after")
    def _check_population(self) -> Self:
        if sum(b.count for b in self.bins) != self.count:
            raise ValueError("calibration bins must account for the full population")
        if any(
            (value is None) != (self.count == 0)
            for value in (self.brier, self.clipped_nll, self.ece)
        ):
            raise ValueError("calibration metrics are defined exactly when labels are present")
        return self


def fit_calibration(
    scores: Sequence[float],
    labels: Sequence[bool],
    *,
    method: Literal["temperature", "platt"] = "temperature",
    steps: int | None = None,
    learning_rate: float | None = None,
) -> CalibrationFit:
    """Fit the 60-temperature grid or Platt's mean-gradient optimizer on labelled scores."""
    if method not in ("temperature", "platt"):
        raise ValueError("unknown calibration method")
    xs, ys = _checked_pairs(
        scores, labels, score_domain="unit" if method == "temperature" else "real"
    )
    if not xs:
        raise ValueError("cannot fit calibration to empty observations")
    if method == "temperature":
        if steps is not None or learning_rate is not None:
            raise ValueError("steps and learning_rate apply only to Platt scaling")
        logits = tuple(_logit(score) for score in xs)
        best = min(_TEMPERATURE_GRID, key=lambda t: _nll((_sigmoid(x / t) for x in logits), ys))
        return CalibrationFit(method="temperature", temperature=best)

    steps = 2000 if steps is None else steps
    rate = 0.1 if learning_rate is None else _finite_number("learning_rate", learning_rate)
    if type(steps) is not int or steps < 0 or rate <= 0:
        raise ValueError(
            "Platt fitting needs nonnegative integer steps and a positive learning rate"
        )
    slope, intercept = 1.0, 0.0
    for _ in range(steps):
        gradient_slope = gradient_intercept = 0.0
        for score, label in zip(xs, ys, strict=True):
            probability = _sigmoid(_finite_result(slope * score + intercept))
            error = probability - label
            gradient_slope += error * score
            gradient_intercept += error
        slope = _finite_result(slope - rate * (gradient_slope / len(xs)))
        intercept = _finite_result(intercept - rate * (gradient_intercept / len(xs)))
    return CalibrationFit(method="platt", slope=slope, intercept=intercept)


def calibration_metrics(
    probabilities: Sequence[float],
    labels: Sequence[bool],
    *,
    bins: int = 10,
    binning: Literal["equal-width", "equal-mass"] = "equal-width",
) -> CalibrationMetrics:
    """Compute Brier, clipped NLL and ECE with summaries for occupied bins.

    Equal-mass bins are filled in ascending probability order, but all observations with an
    equal probability stay in the same bin.  This makes the result independent of label order
    among ties; consequently a bin can contain more than the nominal equal-mass target.
    """
    checked_probabilities, checked_labels = _checked_pairs(
        probabilities, labels, score_domain="unit"
    )
    if type(bins) is not int or bins <= 0:
        raise ValueError("bins must be a positive integer")
    if binning not in ("equal-width", "equal-mass"):
        raise ValueError("binning must be 'equal-width' or 'equal-mass'")
    if not checked_probabilities:
        return CalibrationMetrics(count=0, brier=None, clipped_nll=None, ece=None)
    grouped = (
        _equal_width_bins(checked_probabilities, checked_labels, bins)
        if binning == "equal-width"
        else _equal_mass_bins(checked_probabilities, checked_labels, bins)
    )
    summaries = tuple(_summarize(group) for group in grouped)
    count = len(checked_probabilities)
    ece = (
        math.fsum(
            summary.count * abs(summary.fraction_positive - summary.mean_probability)
            for summary in summaries
        )
        / count
    )
    brier = (
        sum(
            (probability - float(label)) ** 2
            for probability, label in zip(checked_probabilities, checked_labels, strict=True)
        )
        / count
    )
    return CalibrationMetrics(
        count=count,
        brier=brier,
        clipped_nll=_nll(checked_probabilities, checked_labels),
        ece=ece,
        bins=summaries,
    )


def _checked_pairs(
    scores: Sequence[float], labels: Sequence[bool], *, score_domain: Literal["unit", "real"]
) -> tuple[tuple[float, ...], tuple[bool, ...]]:
    if isinstance(scores, (str, bytes)) or isinstance(labels, (str, bytes)):
        raise TypeError("scores and labels must be sequences, not text")
    checked_scores = tuple(_finite_number("score", score) for score in scores)
    checked_labels = tuple(labels)
    if len(checked_scores) != len(checked_labels):
        raise ValueError("scores and labels must have the same length")
    for score in checked_scores:
        if score_domain == "unit" and not 0.0 <= score <= 1.0:
            raise ValueError("score must be a finite probability in [0, 1]")
    for label in checked_labels:
        if type(label) is not bool:
            raise TypeError("labels must contain bool values")
    return checked_scores, checked_labels


def _finite_number(name: str, value: SupportsFloat) -> float:
    if isinstance(value, (bool, str, bytes)):
        raise TypeError(f"{name} must be a numeric scalar")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"{name} must be a finite numeric scalar") from error
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite numeric scalar")
    return number


def _clip_probability(probability: float) -> float:
    return min(1.0 - _EPSILON, max(_EPSILON, probability))


def _logit(probability: float) -> float:
    clipped = _clip_probability(probability)
    return math.log(clipped / (1.0 - clipped))


def _sigmoid(value: float) -> float:
    if value >= 0.0:
        return 1.0 / (1.0 + math.exp(-value))
    numerator = math.exp(value)
    return numerator / (1.0 + numerator)


def _finite_result(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("calibration arithmetic exceeded binary64 range")
    return value


def _nll(probabilities: Iterable[float], labels: Sequence[bool]) -> float:
    clipped = map(_clip_probability, probabilities)
    return -math.fsum(
        math.log(q) if label else math.log1p(-q) for q, label in zip(clipped, labels, strict=True)
    )


def _equal_width_bins(
    probabilities: tuple[float, ...], labels: tuple[bool, ...], bins: int
) -> tuple[tuple[tuple[float, bool], ...], ...]:
    grouped: dict[int, list[tuple[float, bool]]] = {}
    for probability, label in zip(probabilities, labels, strict=True):
        # Use the reference binary64 multiplication at ordinary bin counts.
        if bins.bit_length() <= 1023:
            index = min(bins - 1, int(probability * bins))
        else:
            numerator, denominator = probability.as_integer_ratio()
            index = min(bins - 1, numerator * bins // denominator)
        grouped.setdefault(index, []).append((probability, label))
    return tuple(tuple(grouped[index]) for index in sorted(grouped))


def _equal_mass_bins(
    probabilities: tuple[float, ...], labels: tuple[bool, ...], bins: int
) -> tuple[tuple[tuple[float, bool], ...], ...]:
    ordered = sorted(zip(probabilities, labels, strict=True), key=lambda pair: pair[0])
    target_size = (len(ordered) + bins - 1) // bins
    groups: list[list[tuple[float, bool]]] = []
    current: list[tuple[float, bool]] = []
    for index, pair in enumerate(ordered):
        current.append(pair)
        is_last_of_value = index + 1 == len(ordered) or ordered[index + 1][0] != pair[0]
        if is_last_of_value and len(current) >= target_size:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return tuple(tuple(group) for group in groups)


def _summarize(group: tuple[tuple[float, bool], ...]) -> CalibrationBin:
    count = len(group)
    return CalibrationBin(
        count=count,
        mean_probability=sum(probability for probability, _ in group) / count,
        fraction_positive=sum(label for _, label in group) / count,
    )
