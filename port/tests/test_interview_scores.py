import json
import math
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from storymodel.interview_scores import AddressWeight, Assessment, ScorePolicy, compute_scores

EPISODES = {"target": "target-specific", "other": "other-specific"}


def assessment(*, count=1.0, addresses, facets={"event": 1.0}, calibration=None):
    return Assessment(
        detail="detail",
        count_mass=count,
        addresses=tuple(AddressWeight(**a) for a in addresses),
        facets=facets,
        calibration_model=calibration,
    )


def test_fractional_routes_preserve_raw_counts_resolution_and_conditional_ratio():
    row = assessment(
        count=2.0,
        addresses=(
            {"kind": "episode", "ref": "target", "weight": 2.0},
            {"kind": "unresolved", "weight": 1.0},
        ),
    )
    sheet = compute_scores((row,), EPISODES)
    assert set(sheet.expected) == {
        "internal-event",
        "internal-place",
        "internal-time",
        "internal-perceptual",
        "internal-thought-emotion",
        "external-event",
        "external-semantic",
        "repetition",
        "other",
    }
    assert sheet.expected["internal-event"].point == pytest.approx(4 / 3)
    assert sheet.expected["internal-event"].label == "raw-expectation"
    assert sheet.resolution.resolved_mass == pytest.approx(4 / 3)
    assert sheet.resolution.unresolved_mass == pytest.approx(2 / 3)
    assert sheet.resolution.resolved_fraction == pytest.approx(2 / 3)
    assert sheet.internal_ratio == pytest.approx(1.0)


def test_zero_observed_count_is_covered_but_has_no_modal_hard_vote():
    row = assessment(count=0.0, addresses=({"kind": "episode", "ref": "target", "weight": 1.0},))
    sheet = compute_scores((row,), EPISODES, ScorePolicy(hard_count_rule="argmax-address"))
    assert sheet.coverage.observed == 1
    assert sheet.hard["internal-event"] == 0
    assert sheet.resolution.total_mass == 0.0
    assert sheet.resolution.resolved_fraction is None
    assert sheet.internal_ratio is None


def test_missing_count_is_not_observed_zero():
    row = assessment(count=None, addresses=({"kind": "episode", "ref": "target", "weight": 1.0},))
    sheet = compute_scores((row,), EPISODES)
    assert sheet.coverage.eligible == 1
    assert sheet.coverage.observed == 0
    assert sheet.expected["internal-event"].point == 0.0


def test_policy_exclusion_is_neither_unresolved_nor_resolved():
    row = assessment(addresses=({"kind": "repetition", "ref": "prior-detail", "weight": 1.0},))
    sheet = compute_scores((row,), EPISODES, ScorePolicy(repetition_rule="ignore"))
    assert sheet.resolution.resolved_mass == 0.0
    assert sheet.resolution.unresolved_mass == 0.0
    assert sheet.resolution.excluded_mass == 1.0
    assert sheet.internal_ratio is None


def test_small_placed_share_is_summed_directly_not_subtracted_from_one():
    row = assessment(
        addresses=(
            {"kind": "episode", "ref": "target", "weight": 1e-20},
            {"kind": "unresolved", "weight": 1.0},
        )
    )
    sheet = compute_scores((row,), EPISODES)
    assert sheet.resolution.resolved_mass > 0.0
    assert sheet.expected["internal-event"].point > 0.0


def test_tied_modal_category_uses_stable_rendered_name_order():
    row = assessment(
        addresses=({"kind": "episode", "ref": "target", "weight": 1.0},),
        facets={"event": 1.0, "place": 1.0},
    )
    sheet = compute_scores((row,), EPISODES, ScorePolicy(hard_count_rule="argmax-address"))
    assert sheet.hard["internal-event"] == 1
    assert sheet.hard["internal-place"] == 0


@pytest.mark.parametrize(
    "addresses",
    [
        (
            {"kind": "episode", "ref": "target", "weight": 1.0},
            {"kind": "episode", "ref": "target", "weight": 1.0},
        ),
        ({"kind": "general-knowledge", "weight": -1.0},),
        ({"kind": "general-knowledge", "weight": math.inf},),
    ],
)
def test_assessment_refuses_duplicate_negative_and_nonfinite_addresses(addresses):
    with pytest.raises(ValidationError):
        assessment(addresses=addresses)


def test_unknown_episode_and_underflowed_contribution_refuse():
    unknown = assessment(addresses=({"kind": "episode", "ref": "absent", "weight": 1.0},))
    with pytest.raises(ValueError, match="unknown episode"):
        compute_scores((unknown,), EPISODES)
    tiny = assessment(
        count=1e-300,
        addresses=(
            {"kind": "episode", "ref": "target", "weight": 1e-300},
            {"kind": "unresolved", "weight": 1.0},
        ),
    )
    with pytest.raises(ValueError, match="underflows"):
        compute_scores((tiny,), EPISODES)


