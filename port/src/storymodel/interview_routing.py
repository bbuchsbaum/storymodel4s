"""Score admitted interview details under each supported choice of target episode."""

from typing import Annotated, Literal, NamedTuple, Self

from pydantic import Field, model_validator

from ._base import Digest, Model, Name, _validate_instance
from .interview import Boundary, prepare_interview
from .interview_induction import (
    EpisodeInduction,
    EpisodePlacement,
    EpisodeReadings,
    _induce_prepared,
)
from .interview_protocol import InterviewProtocol
from .interview_scores import (
    AddressKind,
    AddressWeight,
    Assessment,
    EpisodeScope,
    Facet,
    Nonnegative,
    ScorePolicy,
)
from .interview_scoring import (
    InterviewAssessments,
    InterviewScoreResult,
    UnitDetails,
    _check_addresses,
    _score_bound,
    _unit_details,
)
from .model import Detail
from .rich_account import SupportedAccount, require_text_account
from .serialization import digest


class DetailWeight(Model):
    """Count evidence and optional facet or repetition coding for one admitted occurrence."""

    count_mass: Nonnegative | None
    count_missing_reason: Name | None = None
    facets: Annotated[dict[Facet, Nonnegative], Field(min_length=1)] | None = None
    repetition_of: Name | None = None

    @model_validator(mode="after")
    def checked_axes(self) -> Self:
        if self.count_mass is not None and self.count_missing_reason is not None:
            raise ValueError("only a missing count can carry a missing reason")
        if self.facets is not None and not any(self.facets.values()):
            raise ValueError("supplied facets require positive total weight")
        return self


class InterviewDetailWeights(Model):
    """Separate supplied detail counts from the method used to infer their addresses."""

    schema_version: Literal["storymodel.interview-detail-weights/v1"] = (
        "storymodel.interview-detail-weights/v1"
    )
    detail_account_sha256: Digest
    origin: Name
    details: dict[Name, DetailWeight]
    export_permission: Literal["allowed", "denied"] = "denied"

    @classmethod
    def bind(
        cls,
        detail_account: SupportedAccount,
        *,
        origin: str,
        details: dict[str, DetailWeight],
        export_permission: Literal["allowed", "denied"] = "denied",
    ) -> Self:
        account = require_text_account(detail_account)
        if details.keys() != {d.id for d in account.details}:
            raise ValueError("supply one weight record for each admitted detail")
        return cls(
            detail_account_sha256=digest(account.model_dump(mode="json")),
            origin=origin,
            details=details,
            export_permission=export_permission,
        )

    @classmethod
    def count_admitted(cls, detail_account: SupportedAccount) -> Self:
        """Give every admitted occurrence one count under an explicit counting convention."""
        account = require_text_account(detail_account)
        return cls(
            detail_account_sha256=digest(account.model_dump(mode="json")),
            origin="one count per admitted occurrence/v1",
            details={d.id: DetailWeight(count_mass=1) for d in account.details},
            export_permission=account.export_permission,
        )


class TargetScores(Model):
    """Scorer-ready placements and their score sheet conditional on one target hypothesis."""

    target: int | None
    assessments: InterviewAssessments
    scores: InterviewScoreResult


class InterviewRouting(Model):
    """Retain co-leading episode hypotheses through the detail and phase score outputs."""

    schema_version: Literal["storymodel.interview-routing/v1"] = "storymodel.interview-routing/v1"
    readings_sha256: Digest
    weights_sha256: Digest
    induction: EpisodeInduction
    hypotheses: tuple[TargetScores, ...]


_FACET: dict[str, Facet] = {
    "event": "event",
    "participant": "event",
    "temporal": "time",
    "spatial": "place",
    "perceptual": "perceptual",
    "mental": "thought-emotion",
    "discourse": "other",
    "dialogue": "other",
    "knowledge": "other",
}
_DISCOURSE: dict[str, AddressKind] = {
    "source-monitoring": "metacognitive",
    "evaluation": "evaluation",
    "inference": "inference",
    "association": "association",
    "task-commentary": "task-commentary",
}
_DETAIL_DISCOURSE: dict[str, AddressKind] = {
    "inference": "inference",
    "repair": "conversational-repair",
    "commentary": "editorial",
}
_REPEATED = "episode:repeated"


def _episode(cluster: int, weight: int) -> AddressWeight:
    return AddressWeight(kind="episode", ref=f"episode:{cluster}", weight=weight)


def _weight(kind: AddressKind, weight: int) -> AddressWeight:
    return AddressWeight(kind=kind, weight=weight)


def _addresses(
    p: EpisodePlacement, target: int | None, competitors: tuple[int, ...]
) -> tuple[AddressWeight, ...]:
    # All numbers are relative weights. Keep the residual in an explicit address.
    if p.basis == "ambiguous":
        return (*(_episode(k, 30) for k in p.clusters), _weight("unresolved", 40))
    if p.basis == "unattached":
        return (_episode(p.clusters[0], 45), _weight("unresolved", 55))
    if p.clusters:
        (cluster,) = p.clusters
        if cluster == target:
            if competitors:
                n = len(competitors)
                return (
                    _episode(cluster, 850 * n),
                    *(_episode(k, 45) for k in competitors),
                    _weight("unresolved", 105 * n),
                )
            return (_episode(cluster, 85), _weight("unresolved", 15))
        assert target is not None
        return (_episode(cluster, 80), _episode(target, 12), _weight("unresolved", 8))
    if p.classification == "habitual":
        return (
            _weight("habit-or-routine", 60),
            AddressWeight(kind="episode", ref=_REPEATED, weight=32),
            _weight("unresolved", 8),
        )
    if p.classification == "general-fact":
        return (
            _weight("general-knowledge", 700),
            _weight("autobiographical-fact", 201),
            _weight("unresolved", 99),
        )
    discourse = _DISCOURSE.get(p.classification)
    if discourse is not None:
        return (_weight(discourse, 90), _weight("unresolved", 10))
    return (_weight("unresolved", 1),)


