"""Leave-story-out calibration with two synthetic alignments and declared reference states."""

import sys
from pathlib import Path

from account_inference import control

from storymodel import LocalEvidenceSpec, RecallSelection
from storymodel.artifacts import publish_json
from storymodel.calibration_study import (
    CalibrationCase,
    CalibrationStudy,
    StateJudgment,
    evaluate_calibration,
)
from storymodel.sequence import SequenceState


def example_case(story: str, first: str, second: str, *, reversed_recall: bool) -> CalibrationCase:
    source_text = f"AA {first} BB\nAA {second} BB"
    recall_order = (1, 0) if reversed_recall else (0, 1)
    source = control("source", source_text)
    recall = control("recall", "\n".join(source_text.splitlines()[i] for i in recall_order))
    states = tuple(
        SequenceState(kind="source", anchor_kind="situation", anchor=s.id) for s in source.states
    )
    spec = LocalEvidenceSpec(
        units=tuple(
            RecallSelection(
                unit=u.id, function="episodic-assertion", targets=tuple(s.id for s in source.states)
            )
            for u in recall.units
        )
    )
    # Reference labels follow the chosen text order, independently of model scores.
    judgments = tuple(
        StateJudgment(unit=unit.id, state=state, label=(source_index == recalled_index))
        for unit, recalled_index in zip(recall.units, recall_order, strict=True)
        for source_index, state in enumerate(states)
    )
    return CalibrationCase(
        story=story,
        source=source,
        recall=recall,
        inference=spec,
        label_origin="synthetic predicate identity",
        judgments=judgments,
    )


def example_study() -> CalibrationStudy:
    return CalibrationStudy(
        cases=(
            example_case("one", "PP", "QQ", reversed_recall=False),
            example_case("two", "RR", "SS", reversed_recall=True),
        ),
        bins=3,
    )


def main(output: Path) -> None:
    study = example_study()
    result = evaluate_calibration(study)
    assert len(result.folds) == 2 and result.baseline.count == result.calibrated.count == 8
    output.mkdir(parents=True, exist_ok=False)
    publish_json(output / "study.json", study.model_dump(mode="json"))
    publish_json(output / "result.json", result.model_dump(mode="json"))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
