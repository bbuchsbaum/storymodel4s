"""Build participant recall units in the original interview transcript coordinates."""

import hashlib
from bisect import bisect_left, bisect_right
from typing import Literal, NamedTuple

from ._base import Digest, Model, Name, _validate_instance
from .accounts import make_account
from .interview_protocol import InterviewProtocol, InterviewTurn, Phase, _walk_contexts
from .model import Account, Document, Recipe, Span, Support, Unit
from .recall_intake import RECIPE, _clause_spans, story_source_canonicalize
from .serialization import canonical, digest, strict_json

type Boundary = Literal["turn", "transcript"]
type Exclusion = Literal[
    "interviewer", "other", "other-participant", "unattributed", "cross-turn", "partial-turn"
]


class InterviewUnit(Model):
    """Resolve an account unit to its protocol turn, phase and most recent probe."""

    unit: Name
    turn: Name
    phase: Phase
    preceding_probe: Name | None
    answer_to: Name | None


class ExcludedUtterance(Model):
    """An uncredited occurrence with recoverable transcript coordinates and attribution."""

    support: Span
    turns: tuple[Name, ...]
    reason: Exclusion


class TurnTiming(Model):
    """Union of the selected speaker's timed turn intervals on the interview audio clock."""

    turns: int
    timed_turns: int
    observed_ms: int | None
    total_ms: int | None


class PreparedInterview(Model):
    """A recall account for one speaker plus the evidence needed to audit its boundaries."""

    schema_version: Literal["storymodel.interview-intake/v1"] = "storymodel.interview-intake/v1"
    participant: Name
    boundary: Boundary
    protocol_sha256: Digest
    raw_sha256: Digest
    account: Account
    units: tuple[InterviewUnit, ...]
    excluded: tuple[ExcludedUtterance, ...]
    timing: TurnTiming


class _Region(NamedTuple):
    start: int
    end: int
    turn: InterviewTurn | None


def _utf16_offsets(text: str) -> list[int]:
    offsets = [0]
    for char in text:
        offsets.append(offsets[-1] + (2 if ord(char) > 0xFFFF else 1))
    return offsets


def _regions(protocol: InterviewProtocol, offsets: list[int]) -> list[_Region]:
    # Keep outer bounds separate from authorship. A hole in a turn belongs to nobody.
    regions: list[_Region] = []
    last = 0
    for turn in protocol.turns:
        for span in turn.spans:
            start = bisect_left(offsets, span.start)
            end = bisect_left(offsets, span.end)
            if end == len(offsets) or offsets[start] != span.start or offsets[end] != span.end:
                raise ValueError("turn support exceeds canonical text or splits a UTF-16 scalar")
            if start > last:
                regions.append(_Region(last, start, None))
            if regions and regions[-1].turn is turn:
                regions[-1] = _Region(regions[-1].start, end, turn)
            else:
                regions.append(_Region(start, end, turn))
            last = end
    if last < len(offsets) - 1:
        regions.append(_Region(last, len(offsets) - 1, None))
    return regions


def _turn_timing(turns: list[InterviewTurn]) -> TurnTiming:
    intervals = [t.audio for t in turns if t.audio is not None]
    elapsed = end = 0
    for interval in intervals:  # protocol checks order across missing intervals
        elapsed += max(0, interval.end_ms - max(end, interval.start_ms))
        end = max(end, interval.end_ms)
    known = elapsed if intervals else None
    return TurnTiming(
        turns=len(turns),
        timed_turns=len(intervals),
        observed_ms=known,
        total_ms=known if len(intervals) == len(turns) else None,
    )


def prepare_interview(
    protocol: InterviewProtocol, raw: bytes, participant: str, *, boundary: Boundary = "turn"
) -> PreparedInterview:
    """Segment one participant's speech and retain how all other utterances were handled."""
    protocol = _validate_instance(InterviewProtocol, protocol)
    if protocol.speakers.get(participant) != "participant":
        raise ValueError("select a declared participant")
    if boundary not in ("turn", "transcript"):
        raise ValueError("unknown interview boundary policy")
    if not isinstance(raw, bytes) or hashlib.sha256(raw).hexdigest() != protocol.raw_sha256:
        raise ValueError("transcript bytes differ from the protocol")
    text = story_source_canonicalize(raw.decode("utf-8"))
    doc = Document.create(protocol.key, "recall", text)
    offsets = _utf16_offsets(text)
    regions = _regions(protocol, offsets)
    region_ends = [r.end for r in regions]
    contexts = _walk_contexts(protocol.turns, protocol.speakers)
    units: list[Unit] = []
    info = []
    excluded = []
    blocks = [(r.start, r.end) for r in regions] if boundary == "turn" else [(0, len(text))]
    for block_start, block_end in blocks:
        for a, b in _clause_spans(text[block_start:block_end]):
            start, end = block_start + a, block_start + b
            support = Span(start=offsets[start], end=offsets[end])
            first = bisect_right(region_ends, start)
            last = bisect_right(region_ends, end - 1)
            turn = regions[first].turn
            if first == last and turn is not None and turn.speaker == participant:
                unit = Unit(kind="recall", support=Support(document=doc.id, spans=(support,)))
                units.append(unit)
                phase, probe = contexts[turn.id]
                info.append(
                    InterviewUnit(
                        unit=unit.id,
                        turn=turn.id,
                        phase=phase,
                        preceding_probe=probe,
                        answer_to=turn.answer_to,
                    )
                )
                continue
            owners = tuple(
                dict.fromkeys(r.turn.id for r in regions[first : last + 1] if r.turn is not None)
            )
            reason: Exclusion
            if len(owners) > 1:
                reason = "cross-turn"
            elif not owners:
                reason = "unattributed"
            elif first != last:
                reason = "partial-turn"
            else:
                assert turn is not None
                role = protocol.speakers[turn.speaker]
                reason = "other-participant" if role == "participant" else role
            excluded.append(ExcludedUtterance(support=support, turns=owners, reason=reason))
    protocol_sha = digest(protocol.model_dump(mode="json"))
    recipe = Recipe(
        name=f"interview-intake/v1:{boundary}",
        input_sha256=(
            doc.sha256,
            protocol_sha,
            digest({"participant": participant, "segmenter": RECIPE}),
        ),
    )
    return PreparedInterview(
        participant=participant,
        boundary=boundary,
        protocol_sha256=protocol_sha,
        raw_sha256=protocol.raw_sha256,
        account=make_account(
            (doc,), units=units, recipe=recipe, export_permission=protocol.export_permission
        ),
        units=tuple(info),
        excluded=tuple(excluded),
        timing=_turn_timing([t for t in protocol.turns if t.speaker == participant]),
    )


def verify_interview(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    result: PreparedInterview | str | bytes,
    *,
    boundary: Boundary = "turn",
) -> PreparedInterview:
    """Replay speaker ownership and compare the complete result against independent inputs."""
    saved = (
        _validate_instance(PreparedInterview, result).model_dump(mode="json")
        if isinstance(result, PreparedInterview)
        else strict_json(result)
    )
    expected = prepare_interview(protocol, raw, participant, boundary=boundary)
    if canonical(saved) != canonical(expected.model_dump(mode="json")):
        raise ValueError("saved interview differs from transcript, protocol or selection")
    return expected