def _repeat_address(antecedent: str) -> tuple[AddressWeight, ...]:
    return (AddressWeight(kind="repetition", ref=antecedent, weight=90), _weight("unresolved", 10))


def _assessment(
    d: Detail,
    w: DetailWeight,
    unit_addresses: tuple[AddressWeight, ...],
    inferred: tuple[AddressWeight, ...] | None = None,
) -> Assessment:
    facets = w.facets
    if facets is None:
        facet = _FACET.get(d.kind)
        if facet is None:
            raise ValueError(f"supply facets for {d.kind} detail {d.id}: subtype is unavailable")
        facets = {facet: 1}
    addresses = unit_addresses
    if w.repetition_of is not None:
        addresses = _repeat_address(w.repetition_of)
    elif inferred is not None:
        addresses = inferred
    elif d.discourse == "repetition":
        # A repetition address must identify its antecedent.
        addresses = (_weight("unresolved", 1),)
    elif d.discourse in _DETAIL_DISCOURSE:
        addresses = (_weight(_DETAIL_DISCOURSE[d.discourse], 90), _weight("unresolved", 10))
    return Assessment(
        detail=d.id,
        count_mass=w.count_mass,
        count_missing_reason=w.count_missing_reason,
        facets=facets,
        addresses=addresses,
    )


class _RoutingInputs(NamedTuple):
    account: SupportedAccount
    induction: EpisodeInduction
    weights: InterviewDetailWeights
    population: tuple[UnitDetails, ...]
    rules: ScorePolicy


def route_interview_details(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    detail_account: SupportedAccount,
    episode_readings: EpisodeReadings,
    detail_weights: InterviewDetailWeights,
    *,
    policy: ScorePolicy | None = None,
    boundary: Boundary = "turn",
) -> InterviewRouting:
    """Induce unit placements and score every detail under each co-leading target."""
    inputs = _routing_inputs(
        protocol,
        raw,
        participant,
        detail_account,
        episode_readings,
        detail_weights,
        policy=policy,
        boundary=boundary,
    )
    return _route_hypotheses(inputs, {}, "interview episode routing/v1")


def _routing_inputs(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    detail_account: SupportedAccount,
    episode_readings: EpisodeReadings,
    detail_weights: InterviewDetailWeights,
    *,
    policy: ScorePolicy | None = None,
    boundary: Boundary = "turn",
) -> _RoutingInputs:
    prepared = prepare_interview(protocol, raw, participant, boundary=boundary)
    induction = _induce_prepared(prepared, episode_readings)
    account = require_text_account(detail_account)
    weights = _validate_instance(InterviewDetailWeights, detail_weights)
    if weights.detail_account_sha256 != digest(account.model_dump(mode="json")):
        raise ValueError("detail weights belong to another account")
    if weights.details.keys() != {d.id for d in account.details}:
        raise ValueError("supply one weight record for each admitted detail")
    population = _unit_details(prepared, account)
    rules = ScorePolicy() if policy is None else _validate_instance(ScorePolicy, policy)
    return _RoutingInputs(account, induction, weights, population, rules)


def _route_hypotheses(
    inputs: _RoutingInputs, inferred: dict[str, tuple[AddressWeight, ...]], origin: str
) -> InterviewRouting:
    account, induction, weights, population, rules = inputs
    scopes: dict[str, EpisodeScope] = {
        f"episode:{c.cluster}": "other-specific" for c in induction.candidates
    }
    if any(p.classification == "habitual" for p in induction.placements):
        scopes[_REPEATED] = "repeated-or-categoric"
    possible = induction.leaders + induction.alternatives
    hypotheses = []
    for target in induction.leaders or (None,):
        episodes = scopes.copy()
        if target is not None:
            episodes[f"episode:{target}"] = "target-specific"
        competitors = tuple(k for k in possible if k != target)
        addresses = {p.unit: _addresses(p, target, competitors) for p in induction.placements}
        assessed = InterviewAssessments(
            interview_sha256=induction.interview_sha256,
            detail_account_sha256=weights.detail_account_sha256,
            origin=origin,
            episodes=episodes,
            assessments=tuple(
                _assessment(d, weights.details[d.id], addresses[d.unit], inferred.get(d.id))
                for d in account.details
            ),
        )
        _check_addresses(account, assessed)
        hypotheses.append(
            TargetScores(
                target=target,
                assessments=assessed,
                scores=_score_bound(assessed, population, rules),
            )
        )
    return InterviewRouting(
        readings_sha256=induction.readings_sha256,
        weights_sha256=digest(weights.model_dump(mode="json")),
        induction=induction,
        hypotheses=tuple(hypotheses),
    )