def test_half_count_rounding_and_subnormal_precision_boundary():
    row = assessment(
        count=math.nextafter(0.5, 0), addresses=({"kind": "general-knowledge", "weight": 1.0},)
    )
    assert compute_scores([row], {}).hard["external-semantic"] == 0
    assert (
        compute_scores([row.model_copy(update={"count_mass": 0.5})], {}).hard["external-semantic"]
        == 1
    )
    tiny = assessment(
        count=1e-323,
        addresses=(
            {"kind": "episode", "ref": "target", "weight": 1.0},
            {"kind": "unresolved", "weight": 2.0},
        ),
    )
    with pytest.raises(ValueError, match="subnormal"):
        compute_scores([tiny], EPISODES)


def kebab(name):
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


JVM_CASES = json.loads(
    (Path(__file__).parents[1] / "evidence/interview-scoring/results.json").read_bytes()
)["cases"]


@pytest.mark.parametrize("case", JVM_CASES, ids=lambda c: c["id"])
def test_traditional_scoring_jvm_witness(case):
    rows, phases, catalog = [], [], {}
    for detail in case["input"]["details"]:
        addresses = []
        for item in detail["address"]:
            address = item["address"]
            kind = kebab(address["kind"])
            ref = None
            if kind == "episode":
                ref = kebab(address["scope"])
                catalog[ref] = ref
            elif kind == "repetition":
                ref = "earlier-detail"
            addresses.append(AddressWeight(kind=kind, ref=ref, weight=item["weight"]))
        mass = detail["mass"]
        rows.append(
            Assessment(
                detail=detail["id"],
                count_mass=mass.get("value"),
                count_missing_reason=kebab(mass["reason"]) if "reason" in mass else None,
                addresses=tuple(addresses),
                facets={kebab(f["facet"]): f["weight"] for f in detail["facets"]},
            )
        )
        phases.append(detail["phase"])
    p = case["policy"]
    policy = ScorePolicy(
        version=p["version"],
        repetition_rule=kebab(p["repetitionRule"]),
        phase_handling=kebab(p["phaseHandling"]),
        hard_count_rule=kebab(p["hardCountRule"]),
    )
    sheet = compute_scores(rows, catalog, policy)
    legacy = case["output"]
    tiny = case["id"] == "tiny-target-address-ordinary-count"
    zero_vote = case["id"] == "observed-zero-modal-hard"

    def compare_categories(scores, reference):
        assert {kebab(c) for c in reference} == set(scores.expected) == set(scores.hard)
        for name, value in reference.items():
            key = kebab(name)
            estimate = scores.expected[key]
            expected = value["expected"]
            measured = (estimate.point, estimate.interval.low, estimate.interval.high)
            reference_counts = tuple(expected[k] for k in ("point", "low", "high"))
            if key == "internal-event" and tiny:
                assert reference_counts == (0, 0, 0)
                reference_counts = (1e-18,) * 3
            assert measured == pytest.approx(reference_counts, rel=1e-14, abs=0)
            if key == "internal-event" and zero_vote:
                assert value["hard"] == 1 and scores.hard[key] == 0
            else:
                assert scores.hard[key] == value["hard"]

    compare_categories(sheet, legacy["categories"])
    for phase, categories in legacy["byPhase"].items():
        compare_categories(
            compute_scores(
                [r for r, ph in zip(rows, phases, strict=True) if ph == phase], catalog, policy
            ),
            categories,
        )
    assert (sheet.coverage.eligible, sheet.coverage.observed) == tuple(
        legacy["coverage"][k] for k in ("eligible", "observed")
    )
    assert sheet.coverage.missing_by_reason == (
        {"provider-abstained": 1} if case["id"] == "missing-count-mass" else {}
    )
    if tiny:
        assert legacy["ratio"] is None and sheet.internal_ratio == 1
    else:
        assert sheet.internal_ratio == legacy["ratio"]
    for arm in ("resolved", "unresolved", "excluded"):
        fraction = getattr(sheet.resolution, f"{arm}_fraction")
        if sheet.resolution.total_mass:
            assert fraction == pytest.approx(legacy["placement"][arm], rel=1e-14, abs=0)
        else:
            assert fraction is None and legacy["placement"][arm] == (arm == "resolved")
    assert sheet.resolution.excluded_by == {
        kebab(k): v for k, v in legacy["placement"]["excludedBy"].items()
    }
