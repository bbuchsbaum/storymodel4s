"""Bind traditional interview scores to admitted details on a replayed transcript."""

from collections import defaultdict
from typing import Literal

from ._base import Digest, Model, Name, _validate_instance
from .interview import Boundary, InterviewUnit, PreparedInterview, prepare_interview
from .interview_protocol import InterviewProtocol, Phase
from .interview_scores import Assessment, EpisodeScope, ScorePolicy, ScoreSheet, compute_scores
from .model import Inventory
from .rich_account import SupportedAccount, require_text_account
from .serialization import canonical, digest, strict_json


class InterviewAssessments(Model):
    """A recorded interpretation of one participant's admitted detail occurrences."""

    schema_version: Literal["storymodel.interview-assessments/v1"] = (
        "storymodel.interview-assessments/v1"
    )
    interview_sha256: Digest
    detail_account_sha256: Digest
    origin: Name
    episodes: dict[Name, EpisodeScope]
    assessments: tuple[Assessment, ...]

    @classmethod
    def bind(
        cls,
        interview: PreparedInterview,
        detail_account: SupportedAccount,
        *,
        origin: str,
        episodes: dict[str, EpisodeScope],
        assessments: tuple[Assessment, ...],
    ) -> "InterviewAssessments":
        """Identify the snapshots that must reproduce at scoring time."""
        return cls(
            interview_sha256=digest(interview.model_dump(mode="json")),
            detail_account_sha256=digest(detail_account.model_dump(mode="json")),
            origin=origin,
            episodes=episodes,
            assessments=assessments,
        )


class UnitDetails(Model):
    """Turn ownership and inventory status for every participant unit, including empty ones."""

    owner: InterviewUnit
    inventory: Inventory | None
    details: tuple[Name, ...]


class PhaseScores(Model):
    """One protocol phase and its complete score sheet on the same denominator rules."""

    phase: Phase
    sheet: ScoreSheet


class InterviewScoreResult(Model):
    """A replayable traditional score sheet and its evidence population."""

    schema_version: Literal["storymodel.interview-scores/v1"] = "storymodel.interview-scores/v1"
    interview_sha256: Digest
    detail_account_sha256: Digest
    assessments_sha256: Digest
    origin: Name
    units: tuple[UnitDetails, ...]
    pooled: ScoreSheet
    by_phase: tuple[PhaseScores, ...]


def _bind_units(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    detail_account: SupportedAccount,
    assessments: InterviewAssessments,
    boundary: Boundary,
) -> tuple[PreparedInterview, SupportedAccount, InterviewAssessments, tuple[UnitDetails, ...]]:
    """Resolve assessment identities, turn ownership and inventory state for interview analyses."""
    prepared = prepare_interview(protocol, raw, participant, boundary=boundary)
    account = require_text_account(detail_account)
    data = _validate_instance(InterviewAssessments, assessments)
    if data.interview_sha256 != digest(prepared.model_dump(mode="json")):
        raise ValueError("assessments refer to a different interview, participant or boundary")
    if data.detail_account_sha256 != digest(account.model_dump(mode="json")):
        raise ValueError("assessments refer to a different detail account")
    population = _unit_details(prepared, account)
    _check_addresses(account, data)
    return prepared, account, data, population


def _check_addresses(account: SupportedAccount, data: InterviewAssessments) -> None:
    records = {row.detail: row for row in data.assessments}
    details = {detail.id: detail for detail in account.details}
    if len(records) != len(data.assessments) or records.keys() != details.keys():
        raise ValueError("supply exactly one assessment for each admitted detail")

    if list(data.episodes.values()).count("target-specific") > 1:
        raise ValueError("designate at most one target-specific episode")

    for detail in account.details:
        for address in records[detail.id].addresses:
            if address.kind == "episode" and address.ref not in data.episodes:
                raise ValueError(f"unknown episode: {address.ref}")
            if address.kind == "repetition":
                previous = details.get(address.ref or "")
                if (
                    previous is None
                    or previous.support.spans[0].start >= detail.support.spans[0].start
                ):
                    raise ValueError("repetition must refer to an earlier detail in this interview")


def _unit_details(
    prepared: PreparedInterview, account: SupportedAccount
) -> tuple[UnitDetails, ...]:
    if account.documents != prepared.account.documents or {u.id for u in account.units} != {
        u.id for u in prepared.account.units
    }:
        raise ValueError("detail account must retain the participant transcript and selected units")
    by_unit: dict[str, list[str]] = defaultdict(list)
    for detail in account.details:
        by_unit[detail.unit].append(detail.id)
    inventories = {inv.unit: inv for inv in account.inventories}
    population = []
    for owner in prepared.units:
        inv = inventories.get(owner.unit)
        ids = by_unit[owner.unit]
        if inv is not None and inv.status in ("not-attempted", "failed") and ids:
            raise ValueError("an unattempted or failed inventory cannot supply scored details")
        population.append(UnitDetails(owner=owner, inventory=inv, details=tuple(ids)))
    return tuple(population)


def score_interview(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    detail_account: SupportedAccount,
    assessments: InterviewAssessments,
    *,
    policy: ScorePolicy | None = None,
    boundary: Boundary = "turn",
) -> InterviewScoreResult:
    """Score supplied placements only after resolving every detail against participant speech."""
    _, _, data, population = _bind_units(
        protocol, raw, participant, detail_account, assessments, boundary
    )
    rules = ScorePolicy() if policy is None else _validate_instance(ScorePolicy, policy)
    return _score_bound(data, population, rules)


def _score_bound(
    data: InterviewAssessments, population: tuple[UnitDetails, ...], rules: ScorePolicy
) -> InterviewScoreResult:
    phases: dict[Phase, list[Assessment]] = {}
    if rules.phase_handling == "separate":
        records = {row.detail: row for row in data.assessments}
        for unit in population:
            phases.setdefault(unit.owner.phase, []).extend(records[key] for key in unit.details)
    return InterviewScoreResult(
        interview_sha256=data.interview_sha256,
        detail_account_sha256=data.detail_account_sha256,
        assessments_sha256=digest(data.model_dump(mode="json")),
        origin=data.origin,
        units=population,
        pooled=compute_scores(data.assessments, data.episodes, rules),
        by_phase=tuple(
            PhaseScores(phase=phase, sheet=compute_scores(rows, data.episodes, rules))
            for phase, rows in phases.items()
        ),
    )


def verify_interview_scores(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    detail_account: SupportedAccount,
    assessments: InterviewAssessments,
    result: InterviewScoreResult | bytes | str,
    *,
    policy: ScorePolicy | None = None,
    boundary: Boundary = "turn",
) -> InterviewScoreResult:
    """Resolve the inputs again and compare every score, phase and unit receipt."""
    saved = (
        _validate_instance(InterviewScoreResult, result).model_dump(mode="json")
        if isinstance(result, InterviewScoreResult)
        else strict_json(result)
    )
    expected = score_interview(
        protocol, raw, participant, detail_account, assessments, policy=policy, boundary=boundary
    )
    if canonical(saved) != canonical(expected.model_dump(mode="json")):
        raise ValueError("saved interview scores differ from replay")
    return expected
