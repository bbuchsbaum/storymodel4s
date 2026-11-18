import json
from pathlib import Path

import pytest

from storymodel.artifacts import read_supported_account
from storymodel.cli import main
from storymodel.interview import prepare_interview
from storymodel.interview_protocol import InterviewProtocol
from storymodel.interview_scores import AddressWeight, ScorePolicy
from storymodel.interview_scoring import (
    InterviewAssessments,
    score_interview,
    verify_interview_scores,
)


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "examples"))
    from interview_scoring import main as annotate
    from interview_workflow import main as prepare

    interview = tmp_path / "interview"
    scores = tmp_path / "scores"
    prepare(interview)
    annotate(interview, scores)
    return interview, scores


@pytest.fixture
def inputs(files):
    interview, scores = files
    protocol = InterviewProtocol.model_validate_json((interview / "protocol.json").read_bytes())
    raw = (interview / "transcript.txt").read_bytes()
    account = read_supported_account(scores / "account.json")
    readings = InterviewAssessments.model_validate_json((scores / "assessments.json").read_bytes())
    return protocol, raw, "P", account, readings


def test_replay_from_participant_details_and_both_policies(inputs, files):
    _, scores = files
    ignore = ScorePolicy(repetition_rule="ignore")
    result = verify_interview_scores(*inputs, (scores / "scores.json").read_bytes(), policy=ignore)
    pooled = result.pooled
    assert (pooled.coverage.eligible, pooled.coverage.observed) == (4, 3)
    assert pooled.coverage.missing_by_reason == {"provider-abstained": 1}
    assert (
        pooled.resolution.total_mass,
        pooled.resolution.resolved_mass,
        pooled.resolution.unresolved_mass,
        pooled.resolution.excluded_mass,
    ) == (3, 1.5, 0.5, 1)
    assert [(p.phase, p.sheet.internal_ratio) for p in result.by_phase] == [
        ("free-recall", 1 / 3),
        ("general-probe", None),
    ]
    counted = score_interview(*inputs, policy=ScorePolicy(phase_handling="pooled"))
    assert counted.by_phase == ()
    assert counted.pooled.expected["repetition"].point == 1
    assert counted.pooled.internal_ratio == 0.2

    changed = result.model_dump(mode="json")
    changed["units"][0]["details"] = []
    with pytest.raises(ValueError, match="differ from replay"):
        verify_interview_scores(*inputs, json.dumps(changed), policy=ignore)
    with pytest.raises(ValueError, match="differ from replay"):
        verify_interview_scores(*inputs, result)


def test_bindings_inventory_and_earlier_detail_are_rechecked(inputs):
    protocol, raw, person, account, recorded = inputs
    with pytest.raises(ValueError, match="different interview"):
        score_interview(*inputs, boundary="transcript")
    changed_account = account.model_copy(update={"inventories": ()})
    with pytest.raises(ValueError, match="different detail account"):
        score_interview(protocol, raw, person, changed_account, recorded)
    rows = recorded.assessments
    for wrong in (
        rows[:-1],
        (*rows, rows[-1]),
        (rows[0].model_copy(update={"detail": "unknown"}), *rows[1:]),
    ):
        with pytest.raises(ValueError, match="exactly one assessment"):
            score_interview(*inputs[:-1], recorded.model_copy(update={"assessments": wrong}))
    for ref in ("unknown", rows[2].detail, rows[3].detail):
        invalid = rows[2].model_copy(
            update={"addresses": (AddressWeight(kind="repetition", ref=ref, weight=1),)}
        )
        with pytest.raises(ValueError, match="earlier detail"):
            score_interview(
                *inputs[:-1],
                recorded.model_copy(update={"assessments": (*rows[:2], invalid, rows[3])}),
            )

    prepared = prepare_interview(protocol, raw, person)
    # Remove a whole stratum's details and retain its failed-inventory reason.
    failed = account.inventories[1].model_copy(update={"status": "failed", "reason": "abstained"})
    sparse = account.model_copy(update={"details": account.details[:2], "inventories": (failed,)})
    assessed = InterviewAssessments.bind(
        prepared, sparse, origin=recorded.origin, episodes=recorded.episodes, assessments=rows[:2]
    )
    result = score_interview(protocol, raw, person, sparse, assessed)
    assert result.units[0].inventory is None
    assert result.units[1].inventory == failed
    assert result.units[1].details == ()
    assert result.by_phase[1].sheet.coverage.eligible == 0
    assert result.by_phase[1].sheet.resolution.resolved_fraction is None
    contradictory = account.model_copy(update={"inventories": (failed,)})
    bound = InterviewAssessments.bind(
        prepared,
        contradictory,
        origin=recorded.origin,
        episodes=recorded.episodes,
        assessments=rows,
    )
    with pytest.raises(ValueError, match="failed inventory"):
        score_interview(protocol, raw, person, contradictory, bound)


@pytest.mark.parametrize("denied", ["account", "protocol"])
def test_cli_requires_both_grants(files, denied, tmp_path, capsys):
    interview, scores = files
    protocol = interview / "protocol.json"
    account = scores / "account.json"
    path = account if denied == "account" else protocol
    payload = json.loads(path.read_bytes())
    path.write_text(json.dumps({**payload, "export_permission": "denied"}))
    args = [
        str(protocol),
        str(interview / "transcript.txt"),
        "P",
        str(account),
        str(scores / "assessments.json"),
    ]
    dest = tmp_path / "unpublished.json"
    assert main(["score-interview", *args, "--output", str(dest)]) == 2
    assert "grants" in capsys.readouterr().err and not dest.exists()
    assert main(["verify-interview-scores", *args, str(scores / "scores.json")]) == 2
    assert "grants" in capsys.readouterr().err
