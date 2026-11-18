"""Detect repeated detail occurrences in earlier, episode-compatible interview responses."""

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from itertools import groupby
from operator import attrgetter
from typing import Annotated, Literal, Self

from pydantic import Field

from ._base import Digest, Model, Name, _validate_instance
from .interview import Boundary, PreparedInterview
from .interview_induction import EpisodeReadings
from .interview_protocol import InterviewProtocol
from .interview_routing import (
    InterviewDetailWeights,
    InterviewRouting,
    _repeat_address,
    _route_hypotheses,
    _routing_inputs,
)
from .interview_scores import AddressWeight, ScorePolicy
from .interview_scoring import _unit_details
from .model import Detail, Support, text_support
from .rich_account import SupportedAccount, require_text_account
from .serialization import digest


class RepetitionReadings(Model):
    """Optional unit predicates and semantic fact codes bound to the admitted occurrences."""

    schema_version: Literal["storymodel.repetition-readings/v1"] = (
        "storymodel.repetition-readings/v1"
    )
    interview_sha256: Digest
    detail_account_sha256: Digest
    origin: Name
    predicates: dict[Name, Name]
    fact_keys: dict[Name, Name]
    lemma_threshold: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] = 0.6
    export_permission: Literal["allowed", "denied"] = "denied"

    @classmethod
    def bind(
        cls,
        prepared: PreparedInterview,
        account: SupportedAccount,
        *,
        origin: str,
        predicates: dict[str, str] | None = None,
        fact_keys: dict[str, str] | None = None,
        lemma_threshold: float = 0.6,
        export_permission: Literal["allowed", "denied"] = "denied",
    ) -> Self:
        prepared = _validate_instance(PreparedInterview, prepared)
        account = require_text_account(account)
        _unit_details(prepared, account)
        result = cls(
            interview_sha256=digest(prepared.model_dump(mode="json")),
            detail_account_sha256=digest(account.model_dump(mode="json")),
            origin=origin,
            predicates={} if predicates is None else predicates,
            fact_keys={} if fact_keys is None else fact_keys,
            lemma_threshold=lemma_threshold,
            export_permission=export_permission,
        )
        result._check_ids(account)
        return result

    def _check_ids(self, account: SupportedAccount) -> None:
        if self.predicates.keys() - {u.id for u in account.units}:
            raise ValueError("repetition predicate names a foreign unit")
        if self.fact_keys.keys() - {d.id for d in account.details}:
            raise ValueError("repetition fact code names a foreign detail")


type Basis = Literal[
    "supplied-link", "coded-fact", "shared-situation", "verbatim-response", "surface-only"
]
type Status = Literal[
    "supplied", "linked", "ambiguous", "possible", "no-match", "unassessed", "ineligible"
]


class RepetitionDecision(Model):
    """Direct antecedent candidates and the lexical evidence from their earlier unit."""

    detail: Name
    status: Status
    basis: Basis | None = None
    antecedents: tuple[Name, ...] = ()
    shared_lemmas: int | None = None
    union_lemmas: int | None = None


class InterviewRepetitionRouting(Model):
    """The detection receipts and their conditional effect on ordinary interview score sheets."""

    schema_version: Literal["storymodel.interview-repetition-routing/v1"] = (
        "storymodel.interview-repetition-routing/v1"
    )
    repetition_readings_sha256: Digest
    decisions: tuple[RepetitionDecision, ...]
    routing: InterviewRouting


@dataclass
class _Occurrence:
    detail: Detail
    unit: str
    unit_text: tuple[str, ...]
    relative_spans: tuple[tuple[int, int], ...]
    context: tuple[object, ...]


