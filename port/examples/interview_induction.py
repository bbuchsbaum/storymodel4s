"""Induce synthetic interview episodes from supplied response readings only."""

import sys
from pathlib import Path

from storymodel.artifacts import publish_json
from storymodel.interview import prepare_interview
from storymodel.interview_induction import EpisodeReadings, UnitReading, induce_episodes
from storymodel.interview_protocol import InterviewProtocol


def main(interview_dir: Path, output: Path) -> None:
    """Write synthetic readings and their deterministic episode induction."""
    raw = (interview_dir / "transcript.txt").read_bytes()
    protocol = InterviewProtocol.model_validate_json((interview_dir / "protocol.json").read_bytes())
    if protocol.export_permission != "allowed":
        raise PermissionError("protocol denies transcript export")
    prepared = prepare_interview(protocol, raw, "P")
    readings = EpisodeReadings.bind(
        prepared,
        origin="synthetic supplied episode coding",
        cue="synthetic interview cue",
        units={
            unit.unit: UnitReading(function="episodic-assertion", lemmas=("aa",))
            for unit in prepared.units
        },
        export_permission="allowed",
    )
    episodes = induce_episodes(protocol, raw, "P", readings)

    output.mkdir(parents=True, exist_ok=False)
    publish_json(output / "readings.json", readings.model_dump(mode="json"))
    publish_json(output / "episodes.json", episodes.model_dump(mode="json"))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
