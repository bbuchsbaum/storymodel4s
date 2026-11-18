"""Checked protocol overlays for one canonical interview transcript."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .model import Digest, Model, Name, Span


class CustomPhase(Model):
    """A named protocol phase outside the standard interview sequence."""

    label: Name


type Phase = Literal["free-recall", "general-probe", "specific-probe"] | CustomPhase
type SpeakerRole = Literal["participant", "interviewer", "other"]
type ProbeKind = Literal["general", "specific"]


class AudioSpan(Model):
    """A half-open audio interval in milliseconds; zero duration remains observable."""

    start_ms: Annotated[int, Field(ge=0)]
    end_ms: Annotated[int, Field(ge=0)]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.end_ms < self.start_ms:
            raise ValueError("audio end precedes start")
        return self


class Probe(Model):
    """A delivered interviewer prompt with a transcript-wide identity."""

    id: Name
    kind: ProbeKind


class InterviewTurn(Model):
    """A speaker turn anchored to one or more ordered canonical text spans."""

    id: Name
    speaker: Name
    spans: Annotated[tuple[Span, ...], Field(min_length=1)]
    phase: Phase | None = None
    probe: Probe | None = None
    audio: AudioSpan | None = None
    answer_to: Name | None = None

    @model_validator(mode="after")
    def ordered_spans(self) -> Self:
        if any(left.end > right.start for left, right in zip(self.spans, self.spans[1:])):
            raise ValueError("turn spans must be ordered and disjoint")
        return self

    @property
    def start(self) -> int:
        return self.spans[0].start

    @property
    def end(self) -> int:
        return self.spans[-1].end


def _phase_rank(phase: Phase) -> int:
    if phase == "free-recall":
        return 0
    if phase == "general-probe":
        return 1
    if phase == "specific-probe":
        return 2
    return 3


def _probe_phase(probe: Probe) -> Literal["general-probe", "specific-probe"]:
    return "general-probe" if probe.kind == "general" else "specific-probe"


def _walk_contexts(
    turns: tuple[InterviewTurn, ...], speakers: dict[str, SpeakerRole]
) -> dict[str, tuple[Phase, str | None]]:
    """Validate transcript order while deriving the protocol history in one pass."""
    contexts: dict[str, tuple[Phase, str | None]] = {}
    delivered: set[str] = set()
    last_end = last_audio_start = 0
    phase: Phase = "free-recall"
    latest_probe: str | None = None
    for turn in turns:
        if turn.id in contexts:
            raise ValueError(f"duplicate turn id: {turn.id}")
        if turn.speaker not in speakers:
            raise ValueError(f"undeclared speaker: {turn.speaker}")
        if turn.start < last_end:
            raise ValueError("turn bounding spans overlap or interleave")
        last_end = turn.end
        if turn.audio is not None:
            if turn.audio.start_ms < last_audio_start:
                raise ValueError("audio order disagrees with turn order")
            last_audio_start = turn.audio.start_ms
        if turn.answer_to is not None and turn.answer_to not in delivered:
            raise ValueError("answer link must resolve to an earlier delivered probe")
        new_phase = turn.phase
        if turn.probe is not None:
            if speakers[turn.speaker] != "interviewer":
                raise ValueError("probe must be delivered on an interviewer turn")
            if turn.probe.id in delivered:
                raise ValueError(f"duplicate probe id: {turn.probe.id}")
            new_phase = _probe_phase(turn.probe)
            if turn.phase is not None and turn.phase != new_phase:
                raise ValueError("explicit phase disagrees with delivered probe")
            delivered.add(turn.probe.id)
            latest_probe = turn.probe.id
        if new_phase is not None:
            if _phase_rank(new_phase) < _phase_rank(phase):
                raise ValueError("effective phases are not chronological")
            phase = new_phase
        contexts[turn.id] = phase, latest_probe
    return contexts


class InterviewProtocol(Model):
    """A checked turn order and probe history over one canonical transcript."""

    schema_version: Literal["storymodel.interview-protocol/v1"] = "storymodel.interview-protocol/v1"
    key: Name
    raw_sha256: Digest
    speakers: dict[Name, SpeakerRole]
    turns: tuple[InterviewTurn, ...]
    export_permission: Literal["allowed", "denied"] = "denied"

    @model_validator(mode="after")
    def coherent(self) -> Self:
        _walk_contexts(self.turns, self.speakers)
        return self

    def turn_contexts(self) -> dict[str, tuple[Phase, str | None]]:
        """Return each turn's effective phase and latest delivered probe identity."""
        checked = type(self).model_validate(self)
        return _walk_contexts(checked.turns, checked.speakers)
