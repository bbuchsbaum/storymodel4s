"""Score changes at evidenced sentence gaps and audit which measured variables contributed."""

from fractions import Fraction
from typing import Annotated, Literal, Self

from pydantic import Field, FiniteFloat, field_validator, model_validator

from ._base import Digest, Identified, Model, Name, _validate_instance
from .feature_lineage import DependencyIndex, FeatureLineageRequest, _compute_lineage
from .feature_reduction import _represent
from .model import Span
from .rich_account import SupportedAccount
from .serialization import digest
from .surface_windows import MeasuredWindowSpec, SurfaceWindow, SurfaceWindowSpec, surface_windows


class CustomSignal(Model):
    """Name a study-defined boundary signal in its own namespace."""

    namespace: Name
    label: Name


type Signal = (
    Literal[
        "semantic",
        "proposition",
        "entities",
        "location",
        "context",
        "world-time",
        "goals",
        "sensory",
        "affect",
        "imageability",
        "discourse-cue",
        "model-vote",
    ]
    | CustomSignal
)
type _Level = Annotated[int, Field(ge=0)]


class SentenceChange(Model):
    """Use the absolute difference between consecutive width-one sentence measurements."""

    signal: Signal
    recipe: SurfaceWindowSpec | MeasuredWindowSpec

    @model_validator(mode="after")
    def sentence_basis(self) -> Self:
        if self.recipe.basis != "sentences" or self.recipe.width != 1 or self.recipe.step != 1:
            raise ValueError("sentence change requires width one, step one and the sentence basis")
        return self


class GapObservation(Model):
    """An externally supplied reading tied to the two exact sentence occurrences."""

    left: Span
    right: Span
    value: FiniteFloat | None
    missing_reason: Name | None = None

    @model_validator(mode="after")
    def check_reading(self) -> Self:
        if (self.value is None) != (self.missing_reason is not None):
            raise ValueError("a gap observation requires either a finite value or a missing reason")
        return self


