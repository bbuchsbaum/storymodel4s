import pytest
from pydantic import ValidationError

from storymodel.interview_protocol import (
    AudioSpan,
    CustomPhase,
    InterviewProtocol,
    InterviewTurn,
    Probe,
)
from storymodel.model import Span

RAW = "0" * 64


def turn(
    key: str,
    speaker: str,
    start: int,
    end: int,
    **kwargs: object,
) -> InterviewTurn:
    return InterviewTurn(id=key, speaker=speaker, spans=(Span(start=start, end=end),), **kwargs)


def protocol(*turns: InterviewTurn) -> InterviewProtocol:
    return InterviewProtocol(
        key="control",
        raw_sha256=RAW,
        speakers={"p": "participant", "i": "interviewer"},
        turns=turns,
    )


def test_protocol_infers_contexts_and_allows_boundary_touching_and_zero_audio() -> None:
    result = protocol(
        turn("t0", "p", 0, 2, audio=AudioSpan(start_ms=0, end_ms=0)),
        turn("t1", "i", 2, 4, probe=Probe(id="g1", kind="general")),
        turn("t2", "p", 4, 6, answer_to="g1", audio=AudioSpan(start_ms=0, end_ms=3)),
        turn("t3", "i", 6, 8, probe=Probe(id="s1", kind="specific")),
        turn("t4", "p", 8, 10, answer_to="s1"),
    )

    assert result.export_permission == "denied"
    assert result.turn_contexts() == {
        "t0": ("free-recall", None),
        "t1": ("general-probe", "g1"),
        "t2": ("general-probe", "g1"),
        "t3": ("specific-probe", "s1"),
        "t4": ("specific-probe", "s1"),
    }


@pytest.mark.parametrize(
    "turns",
    [
        (turn("a", "p", 0, 4), turn("b", "p", 3, 5)),
        (
            InterviewTurn(id="a", speaker="p", spans=(Span(start=0, end=1), Span(start=4, end=5))),
            turn("b", "p", 2, 3),
        ),
    ],
)
def test_protocol_refuses_overlapping_or_interleaved_bounding_turns(
    turns: tuple[InterviewTurn, ...],
) -> None:
    with pytest.raises(ValidationError, match="overlap or interleave"):
        protocol(*turns)


def test_protocol_checks_speakers_probe_delivery_answer_and_audio_across_gap() -> None:
    with pytest.raises(ValidationError, match="interviewer"):
        protocol(turn("a", "p", 0, 2, probe=Probe(id="g", kind="general")))
    with pytest.raises(ValidationError, match="earlier delivered"):
        protocol(turn("a", "p", 0, 2, answer_to="g"))
    with pytest.raises(ValidationError, match="audio order"):
        protocol(
            turn("a", "p", 0, 2, audio=AudioSpan(start_ms=4, end_ms=5)),
            turn("b", "p", 2, 4),
            turn("c", "p", 4, 6, audio=AudioSpan(start_ms=3, end_ms=5)),
        )


def test_protocol_refuses_phase_regression_and_preserves_custom_labels() -> None:
    with pytest.raises(ValidationError, match="not chronological"):
        protocol(
            turn("i", "i", 0, 2, probe=Probe(id="s", kind="specific")),
            turn("p", "p", 2, 4, phase="general-probe"),
        )
    result = protocol(
        turn("a", "p", 0, 2, phase=CustomPhase(label="cue-a")),
        turn("b", "p", 2, 4, phase=CustomPhase(label="cue-b")),
    )
    assert result.turn_contexts()["b"] == (CustomPhase(label="cue-b"), None)


def test_explicit_phase_persists_without_rewriting_the_probe_history() -> None:
    result = protocol(
        turn("a", "i", 0, 2, probe=Probe(id="g", kind="general")),
        turn("b", "p", 2, 4, phase="specific-probe"),
        turn("c", "p", 4, 6),
        turn("d", "i", 6, 8, probe=Probe(id="s", kind="specific")),
    )

    assert result.turn_contexts() == {
        "a": ("general-probe", "g"),
        "b": ("specific-probe", "g"),
        "c": ("specific-probe", "g"),
        "d": ("specific-probe", "s"),
    }


def test_protocol_refuses_probe_phase_mismatch_and_duplicate_probe_id() -> None:
    with pytest.raises(ValidationError, match="disagrees"):
        protocol(
            turn(
                "a",
                "i",
                0,
                2,
                phase="specific-probe",
                probe=Probe(id="g", kind="general"),
            )
        )
    with pytest.raises(ValidationError, match="duplicate probe"):
        protocol(
            turn("a", "i", 0, 2, probe=Probe(id="g", kind="general")),
            turn("b", "i", 2, 4, probe=Probe(id="g", kind="general")),
        )


def test_turn_contexts_rechecks_externally_forged_protocols() -> None:
    result = protocol(turn("a", "p", 0, 2))
    object.__setattr__(result, "turns", (turn("forged", "unknown", 0, 2),))

    with pytest.raises(ValidationError, match="undeclared speaker"):
        result.turn_contexts()
