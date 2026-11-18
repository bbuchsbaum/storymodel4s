"""Infer episode boundaries and rank target hypotheses from evidenced interview responses."""

import re
from collections import defaultdict
from fractions import Fraction
from itertools import groupby
from typing import Annotated, Literal, Self

from pydantic import Field, field_validator

from ._base import Digest, Model, Name, _validate_instance
from ._lexical import lower
from .interview import Boundary, PreparedInterview, prepare_interview
from .interview_protocol import InterviewProtocol
from .local_evidence import Function
from .model import text_support
from .serialization import digest

type Classification = Function | Literal["other-episode", "habitual", "general-fact"]
type Basis = Literal[
    "seed",
    "other-episode-marker",
    "explicit-return",
    "continuity-stay",
    "continuity-return",
    "unattached",
    "ambiguous",
    "non-episodic",
]
type Rate = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]

_HABITUAL = re.compile(
    r"\b(?:always|usually|every (?:year|time|birthday|summer|week)|used to|we'd|"
    r"would (?:always|usually|go|have)|typically|normally|tend to|as a rule)\b"
)
_FACT = re.compile(
    r"\b(?:is (?:a|the) (?:city|capital|kind of|type of)|are (?:usually|generally)|"
    r"everyone knows|as you know|in general)\b"
)
_OTHER = re.compile(
    r"\b(?:the year before|the previous year|last year|another (?:time|birthday|year)|"
    r"a different (?:time|birthday|year)|once when|one time|that other time|"
    r"two years (?:ago|earlier)|years earlier|on a different)\b"
)
_RETURN = re.compile(r"\b(?:anyway|back to|but this time|this birthday|that birthday)\b")


