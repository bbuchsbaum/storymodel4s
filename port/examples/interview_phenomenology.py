"""Profile supplied phenomenology over the synthetic interview workflow only."""

import sys
from pathlib import Path

from storymodel.artifacts import publish_json
from storymodel.interview import prepare_interview
from storymodel.interview_phenomenology import (
    ExperientialReadings,
    ReportedRating,
    SourceCue,
    UnitCues,
    profile_interview_experience,
)
from storymodel.interview_protocol import InterviewProtocol
from storymodel.model import Span, text_support


def main(interview_dir: Path, output: Path) -> None:
    """Write synthetic supplied phenomenology codes; no real data are emitted."""
    raw = (interview_dir / "transcript.txt").read_bytes()
    protocol = InterviewProtocol.model_validate_json((interview_dir / "protocol.json").read_bytes())
    prepared = prepare_interview(protocol, raw, "P")
    first, second = prepared.account.units

    start = text_support(first.support).spans[0].start
    readings = ExperientialReadings.bind(
        prepared,
        origin="synthetic supplied coding",
        units={
            first.id: UnitCues(
                first_person=(Span(start=start, end=start + 2),),
                sources=(SourceCue(kind="diary", span=Span(start=start + 3, end=start + 5)),),
            ),
            second.id: UnitCues(first_person=(), sources=None),
        },
        ratings={
            "reliving": ReportedRating(
                value=0,
                scale="synthetic 0-4",
                source="synthetic form item R",
                minimum=0,
                maximum=4,
            )
        },
        export_permission="allowed",
    )
    profile = profile_interview_experience(protocol, raw, "P", readings)
    assert profile.first_person.rate == 0.5
    assert profile.first_person.observed == 2
    assert profile.source_monitoring.rate == 1.0
    assert profile.source_monitoring.observed == 1
    assert profile.ratings["reliving"].value == 0

    output.mkdir(parents=True, exist_ok=False)
    publish_json(output / "readings.json", readings.model_dump(mode="json"))
    publish_json(output / "profile.json", profile.model_dump(mode="json"))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
