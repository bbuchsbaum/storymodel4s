import json
from pathlib import Path

import pytest

from storymodel.calibration import fit_calibration
from storymodel.calibration_study import evaluate_calibration
from storymodel.cli import main
from storymodel.sequence import SequenceState


@pytest.fixture
def example_study(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "examples"))
    from calibration_workflow import example_study as make_study

    return make_study


def changed_labels(case, labels):
    return case.model_copy(
        update={
            "judgments": tuple(
                row.model_copy(update={"label": label})
                for row, label in zip(case.judgments, labels, strict=True)
            )
        }
    )


def test_excluding_held_out_labels_from_fit(example_study):
    study = example_study()
    a, b = study.cases
    before = evaluate_calibration(study)
    changed = changed_labels(a, [False] * len(a.judgments))
    after = evaluate_calibration(study.model_copy(update={"cases": (changed, b)}))
    first, second = before.folds
    train = second.predictions
    assert first.model == fit_calibration([r.posterior for r in train], [r.label for r in train])
    assert first.training_count == 4 and first.training_stories == ("two",)
    assert first.model == after.folds[0].model
    assert second.model != after.folds[1].model
    assert before.study_sha256 != after.study_sha256
    assert [p.calibrated for p in first.predictions] == [
        p.calibrated for p in after.folds[0].predictions
    ]


def test_refined_inference_and_unknown_labels_use_the_effective_test_population(example_study):
    from storymodel.local_evidence import RefinedInferenceSpec, infer_refined_accounts
    from storymodel.refinement import RefinementPolicy

    a, b = example_study().cases
    refined = RefinedInferenceSpec(local=b.inference, policy=RefinementPolicy())
    b = b.model_copy(update={"inference": refined})
    missing = changed_labels(a, [None] * len(a.judgments))
    result = evaluate_calibration(example_study().model_copy(update={"cases": (missing, b)}))
    assert result.baseline.count == result.calibrated.count == 0
    assert result.calibrated.brier is None
    assert result.folds[0].training_count == 4
    assert all(r.label is None and r.calibrated is not None for r in result.folds[0].predictions)
    assert result.folds[1].model is None and result.folds[1].training_stories == ()
    assert all(r.calibrated is None for r in result.folds[1].predictions)
    expected = infer_refined_accounts(b.source, b.recall, refined)
    scores = {
        (r.unit, m.state): m.probability for r in expected.inference.posterior for m in r.mass
    }
    assert all(r.posterior == scores[r.unit, r.state] for r in result.folds[1].predictions)


def test_refuses_story_leakage_repeated_missing_and_unranked_judgments(example_study):
    study = example_study()
    a, b = study.cases

    def check(cases, message):
        with pytest.raises(ValueError, match=message):
            evaluate_calibration(study.model_copy(update={"cases": cases}))

    check((a,), "two declared stories")
    check((a, a.model_copy(update={"story": "alias"})), "multiple story groups")
    check((a, a, b), "duplicate judgment")
    for state, message in [
        (SequenceState(kind="external", external="unranked"), "no state score"),
        (SequenceState(kind="source", anchor_kind="situation", anchor="absent"), "absent"),
    ]:
        row = a.judgments[0].model_copy(update={"state": state})
        check((a.model_copy(update={"judgments": (row,)}), b), message)


@pytest.mark.parametrize("method", ["temperature", "platt"])
def test_cli_replays_both_methods_and_refuses_tamper_and_denied_account(
    tmp_path, method, example_study
):
    request = example_study().model_copy(update={"method": method})
    study, result = tmp_path / "study.json", tmp_path / "result.json"
    study.write_text(request.model_dump_json())
    assert main(["evaluate-calibration", str(study), "--output", str(result)]) == 0
    assert main(["verify-calibration", str(study), str(result)]) == 0
    report = json.loads(result.read_bytes())
    assert report["calibrated"]["count"] == 8
    report["folds"][0]["predictions"][0]["label"] = None
    result.write_text(json.dumps(report))
    assert main(["verify-calibration", str(study), str(result)]) == 2
    data = json.loads(study.read_bytes())
    data["cases"][1]["recall"]["export_permission"] = "denied"
    study.write_text(json.dumps(data))
    denied = tmp_path / "unwritten"
    assert main(["evaluate-calibration", str(study), "--output", str(denied)]) == 2
    assert not denied.exists()