class UnitReading(Model):
    """Supplied discourse coding and proposition features for one participant unit."""

    function: Function
    lemmas: tuple[Name, ...] = ()
    participants: tuple[Name, ...] = ()
    locations: tuple[Name, ...] = ()
    times: tuple[Name, ...] = ()

    @field_validator("lemmas", "participants", "locations", "times")
    @classmethod
    def as_ordered_set(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(sorted(set(values)))


class EpisodeReadings(Model):
    """Bind supplied unit codings, cue and ranking settings to a participant snapshot."""

    schema_version: Literal["storymodel.episode-readings/v1"] = "storymodel.episode-readings/v1"
    interview_sha256: Digest
    origin: Name
    cue: str
    nominated_event: str = ""
    units: dict[Name, UnitReading]
    continuity_threshold: Rate = 0.15
    alternative_margin: Rate = 0.25
    export_permission: Literal["allowed", "denied"] = "denied"

    def check(self, prepared: PreparedInterview) -> None:
        if self.interview_sha256 != digest(prepared.model_dump(mode="json")):
            raise ValueError("episode readings belong to another prepared interview")
        if self.units.keys() != {u.unit for u in prepared.units}:
            raise ValueError("supply one reading per participant unit, including unassessed units")

    @classmethod
    def bind(
        cls,
        prepared: PreparedInterview,
        *,
        origin: str,
        cue: str,
        units: dict[str, UnitReading],
        nominated_event: str = "",
        continuity_threshold: float = 0.15,
        alternative_margin: float = 0.25,
        export_permission: Literal["allowed", "denied"] = "denied",
    ) -> Self:
        prepared = _validate_instance(PreparedInterview, prepared)
        data = cls(
            interview_sha256=digest(prepared.model_dump(mode="json")),
            origin=origin,
            cue=cue,
            units=units,
            nominated_event=nominated_event,
            continuity_threshold=continuity_threshold,
            alternative_margin=alternative_margin,
            export_permission=export_permission,
        )
        data.check(prepared)
        return data


class EpisodePlacement(Model):
    """Ordered candidate cluster IDs and the earlier units witnessing each continuity decision."""

    unit: Name
    classification: Classification
    basis: Basis
    clusters: tuple[int, ...]
    seed_witness: Name | None = None
    digression_witness: Name | None = None


class EpisodeCandidate(Model):
    """A proposed episode with its unambiguous members and raw ranking components."""

    cluster: int
    members: tuple[Name, ...]
    matched_cue_words: tuple[str, ...]
    prominence: float
    cue_fit: float
    anchor_bonus: float
    seed_bonus: float
    score: float


class EpisodeInduction(Model):
    """Ranked hypotheses, with an explicit absence of a unique winner for a tie."""

    schema_version: Literal["storymodel.episode-induction/v1"] = "storymodel.episode-induction/v1"
    interview_sha256: Digest
    readings_sha256: Digest
    placements: tuple[EpisodePlacement, ...]
    candidates: tuple[EpisodeCandidate, ...]
    leaders: tuple[int, ...]
    target: int | None
    alternatives: tuple[int, ...]


def _classify(function: Function, text: str) -> Classification:
    if function in ("episodic-assertion", "summary"):
        if _HABITUAL.search(text):
            return "habitual"
        if _FACT.search(text):
            return "general-fact"
        if _OTHER.search(text):
            return "other-episode"
    return function


class _Cluster:
    """Index shared anchors and lexical candidates among firmly placed members."""

    def __init__(self) -> None:
        self.members: list[str] = []
        self.anchor_owner: dict[tuple[str, str], int] = {}
        self.lemma_owners: dict[str, list[int]] = defaultdict(list)
        self.lemmas: list[set[str]] = []
        self.anchored = False

    @staticmethod
    def anchors(row: UnitReading) -> list[tuple[str, str]]:
        return (
            [("participant", p) for p in row.participants]
            + [("place", p) for p in row.locations]
            + [("time", t) for t in row.times]
        )

    def add(self, unit: str, row: UnitReading) -> None:
        index = len(self.members)
        self.members.append(unit)
        self.lemmas.append(set(row.lemmas))
        for anchor in self.anchors(row):
            self.anchor_owner.setdefault(anchor, index)
        for lemma in row.lemmas:
            self.lemma_owners[lemma].append(index)
        self.anchored |= bool(row.locations or row.times)

    def witness(self, row: UnitReading, threshold: Fraction) -> str | None:
        anchors = [self.anchor_owner[a] for a in self.anchors(row) if a in self.anchor_owner]
        if anchors:
            return self.members[min(anchors)]
        lemmas = set(row.lemmas)
        matches = {i for lemma in lemmas for i in self.lemma_owners.get(lemma, ())}
        for i in sorted(matches):
            earlier = self.lemmas[i]
            if len(lemmas & earlier) * threshold.denominator >= (
                len(lemmas | earlier) * threshold.numerator
            ):
                return self.members[i]
        return None


def induce_episodes(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    readings: EpisodeReadings,
    *,
    boundary: Boundary = "turn",
) -> EpisodeInduction:
    """Replay the interview and infer episode membership from the selected speaker's units."""
    prepared = prepare_interview(protocol, raw, participant, boundary=boundary)
    return _induce_prepared(prepared, readings)


def _induce_prepared(prepared: PreparedInterview, readings: EpisodeReadings) -> EpisodeInduction:
    data = _validate_instance(EpisodeReadings, readings)
    data.check(prepared)
    encoded = prepared.account.documents[0].text.encode("utf-16-le")
    threshold = Fraction(str(data.continuity_threshold))
    current = 0
    groups = [_Cluster()]
    placements = []
    episodic = 0
    for unit in prepared.account.units:
        row = data.units[unit.id]
        text = lower(
            " ".join(
                encoded[2 * s.start : 2 * s.end].decode("utf-16-le")
                for s in text_support(unit.support).spans
            )
        )
        kind = _classify(row.function, text)
        candidates: tuple[int, ...] = ()
        basis: Basis = "non-episodic"
        seed = digression = None
        if kind == "other-episode":
            current = len(groups)
            groups.append(_Cluster())
            basis = "other-episode-marker"
            candidates = (current,)
        elif kind in ("episodic-assertion", "summary"):
            if current == 0:
                basis = "seed"
            elif _RETURN.search(text):
                current = 0
                basis = "explicit-return"
            else:
                seed = groups[0].witness(row, threshold)
                digression = groups[current].witness(row, threshold)
                if seed is not None and digression is not None:
                    basis = "ambiguous"
                elif digression is not None:
                    basis = "continuity-stay"
                elif seed is not None:
                    current = 0
                    basis = "continuity-return"
                else:
                    current = len(groups)
                    groups.append(_Cluster())
                    basis = "unattached"
            candidates = (0, current) if basis == "ambiguous" else (current,)
        if candidates:
            episodic += 1
            if len(candidates) == 1:
                groups[current].add(unit.id, row)
        placements.append(
            EpisodePlacement(
                unit=unit.id,
                classification=kind,
                basis=basis,
                clusters=candidates,
                seed_witness=seed,
                digression_witness=digression,
            )
        )

    cue = lower(data.cue + " " + data.nominated_event)
    tokens = groupby(cue, key=lambda c: c.isalpha() or c.isdecimal() or c == "'")
    cue_words = {word for is_word, chars in tokens if is_word and len(word := "".join(chars)) > 3}
    ranked = []
    for k, group in enumerate(groups):
        if not group.members:
            continue
        prefixes = {lemma[:n] for lemma in group.lemma_owners for n in (4, 5)}
        matched = tuple(sorted(w for w in cue_words if w[:5] in prefixes))
        fit = Fraction(len(matched), len(cue_words)) if cue_words else Fraction(0)
        prominence = Fraction(len(group.members), episodic)
        anchor_bonus = Fraction(1, 5) if group.anchored else Fraction(0)
        seed_bonus = Fraction(3, 20) if k == 0 else Fraction(0)
        score = prominence + fit + anchor_bonus + seed_bonus
        ranked.append(
            (
                score,
                EpisodeCandidate(
                    cluster=k,
                    members=tuple(group.members),
                    matched_cue_words=matched,
                    prominence=float(prominence),
                    cue_fit=float(fit),
                    anchor_bonus=float(anchor_bonus),
                    seed_bonus=float(seed_bonus),
                    score=float(score),
                ),
            )
        )
    ranked.sort(key=lambda pair: (-pair[0], pair[1].cluster))
    leaders = tuple(c.cluster for score, c in ranked if score == ranked[0][0])
    margin = Fraction(str(data.alternative_margin))
    return EpisodeInduction(
        interview_sha256=data.interview_sha256,
        readings_sha256=digest(data.model_dump(mode="json")),
        placements=tuple(placements),
        candidates=tuple(c for _, c in ranked),
        leaders=leaders,
        target=leaders[0] if len(leaders) == 1 else None,
        alternatives=tuple(c.cluster for score, c in ranked if 0 < ranked[0][0] - score < margin),
    )