class SuppliedSignal(Identified):
    """A producer's gap observations and declared upstream scientific features."""

    namespace = "boundary-signal/v1"
    document: Name
    signal: Signal
    receipt_sha256: Digest
    inputs: tuple[Name, ...] = ()
    observations: tuple[GapObservation, ...]

    @field_validator("inputs")
    @classmethod
    def order_inputs(cls, inputs: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(sorted(set(inputs)))

    @field_validator("observations")
    @classmethod
    def order_observations(cls, rows: tuple[GapObservation, ...]) -> tuple[GapObservation, ...]:
        if len({(r.left, r.right) for r in rows}) != len(rows):
            raise ValueError("duplicate supplied gap observations")
        return tuple(
            sorted(rows, key=lambda r: (r.left.start, r.left.end, r.right.start, r.right.end))
        )


class SignalWeight(Model):
    """A signed coefficient for an observed signal at one hierarchy level."""

    signal: Signal
    weight: FiniteFloat


class BoundaryLevel(Model):
    """The linear scoring rule for one hierarchy level."""

    level: _Level
    weights: tuple[SignalWeight, ...]


class BoundaryRequest(Model):
    """Boundary channels, level-specific weights, and the variables to withhold or audit."""

    schema_version: Literal["storymodel.boundary-request/v1"] = "storymodel.boundary-request/v1"
    document: Name
    stage: Name
    channels: tuple[SentenceChange | SuppliedSignal, ...]
    levels: tuple[BoundaryLevel, ...]
    reference_features: FeatureLineageRequest = FeatureLineageRequest(specs=())
    withheld: tuple[Name, ...] = ()
    analysis: tuple[Name, ...] = ()

    @model_validator(mode="after")
    def unique_rules(self) -> Self:
        signals = {c.signal for c in self.channels}
        if len(signals) != len(self.channels) or len({r.level for r in self.levels}) != len(
            self.levels
        ):
            raise ValueError("duplicate boundary signal or level")
        for level in self.levels:
            keys = {w.signal for w in level.weights}
            if len(keys) != len(level.weights) or not keys <= signals:
                raise ValueError("a level must name distinct declared signals")
        return self


class SignalBinding(Model):
    """The scientific source of a channel and the withheld variables that block it."""

    signal: Signal
    source: Name
    withheld_by: tuple[Name, ...]


class SignalReading(Model):
    """The observed change or supplied value, including explicit missing outcomes."""

    signal: Signal
    value: FiniteFloat | None
    status: Literal["observed", "missing", "unrepresentable"]
    reason: str | None = None


class Contribution(Model):
    """A term actually used in the raw score, with its source and signed coefficient."""

    signal: Signal
    source: Name
    weight: FiniteFloat


class FeatureOverlap(Model):
    """An analysis feature and the scientific inputs it shares with a contributing source."""

    analysis: Name
    source: Name
    shared: tuple[Name, ...]


class BoundaryScore(Model):
    """A level-specific raw score and a record of its actual feature use."""

    level: _Level
    status: Literal["observed", "no-contributing-signal", "unrepresentable"]
    raw_score: FiniteFloat | None
    contributors: tuple[Contribution, ...]
    overlaps: tuple[FeatureOverlap, ...]


class BoundaryGap(Model):
    """An ordered adjacent sentence pair with its readings and level scores."""

    left: Span
    right: Span
    readings: tuple[SignalReading, ...]
    scores: tuple[BoundaryScore, ...]


class BoundaryResult(Model):
    """Account- and request-bound boundary evidence, scores and circularity findings."""

    schema_version: Literal["storymodel.boundary-scores/v1"] = "storymodel.boundary-scores/v1"
    account_sha256: Digest
    request_sha256: Digest
    document: Name
    stage: Name
    bindings: tuple[SignalBinding, ...]
    gaps: tuple[BoundaryGap, ...]


def _score_level(
    level: BoundaryLevel,
    values: dict[Signal, Fraction],
    enabled: set[Signal],
    sources: dict[Signal, str],
    overlaps_by_source: dict[str, tuple[FeatureOverlap, ...]],
) -> BoundaryScore:
    total = Fraction()
    contributions = []
    for w in level.weights:
        if w.signal in enabled and w.signal in values and w.weight:
            total += values[w.signal] * Fraction(w.weight)
            contributions.append(
                Contribution(signal=w.signal, source=sources[w.signal], weight=w.weight)
            )
    outcome: Literal["observed", "unrepresentable", "no-contributing-signal"]
    if contributions:
        outcome, raw = _represent(total)
    else:
        outcome, raw = "no-contributing-signal", None
    matches = (
        tuple(
            m for key in sorted({c.source for c in contributions}) for m in overlaps_by_source[key]
        )
        if outcome == "observed"
        else ()
    )
    return BoundaryScore(
        level=level.level,
        status=outcome,
        raw_score=raw,
        contributors=tuple(contributions),
        overlaps=matches,
    )


def boundary_scores(account: SupportedAccount, request: BoundaryRequest) -> BoundaryResult:
    """Score actual sentence gaps using observed, enabled signals and report scientific overlap."""
    return _score_sentences(account, request)[0]


def _score_sentences(
    account: SupportedAccount, request: BoundaryRequest
) -> tuple[BoundaryResult, tuple[Span, ...]]:
    """Retain the scored sentence axis, including the singleton with no adjacent gap."""
    request = _validate_instance(BoundaryRequest, request)
    changes = tuple(c for c in request.channels if isinstance(c, SentenceChange))
    for c in request.channels:
        doc = (
            c.document
            if isinstance(c, SuppliedSignal)
            else c.recipe.track.document
            if isinstance(c.recipe, MeasuredWindowSpec)
            else c.recipe.document
        )
        if doc != request.document:
            raise ValueError("boundary channels must refer to the selected document")
    specs = (*request.reference_features.specs, *(c.recipe for c in changes))
    windows: dict[str, tuple[SurfaceWindow, ...]] = {}
    lineage = _compute_lineage(account, FeatureLineageRequest(specs=specs), windows=windows)
    change_outputs = dict(
        zip(
            (c.signal for c in changes),
            lineage.outputs[len(request.reference_features.specs) :],
            strict=True,
        )
    )
    if changes:
        axis = windows[change_outputs[changes[0].signal].recipe]
    else:
        axis = surface_windows(
            account, SurfaceWindowSpec(document=request.document, basis="sentences", width=1)
        ).windows
    sentences = tuple(row.support for row in axis)
    pairs = list(zip(sentences, sentences[1:]))
    valid_pairs = set(pairs)

    # Restrict ancestry to scientific variables. Document, recipe, target, implementation
    # and transport receipt nodes can be shared by independent measurements.
    scientific_keys = {
        n.key
        for n in lineage.nodes
        if n.kind in {"measure", "supplied-track", "token-readings", "measurement"}
    }
    parents = {
        n.key: tuple(k for k in n.inputs if k in scientific_keys)
        for n in lineage.nodes
        if n.key in scientific_keys
    }
    supplied: dict[Signal, dict[tuple[Span, Span], GapObservation]] = {}
    sources: dict[Signal, str] = {}
    for channel in request.channels:
        if isinstance(channel, SuppliedSignal):
            observations = {(r.left, r.right): r for r in channel.observations}
            if not observations.keys() <= valid_pairs:
                raise ValueError("supplied readings require distinct adjacent sentence gaps")
            parents[channel.id] = channel.inputs
            supplied[channel.signal] = observations
            sources[channel.signal] = channel.id
        else:
            sources[channel.signal] = change_outputs[channel.signal].measurement
    graph = DependencyIndex(parents)
    closures = {
        key: graph.ancestors(key) | {key}
        for key in {*sources.values(), *request.withheld, *request.analysis}
    }
    bindings = tuple(
        SignalBinding(
            signal=sig,
            source=source,
            withheld_by=tuple(
                sorted(k for k in set(request.withheld) if closures[k] & closures[source])
            ),
        )
        for sig, source in sources.items()
    )
    enabled = {b.signal for b in bindings if not b.withheld_by}
    overlaps_by_source = {
        source: tuple(
            FeatureOverlap(analysis=k, source=source, shared=tuple(sorted(common)))
            for k in sorted(set(request.analysis))
            if (common := closures[k] & closures[source])
        )
        for source in {sources[s] for s in enabled}
    }
    gaps = []
    for i, pair in enumerate(pairs):
        values: dict[Signal, Fraction] = {}
        readings = []
        for channel in request.channels:
            sig = channel.signal
            value: Fraction | None = None
            reason: str | None = None
            if isinstance(channel, SentenceChange):
                rows = windows[change_outputs[sig].recipe]
                left_row, right_row = rows[i], rows[i + 1]
                if left_row.value is not None and right_row.value is not None:
                    value = abs(Fraction(right_row.value) - Fraction(left_row.value))
                else:
                    reason = f"left={left_row.status},right={right_row.status}"
            else:
                observation = supplied[sig].get(pair)
                if observation is not None and observation.value is not None:
                    value = Fraction(observation.value)
                else:
                    reason = observation.missing_reason if observation else "unsupplied"
            if value is None:
                readings.append(
                    SignalReading(signal=sig, status="missing", value=None, reason=reason)
                )
            else:
                values[sig] = value
                status, shown = _represent(value)
                readings.append(SignalReading(signal=sig, status=status, value=shown))
        scores = tuple(
            _score_level(level, values, enabled, sources, overlaps_by_source)
            for level in request.levels
        )
        gaps.append(
            BoundaryGap(left=pair[0], right=pair[1], readings=tuple(readings), scores=scores)
        )
    return BoundaryResult(
        account_sha256=lineage.account_sha256,
        request_sha256=digest(request.model_dump(mode="json")),
        document=request.document,
        stage=request.stage,
        bindings=bindings,
        gaps=tuple(gaps),
    ), sentences


def verify_boundary_scores(
    account: SupportedAccount, request: BoundaryRequest, result: BoundaryResult
) -> None:
    """Replay a saved score and feature-use audit against the original inputs."""
    supplied = _validate_instance(BoundaryResult, result)
    if boundary_scores(account, request) != supplied:
        raise ValueError("boundary scores differ from the replayed account and specification")
