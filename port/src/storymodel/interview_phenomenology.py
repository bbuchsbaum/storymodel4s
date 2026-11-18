"""Participant-reported ratings and response-level evidence about remembering."""

import re
from bisect import bisect_left
from collections import Counter
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from ._base import Digest, Model, Name, _validate_instance
from .interview import Boundary, InterviewUnit, PreparedInterview, _utf16_offsets, prepare_interview
from .interview_protocol import InterviewProtocol
from .model import Span, text_support
from .serialization import canonical, digest, strict_json

type SourceKind = Literal[
    "direct-memory",
    "inference",
    "hearsay",
    "photo",
    "diary",
    "family-story",
    "rehearsed",
    "unknown",
]
_ALL_SOURCES: tuple[SourceKind, ...] = (
    "direct-memory",
    "inference",
    "hearsay",
    "photo",
    "diary",
    "family-story",
    "rehearsed",
    "unknown",
)
type RatingKind = Literal["vividness", "reliving", "confidence"]
Finite = Annotated[float, Field(allow_inf_nan=False)]


class RatingCitation(Model):
    """The participant response and exact span containing a transcript-sourced rating."""

    unit: Name
    span: Span


class ReportedRating(Model):
    """A supplied participant report in the original instrument's units."""

    state: Literal["observed"] = "observed"
    value: Finite
    scale: Name
    source: Name
    citation: RatingCitation | None = None
    minimum: Finite | None = None
    maximum: Finite | None = None

    @model_validator(mode="after")
    def in_scale(self) -> Self:
        if (self.minimum is None) != (self.maximum is None):
            raise ValueError("supply both rating scale bounds or neither")
        if self.minimum is not None and self.maximum is not None:
            if self.minimum >= self.maximum or not self.minimum <= self.value <= self.maximum:
                raise ValueError("rating must lie within a nonempty ordered scale")
        return self


class UnavailableRating(Model):
    """How the instrument recorded a missing or inapplicable rating."""

    state: Literal["missing", "ineligible"]
    reason: Name
    source: Name
    citation: RatingCitation | None = None


type Rating = Annotated[ReportedRating | UnavailableRating, Field(discriminator="state")]


class SourceCue(Model):
    """A source attribution or lexical match with its canonical text occurrence."""

    kind: SourceKind
    span: Span


class UnitCues(Model):
    """For each strand, null is unchecked and an empty tuple is a checked absence."""

    first_person: tuple[Span, ...] | None = None
    sources: tuple[SourceCue, ...] | None = None


class ExperientialReadings(Model):
    """Independent cue observations and explicit ratings for one prepared participant interview."""

    schema_version: Literal["storymodel.interview-experiential-readings/v1"] = (
        "storymodel.interview-experiential-readings/v1"
    )
    interview_sha256: Digest
    method: Literal["supplied", "english-cues/v1"] = "supplied"
    origin: Name
    source_kinds: tuple[SourceKind, ...] = _ALL_SOURCES
    units: dict[Name, UnitCues]
    ratings: dict[RatingKind, Rating]
    export_permission: Literal["allowed", "denied"] = "denied"

    @model_validator(mode="after")
    def checked_sources(self) -> Self:
        scope = set(self.source_kinds)
        if len(scope) != len(self.source_kinds) or not scope:
            raise ValueError("source vocabulary must be nonempty and unique")
        if any(cue.kind not in scope for unit in self.units.values() for cue in unit.sources or ()):
            raise ValueError("source cue is outside the declared vocabulary")
        if self.method == "english-cues/v1" and scope != _SOURCES.keys():
            raise ValueError("source vocabulary differs from the declared scan")
        return self

    @classmethod
    def bind(
        cls,
        prepared: PreparedInterview,
        *,
        origin: str,
        units: dict[str, UnitCues],
        source_kinds: tuple[SourceKind, ...] = _ALL_SOURCES,
        ratings: dict[RatingKind, Rating] | None = None,
        export_permission: Literal["allowed", "denied"] = "denied",
    ) -> "ExperientialReadings":
        """Bind supplied unit coding and form-item reports to this exact participant snapshot."""
        checked = _validate_instance(PreparedInterview, prepared)
        record = cls(
            interview_sha256=digest(checked.model_dump(mode="json")),
            origin=origin,
            units=units,
            source_kinds=source_kinds,
            ratings={} if ratings is None else ratings,
            export_permission=export_permission,
        )
        _check_support(checked, record)
        return record


class CueRate(Model):
    """Occurrence-positive, observed and eligible response counts behind one rate."""

    eligible: int
    observed: int
    positive: int
    rate: float | None


class ResponseEvidence(Model):
    """One selected response and the two cue strands supplied for it."""

    owner: InterviewUnit
    cues: UnitCues


class InterviewExperienceProfile(Model):
    """Separate ratings, first-person cues and monitoring cues on their observed populations."""

    schema_version: Literal["storymodel.interview-experience-profile/v1"] = (
        "storymodel.interview-experience-profile/v1"
    )
    participant: Name
    interview_sha256: Digest
    readings_sha256: Digest
    origin: Name
    method: Literal["supplied", "english-cues/v1"]
    ratings: dict[RatingKind, Rating]
    source_kinds: tuple[SourceKind, ...]
    units: tuple[ResponseEvidence, ...]
    first_person: CueRate
    source_monitoring: CueRate
    source_unit_counts: dict[SourceKind, int]


