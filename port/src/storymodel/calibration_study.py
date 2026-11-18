"""Leave one story out when evaluating calibration of judged alignment states."""

from typing import Annotated, Literal

from pydantic import Field

from ._base import Digest, Model, Name, _validate_instance
from .calibration import (
    CalibrationFit,
    CalibrationMetrics,
    calibration_metrics,
    fit_calibration,
    leave_story_out,
)
from .local_evidence import LocalEvidenceSpec, RefinedInferenceSpec, _resolve_account_inference
from .rich_account import SupportedAccount
from .sequence import Probability, SequenceState
from .serialization import digest


class StateJudgment(Model):
    """An independently supplied binary judgment of one specific unit and state."""

    unit: Name
    state: SequenceState
    label: bool | None


class CalibrationCase(Model):
    """Inputs for reproducing one alignment and resolving its labelled state occurrences."""

    story: Name
    source: SupportedAccount
    recall: SupportedAccount
    inference: LocalEvidenceSpec | RefinedInferenceSpec
    label_origin: Name
    judgments: Annotated[tuple[StateJudgment, ...], Field(min_length=1)]


class CalibrationStudy(Model):
    """Declared story groups, judgments, fitted mapping and diagnostic binning."""

    schema_version: Literal["storymodel.calibration-study/v1"] = "storymodel.calibration-study/v1"
    method: Literal["temperature", "platt"] = "temperature"
    bins: Annotated[int, Field(gt=0)] = 10
    binning: Literal["equal-width", "equal-mass"] = "equal-width"
    cases: Annotated[tuple[CalibrationCase, ...], Field(min_length=1)]


class HeldOutState(Model):
    """Original conditional mass and a distinct estimate from other stories' labels."""

    case_index: int
    unit: Name
    state: Name
    label: bool | None
    posterior: Probability
    calibrated: Probability | None


class StoryFold(Model):
    """The training population, fitted mapping and predictions for one held-out story."""

    held_out: Name
    training_stories: tuple[Name, ...]
    training_count: int
    model: CalibrationFit | None
    predictions: tuple[HeldOutState, ...]


class CalibrationResult(Model):
    """Pooled diagnostics count labelled state judgments with an available held-out fit."""

    schema_version: Literal["storymodel.calibration-result/v1"] = "storymodel.calibration-result/v1"
    study_sha256: Digest
    folds: tuple[StoryFold, ...]
    baseline: CalibrationMetrics
    calibrated: CalibrationMetrics


def evaluate_calibration(study: CalibrationStudy) -> CalibrationResult:
    """Recompute each account posterior and fit each mapping solely on other stories."""
    study = _validate_instance(CalibrationStudy, study)
    if len({case.story for case in study.cases}) < 2:
        raise ValueError("leave-story-out evaluation requires at least two declared stories")
    rows: list[HeldOutState] = []
    seen_documents: dict[tuple[str, str], str] = {}
    seen_rows: set[tuple[str, str, str]] = set()
    for index, case in enumerate(study.cases):
        # Match source editions by text even if their keys differ. Match recall
        # sessions by occurrence identity, since distinct people can say the same words.
        for doc in (*case.source.documents, *case.recall.documents):
            key = (doc.side, doc.sha256 if doc.side == "source" else doc.id)
            if seen_documents.setdefault(key, case.story) != case.story:
                raise ValueError("a source text or recall session occurs in multiple story groups")
        run = _resolve_account_inference(case.source, case.recall, case.inference, None)
        masses = {(r.unit, m.state): m.probability for r in run.inference.posterior for m in r.mass}
        for judgment in case.judgments:
            state_id = judgment.state.id
            identity = (case.story, judgment.unit, state_id)
            if identity in seen_rows:
                raise ValueError("duplicate judgment of an alignment occurrence")
            seen_rows.add(identity)
            if judgment.state.external == "unranked":
                raise ValueError("an unranked unit has no state score to calibrate")
            if (judgment.unit, state_id) not in masses:
                raise ValueError("judged unit or state is absent from the inferred population")
            rows.append(
                HeldOutState(
                    case_index=index,
                    unit=judgment.unit,
                    state=state_id,
                    label=judgment.label,
                    posterior=masses[judgment.unit, state_id],
                    calibrated=None,
                )
            )

    folds = []
    raw, estimated, outcomes = [], [], []
    groups = [study.cases[row.case_index].story for row in rows]
    for split in leave_story_out(groups):
        train_scores, train_labels, train_stories = [], [], set()
        for index in split.train:
            row = rows[index]
            if row.label is not None:
                train_scores.append(row.posterior)
                train_labels.append(row.label)
                train_stories.add(groups[index])
        fit = (
            fit_calibration(train_scores, train_labels, method=study.method)
            if train_labels
            else None
        )
        predictions = []
        for index in split.test:
            row = rows[index]
            predicted = fit.predict(row.posterior) if fit is not None else None
            predictions.append(row.model_copy(update={"calibrated": predicted}))
            if row.label is not None and predicted is not None:
                raw.append(row.posterior)
                estimated.append(predicted)
                outcomes.append(row.label)
        folds.append(
            StoryFold(
                held_out=split.held_out,
                training_stories=tuple(sorted(train_stories)),
                training_count=len(train_labels),
                model=fit,
                predictions=tuple(predictions),
            )
        )
    return CalibrationResult(
        study_sha256=digest(study.model_dump(mode="json")),
        folds=tuple(folds),
        baseline=calibration_metrics(raw, outcomes, bins=study.bins, binning=study.binning),
        calibrated=calibration_metrics(estimated, outcomes, bins=study.bins, binning=study.binning),
    )
