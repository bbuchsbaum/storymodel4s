from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from storymodel.calibration import (
    CalibrationFit,
    calibration_metrics,
    fit_calibration,
    leave_story_out,
)


def _reference_scores_labels() -> tuple[list[float], list[bool]]:
    scores = [(index + 0.5) / 200.0 for index in range(200)]
    labels = [
        ((index * 37) % 100) / 100.0 < 0.5 + 0.3 * (score - 0.5) * 2
        for index, score in enumerate(scores)
    ]
    return scores, labels


def test_temperature_uses_the_reference_grid_and_never_worsens_fitting_nll() -> None:
    scores, labels = _reference_scores_labels()
    fit = fit_calibration(scores, labels)
    metrics = calibration_metrics([fit.predict(score) for score in scores], labels)
    identity = calibration_metrics(scores, labels)
    assert fit.method == "temperature"
    assert fit.temperature is not None
    assert metrics.clipped_nll is not None and identity.clipped_nll is not None
    assert metrics.clipped_nll <= identity.clipped_nll + 1e-9
    assert all(0.0 <= fit.predict(score) <= 1.0 for score in scores)


def test_platt_default_and_custom_optimizer_match_the_reference_update() -> None:
    scores, labels = _reference_scores_labels()
    default_fit = fit_calibration(scores, labels, method="platt")
    # At (a,b)=(1,0), (score,label)=(0,1) contributes (0,-.5);
    # the second observation (1,0) contributes (sigmoid(1),sigmoid(1)).
    prob = 1 / (1 + math.exp(-1))
    single = fit_calibration([0, 1], [True, False], method="platt", steps=1, learning_rate=0.2)
    assert single.slope == pytest.approx(1 - 0.1 * prob)
    assert single.intercept == pytest.approx(-0.1 * (prob - 0.5))
    assert default_fit.name.startswith("platt(")
    assert 0.0 < fit_calibration([-2, 2], [False, True], method="platt").predict(-3) < 1.0


def test_metrics_are_analytic_for_confident_predictions_and_empty_data() -> None:
    perfect = calibration_metrics([1.0, 0.0, 1.0, 0.0], [True, False, True, False])
    assert perfect.count == 4
    assert perfect.brier == 0.0
    assert perfect.ece == 0.0
    assert perfect.clipped_nll == pytest.approx(-4 * math.log(1.0 - 1e-9))
    assert [
        (item.count, item.mean_probability, item.fraction_positive) for item in perfect.bins
    ] == [
        (2, 0.0, 0.0),
        (2, 1.0, 1.0),
    ]
    empty = calibration_metrics([], [])
    assert (empty.count, empty.brier, empty.clipped_nll, empty.ece, empty.bins) == (
        0,
        None,
        None,
        None,
        (),
    )


def test_equal_mass_keeps_ties_together_and_is_label_order_independent() -> None:
    probabilities = [0.2, 0.2, 0.2, 0.8, 0.8, 0.8]
    labels = [True, False, True, False, True, False]
    original = calibration_metrics(probabilities, labels, bins=3, binning="equal-mass")
    reordered = calibration_metrics(
        [0.2, 0.2, 0.2, 0.8, 0.8, 0.8],
        [False, True, True, True, False, False],
        bins=3,
        binning="equal-mass",
    )
    assert [item.count for item in original.bins] == [3, 3]
    assert original.ece == reordered.ece
    assert original.bins == reordered.bins


@pytest.mark.parametrize(
    ("scores", "labels"),
    [([], []), ([0.5], []), ([0.5], [1]), ([True], [True]), ([float("nan")], [True])],
)
def test_fit_refuses_empty_misaligned_or_invalid_typed_input(
    scores: list[float], labels: list[bool]
) -> None:
    with pytest.raises((TypeError, ValueError)):
        fit_calibration(scores, labels)


def test_public_models_and_prediction_revalidate_boundaries() -> None:
    with pytest.raises(ValidationError):
        CalibrationFit(method="temperature", temperature=1.0, slope=1.0)
    fit = CalibrationFit.model_construct(method="temperature", temperature=-1.0)
    with pytest.raises(ValidationError):
        fit.predict(0.5)
    model = CalibrationFit(method="platt", slope=1.0, intercept=0.0)
    assert model.predict(1) == pytest.approx(1.0 / (1.0 + math.exp(-1.0)))
    with pytest.raises(TypeError):
        model.predict(True)


def test_metrics_reject_invalid_probability_domain_and_binning() -> None:
    with pytest.raises(ValueError):
        calibration_metrics([1.1], [True])
    with pytest.raises(TypeError):
        calibration_metrics([0.5], [1])
    with pytest.raises(ValueError):
        calibration_metrics([10**10000], [True])
    with pytest.raises(ValueError):
        calibration_metrics([0.5], [True], bins=0)


def test_fitted_models_and_diagnostics_reproduce_the_jvm_witness():
    import json
    from pathlib import Path

    data = json.loads(
        (Path(__file__).parents[1] / "evidence/calibration/results.json").read_bytes()
    )
    scores, labels = data["scores"], data["labels"]

    def check_metrics(values, expected):
        width = calibration_metrics(values, labels)
        mass = calibration_metrics(values, labels, binning="equal-mass")
        assert width.brier == pytest.approx(expected["brier"], abs=1e-13, rel=0)
        assert width.clipped_nll == pytest.approx(expected["nll"], abs=3e-12, rel=0)
        assert width.ece == pytest.approx(expected["eceEqualWidth"], abs=1e-13, rel=0)
        assert mass.ece == pytest.approx(expected["eceEqualMass"], abs=1e-13, rel=0)

    check_metrics(scores, data["rawMetrics"])
    for method, expected in data["models"].items():
        model = fit_calibration(scores, labels, method=method)
        assert model.name == expected["name"]
        assert [model.predict(s) for s in data["testScores"]] == pytest.approx(
            expected["predictions"], abs=1e-13, rel=0
        )
        check_metrics([model.predict(s) for s in scores], expected["metrics"])

    folds = leave_story_out(["a", "b", "a", "c", "b"])
    assert [
        {"heldOut": f.held_out, "train": list(f.train), "test": list(f.test)} for f in folds
    ] == data["leaveStoryOut"]

    tied = data["equalMassTieOrder"]
    assert tied["ttff"]["ece"] == 0.5 and tied["tftf"]["ece"] == 0
    for order in ("ttff", "tftf"):
        assert (
            calibration_metrics(
                tied["scores"], tied[order]["labels"], bins=tied["bins"], binning="equal-mass"
            ).ece
            == 0
        )


def test_flat_temperature_likelihood_cannot_justify_extreme_predictions():
    import json
    from pathlib import Path

    path = Path(__file__).parents[1] / "evidence/calibration/results.json"
    observed = json.loads(path.read_bytes())["noInformationTemperature"]
    assert observed["name"] == "temperature(T=0.0550)" and observed["predictionAt0_8"] > 0.99999
    model = fit_calibration(observed["scores"], observed["labels"])
    assert model.temperature == 1.0
    assert [model.predict(p) for p in (0.4, 0.6, 0.8)] == pytest.approx([0.4, 0.6, 0.8])
