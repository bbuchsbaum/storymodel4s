"""Write supplied repetition readings for the synthetic interview score fixture."""

import sys
from pathlib import Path

from storymodel.artifacts import publish_json, read_supported_account
from storymodel.interview import prepare_interview
from storymodel.interview_protocol import InterviewProtocol
from storymodel.interview_repetition import RepetitionReadings


def main(interview_dir: Path, scores_dir: Path, output: Path) -> None:
    """Bind the shared synthetic participant fact to both admitted occurrences."""
    raw = (interview_dir / "transcript.txt").read_bytes()
    protocol = InterviewProtocol.model_validate_json((interview_dir / "protocol.json").read_bytes())
    account = read_supported_account(scores_dir / "account.json")
    if protocol.export_permission != "allowed" or account.export_permission != "allowed":
        raise PermissionError("interview and detail-account grants are required for export")
    prepared = prepare_interview(protocol, raw, "P")
    readings = RepetitionReadings.bind(
        prepared,
        account,
        origin="synthetic supplied fact coding",
        predicates={unit.unit: "p" for unit in prepared.units},
        fact_keys={
            detail.id: "participant-in-same-event"
            for detail in account.details
            if detail.kind == "participant"
        },
        export_permission="allowed",
    )
    publish_json(output, readings.model_dump(mode="json"))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