def _check_support(prepared: PreparedInterview, data: ExperientialReadings) -> None:
    by_unit = {u.id: text_support(u.support) for u in prepared.account.units}
    if unknown := data.units.keys() - by_unit.keys():
        raise ValueError(f"cue reading refers to an unselected response: {min(unknown)}")
    boundaries = set(_utf16_offsets(prepared.account.documents[0].text))

    def validate_span(key: str, span: Span) -> None:
        if key not in by_unit:
            raise ValueError("citation refers to an unselected response")
        if span.start not in boundaries or span.end not in boundaries:
            raise ValueError("evidence span splits a UTF-16 scalar or exceeds the transcript")
        if not any(p.start <= span.start and span.end <= p.end for p in by_unit[key].spans):
            raise ValueError("evidence must be supported by its own participant response")

    for key, reading in data.units.items():
        for span in reading.first_person or ():
            validate_span(key, span)
        for source in reading.sources or ():
            validate_span(key, source.span)
    for rating in data.ratings.values():
        if rating.citation is not None:
            validate_span(rating.citation.unit, rating.citation.span)


def _pattern(body: str) -> re.Pattern[str]:
    # Match English literals without folding non-ASCII letters onto them.
    return re.compile(r"\b(?ai:" + body + r")\b")


_FIRST = _pattern(r"i\s+(?:remember|can\s+(?:still|see|hear)|saw|heard|felt)")
_SOURCES: dict[SourceKind, re.Pattern[str]] = {
    "direct-memory": _pattern(r"i\s+remember"),
    "photo": _pattern(r"photo|picture|video"),
    "hearsay": _pattern(
        r"my\s+(?:mother|mom|father|dad|sister|brother)\s+(?:told|says|said)|i\s+was\s+told|they\s+told\s+me"
    ),
}


def _scan(prepared: PreparedInterview) -> dict[str, UnitCues]:
    text = prepared.account.documents[0].text
    offsets = _utf16_offsets(text)
    rows = {}
    for unit in prepared.account.units:
        first: list[Span] = []
        sources: list[SourceCue] = []
        for part in text_support(unit.support).spans:
            start, end = bisect_left(offsets, part.start), bisect_left(offsets, part.end)

            # Give the word-boundary assertion one scalar of right context. A
            # speaker change in the middle of a token must not create a match.
            def occurrences(pattern: re.Pattern[str]) -> list[Span]:
                return [
                    Span(start=offsets[m.start()], end=offsets[m.end()])
                    for m in pattern.finditer(text, start, min(len(text), end + 1))
                    if m.end() <= end
                ]

            first.extend(occurrences(_FIRST))
            for kind, pattern in _SOURCES.items():
                sources.extend(SourceCue(kind=kind, span=span) for span in occurrences(pattern))
        sources.sort(key=lambda s: (s.span.start, s.span.end, s.kind))
        rows[unit.id] = UnitCues(first_person=tuple(first), sources=tuple(sources))
    return rows


def scan_interview_cues(
    protocol: InterviewProtocol, raw: bytes, participant: str, *, boundary: Boundary = "turn"
) -> ExperientialReadings:
    """Locate all matches of the English interview cue lexicon on selected response units."""
    prepared = prepare_interview(protocol, raw, participant, boundary=boundary)
    return ExperientialReadings(
        interview_sha256=digest(prepared.model_dump(mode="json")),
        origin="storymodel English interview cue scan",
        method="english-cues/v1",
        source_kinds=tuple(_SOURCES),
        units=_scan(prepared),
        ratings={},
        export_permission=prepared.account.export_permission,
    )


def profile_interview_experience(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    readings: ExperientialReadings,
    *,
    boundary: Boundary = "turn",
) -> InterviewExperienceProfile:
    """Compute both rates from response-level observations and retain supplied ratings verbatim."""
    prepared = prepare_interview(protocol, raw, participant, boundary=boundary)
    data = _validate_instance(ExperientialReadings, readings)
    if data.interview_sha256 != digest(prepared.model_dump(mode="json")):
        raise ValueError(
            "experiential readings refer to a different interview, participant or boundary"
        )
    if data.method == "english-cues/v1":
        if data.units != _scan(prepared):
            raise ValueError("lexical cue observations differ from the declared scan")
    _check_support(prepared, data)
    units = tuple(
        ResponseEvidence(owner=u, cues=data.units.get(u.unit, UnitCues())) for u in prepared.units
    )
    counts: Counter[SourceKind] = Counter()
    first_known = first_positive = source_known = source_positive = 0
    for response in units:
        cues = response.cues
        if cues.first_person is not None:
            first_known += 1
            first_positive += bool(cues.first_person)
        if cues.sources is not None:
            source_known += 1
            source_positive += bool(cues.sources)
            counts.update({s.kind for s in cues.sources})

    def rate(observed: int, positive: int) -> CueRate:
        return CueRate(
            eligible=len(units),
            observed=observed,
            positive=positive,
            rate=positive / observed if observed else None,
        )

    return InterviewExperienceProfile(
        participant=prepared.participant,
        interview_sha256=data.interview_sha256,
        readings_sha256=digest(data.model_dump(mode="json")),
        origin=data.origin,
        method=data.method,
        source_kinds=data.source_kinds,
        ratings=data.ratings,
        units=units,
        first_person=rate(first_known, first_positive),
        source_monitoring=rate(source_known, source_positive),
        source_unit_counts=dict(counts),
    )


def verify_interview_experience(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    readings: ExperientialReadings,
    result: InterviewExperienceProfile | bytes | str,
    *,
    boundary: Boundary = "turn",
) -> InterviewExperienceProfile:
    """Replay both the original participant selection and the supplied or scanned observations."""
    saved = (
        _validate_instance(InterviewExperienceProfile, result).model_dump(mode="json")
        if isinstance(result, InterviewExperienceProfile)
        else strict_json(result)
    )
    expected = profile_interview_experience(protocol, raw, participant, readings, boundary=boundary)
    if canonical(saved) != canonical(expected.model_dump(mode="json")):
        raise ValueError("saved interview experience differs from replay")
    return expected