def route_interview_repetitions(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    detail_account: SupportedAccount,
    episode_readings: EpisodeReadings,
    detail_weights: InterviewDetailWeights,
    repetition_readings: RepetitionReadings,
    *,
    policy: ScorePolicy | None = None,
    boundary: Boundary = "turn",
) -> InterviewRepetitionRouting:
    """Search earlier responses for detail matches, then score all target hypotheses."""
    readings = _validate_instance(EpisodeReadings, episode_readings)
    inputs = _routing_inputs(
        protocol,
        raw,
        participant,
        detail_account,
        readings,
        detail_weights,
        policy=policy,
        boundary=boundary,
    )
    account, induction, weights, _, _ = inputs
    evidence = _validate_instance(RepetitionReadings, repetition_readings)
    if (
        evidence.interview_sha256 != induction.interview_sha256
        or evidence.detail_account_sha256 != weights.detail_account_sha256
    ):
        raise ValueError("repetition readings belong to another interview or detail account")
    evidence._check_ids(account)
    situations = {s.id: s for s in account._situations()}
    details = {d.id: d for d in account.details}
    encoded = account.documents[0].text.encode("utf-16-le")

    def slices(support: Support) -> tuple[str, ...]:
        return tuple(encoded[s.start * 2 : s.end * 2].decode("utf-16-le") for s in support.spans)

    units = {u.id: text_support(u.support) for u in account.units}
    lemmas = {k: set(row.lemmas) for k, row in readings.units.items()}
    threshold = Fraction(str(evidence.lemma_threshold))
    occurrences: dict[tuple[object, ...], list[_Occurrence]] = defaultdict(list)
    inferred: dict[str, tuple[AddressWeight, ...]] = {}
    decisions = []
    for p, unit in zip(induction.placements, inputs.population, strict=True):
        span = units[p.unit]
        unit_text = slices(span)
        # Install a response only after processing all its details. A sibling detail
        # in the same utterance cannot serve as evidence of an earlier telling.
        pending = []
        row = readings.units[p.unit]
        context = (
            row.participants,
            row.locations,
            row.times,
            unit.owner.phase,
            unit.owner.preceding_probe,
            unit.owner.answer_to,
        )
        for key in sorted(unit.details, key=lambda k: (details[k].support.spans[0].start, k)):
            d = details[key]
            manual = weights.details[key].repetition_of
            default = (
                RepetitionDecision(
                    detail=key, status="supplied", basis="supplied-link", antecedents=(manual,)
                )
                if manual
                else None
            )
            if d.discourse not in ("content", "repetition") or not p.clusters:
                decisions.append(default or RepetitionDecision(detail=key, status="ineligible"))
                continue
            situation = situations[d.event] if d.event else None
            predicate = situation.predicate if situation else evidence.predicates.get(p.unit)
            if len(p.clusters) != 1 or not predicate or not lemmas[p.unit]:
                decisions.append(default or RepetitionDecision(detail=key, status="unassessed"))
                continue
            code = evidence.fact_keys.get(key)
            surface = (d.content, slices(d.support))
            signature = ("code", code) if code is not None else ("surface", surface)
            bucket = (p.classification, p.clusters[0], predicate, d.kind, d.event, signature)
            offsets = tuple(
                (s.start - span.spans[0].start, s.end - span.spans[0].start)
                for s in d.support.spans
            )
            current = _Occurrence(d, p.unit, unit_text, offsets, context)
            if default is None:
                default = _find(
                    current,
                    occurrences.get(bucket, []),
                    lemmas,
                    threshold,
                    coded=code is not None,
                    shared_situation=situation is not None,
                )
                if default.status == "linked":
                    inferred[key] = _repeat_address(default.antecedents[0])
                elif default.status == "ambiguous":
                    inferred[key] = (AddressWeight(kind="unresolved", weight=1),)
            decisions.append(default)
            pending.append((bucket, current))
        for bucket, occurrence in pending:
            occurrences[bucket].append(occurrence)
    return InterviewRepetitionRouting(
        repetition_readings_sha256=digest(evidence.model_dump(mode="json")),
        decisions=tuple(decisions),
        routing=_route_hypotheses(inputs, inferred, "interview repetition routing/v1"),
    )


def _find(
    current: _Occurrence,
    earlier: list[_Occurrence],
    lemmas: dict[str, set[str]],
    threshold: Fraction,
    *,
    coded: bool,
    shared_situation: bool,
) -> RepetitionDecision:
    # Prefer supported links over surface-only proposals. Within a level use the
    # most recent matching response; preserve all indistinguishable occurrences there.
    possible: RepetitionDecision | None = None
    left = lemmas[current.unit]
    for previous_unit, group in groupby(reversed(earlier), key=attrgetter("unit")):
        right = lemmas[previous_unit]
        shared, union = len(left & right), len(left | right)
        if not shared or shared * threshold.denominator < union * threshold.numerator:
            continue
        strong: list[str] = []
        weak: list[str] = []
        basis: Basis = "surface-only"
        for previous in group:
            if coded:
                basis = "coded-fact"
            elif shared_situation:
                basis = "shared-situation"
            elif (
                current.unit_text == previous.unit_text
                and current.relative_spans == previous.relative_spans
                and current.context == previous.context
            ):
                basis = "verbatim-response"
            else:
                weak.append(previous.detail.id)
                continue
            strong.append(previous.detail.id)
        if strong:
            return RepetitionDecision(
                detail=current.detail.id,
                status="linked" if len(strong) == 1 else "ambiguous",
                basis=basis,
                antecedents=tuple(reversed(strong)),
                shared_lemmas=shared,
                union_lemmas=union,
            )
        if possible is None and weak:
            possible = RepetitionDecision(
                detail=current.detail.id,
                status="possible",
                basis="surface-only",
                antecedents=tuple(reversed(weak)),
                shared_lemmas=shared,
                union_lemmas=union,
            )
    return possible or RepetitionDecision(detail=current.detail.id, status="no-match")
