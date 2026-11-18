"""Replayable, source-bound resolution of recorded segment-summary proposals."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from typing import Literal, Self

from pydantic import Field, model_validator

from ._base import Digest, Model, Name, _validate_instance
from .claim_basis import CalibratedClaim, ClaimCredence, RawClaimScore
from .model import Support
from .rich_account import SupportedAccount, _validate_citations, require_text_account
from .segment_summaries import (
    SegmentSummaries,
    StatedSummary,
    SummaryAlternative,
    SummaryGap,
    SummaryText,
)
from .serialization import digest
from .source_transitions import (
    SourceProjection,
    SourceProjectionPolicy,
    project_source,
)


class SummaryProposal(Model):
    """A recorded provider wording; raw scores never accept a claim on their own."""

    call: Name
    provider: Name
    model: Name
    version: Name
    text: SummaryText
    disposition: Literal["proposed", "alternative"] = "proposed"
    evidence: tuple[Support, ...] = ()
    raw: RawClaimScore | None = None

    @property
    def provider_key(self) -> tuple[str, str, str]:
        return self.provider, self.model, self.version


class CalibratedSummary(Model):
    """A calibration license tied to the specific recorded scored call it calibrates."""

    call: Name
    scorer: Name
    claim: CalibratedClaim


class SummaryBundle(Model):
    """All records and licenses for one source segment."""

    proposals: tuple[SummaryProposal, ...] = ()
    calibrated: dict[Name, CalibratedSummary] = Field(default_factory=dict)
    blocking_findings: tuple[Name, ...] = ()
    structural_violations: tuple[Name, ...] = ()

    @model_validator(mode="after")
    def licenses_name_exact_scored_proposal(self) -> Self:
        rows: dict[tuple[str, str], SummaryProposal] = {}
        proposed: dict[str, SummaryProposal] = {}
        for row in self.proposals:
            if rows.setdefault((row.call, row.text), row) != row:
                raise ValueError("call has conflicting observations for one wording")
            if row.disposition == "proposed" and proposed.setdefault(row.call, row) != row:
                raise ValueError("a call cannot endorse two wordings for one segment")
        for text, license in self.calibrated.items():
            observation = proposed.get(license.call)
            if observation is None or observation.text != text:
                raise ValueError("summary calibration requires matching proposed call and wording")
            if observation.raw is not None and observation.raw.scorer != license.scorer:
                raise ValueError("summary calibration requires its call's matching raw scorer")
        if len(set(self.blocking_findings)) != len(self.blocking_findings):
            raise ValueError("duplicate blocking finding")
        if len(set(self.structural_violations)) != len(self.structural_violations):
            raise ValueError("duplicate structural violation")
        return self


class SummaryResolutionRequest(Model):
    """Recorded proposals and an optional hierarchy bound to one source snapshot."""

    schema_version: Literal["storymodel.summary-resolution-request/v1"] = (
        "storymodel.summary-resolution-request/v1"
    )
    account_sha256: Digest
    bundles: dict[Name, SummaryBundle] = Field(default_factory=dict)
    projection: SourceProjectionPolicy | None = None

    @classmethod
    def for_account(
        cls,
        source: SupportedAccount,
        bundles: Mapping[str, SummaryBundle],
        projection: SourceProjectionPolicy | None = None,
    ) -> SummaryResolutionRequest:
        checked = require_text_account(source)
        return _validate_instance(
            cls,
            cls(
                account_sha256=digest(checked.model_dump(mode="json")),
                bundles=dict(bundles),
                projection=projection,
            ),
        )


class SummaryCandidateRecord(Model):
    """All unique observations and the licensed call for one exact wording."""

    text: SummaryText
    observations: tuple[SummaryProposal, ...]
    calibrated: CalibratedSummary | None = None

    @property
    def provider_count(self) -> int:
        return len({p.provider_key for p in self.observations if p.disposition == "proposed"})

    @property
    def scores(self) -> tuple[RawClaimScore, ...]:
        return tuple(p.raw for p in self.observations if p.raw is not None)

    @property
    def licensed_score(self) -> RawClaimScore | None:
        if self.calibrated is None:
            return None
        return next(p.raw for p in self.observations if p.call == self.calibrated.call)

    @property
    def evidence(self) -> tuple[Support, ...]:
        return tuple(dict.fromkeys(s for p in self.observations for s in p.evidence))

    def credence(self) -> ClaimCredence:
        if self.calibrated is not None and self.licensed_score is not None:
            return ClaimCredence(raw=self.licensed_score, calibrated=self.calibrated.claim)
        # Keep all differently scaled readings in the ledger. There is no single best raw value.
        scores = self.scores
        if len({score.scorer for score in scores}) == 1:
            return ClaimCredence(raw=max(scores, key=lambda score: score.value))
        return ClaimCredence()


class DeterminedSummary(Model):
    """A determination made by the local title rule. Only that adapter supplies one."""

    text: SummaryText
    rule: Name
    basis: Name


type DecisionStatus = Literal["accepted", "alternatives", "unresolved", "rejected", "not-emitted"]


class SummaryDecision(Model):
    """Candidate-specific resolution and the reason it emitted or withheld a summary."""

    status: DecisionStatus
    reason: Name
    leading: Name | None = None
    candidates: tuple[SummaryCandidateRecord, ...]
    winning_call: Name | None = None
    determined: DeterminedSummary | None = None


class SummaryResolutionResult(Model):
    """The v4 source projection and replayable summary decision ledger."""

    schema_version: Literal["storymodel.summary-resolution-result/v1"] = (
        "storymodel.summary-resolution-result/v1"
    )
    request_sha256: Digest
    projection: SourceProjection
    decisions: dict[Name, SummaryDecision]


def _records(bundle: SummaryBundle) -> tuple[SummaryCandidateRecord, ...]:
    by_text: dict[str, list[SummaryProposal]] = defaultdict(list)
    for proposal in dict.fromkeys(bundle.proposals):
        by_text[proposal.text].append(proposal)
    return tuple(
        SummaryCandidateRecord(
            text=text,
            observations=tuple(sorted(rows, key=lambda p: p.call)),
            calibrated=bundle.calibrated.get(text),
        )
        for text, rows in sorted(by_text.items())
    )


def _leaders(candidates: tuple[SummaryCandidateRecord, ...]) -> list[SummaryCandidateRecord]:
    votes = {row.text: row.provider_count for row in candidates}
    count = max(votes.values(), default=0)
    leaders = [row for row in candidates if count and votes[row.text] == count]
    if len(leaders) < 2:
        return leaders
    scales = {s.scorer for row in leaders for s in row.scores}
    if len(scales) != 1:
        return leaders
    # A reported score sorts before a missing one, including when every score is negative.
    best = max(s.value for row in leaders for s in row.scores)
    return [row for row in leaders if any(s.value == best for s in row.scores)]


def _decision(bundle: SummaryBundle, determined: DeterminedSummary | None) -> SummaryDecision:
    candidates = _records(bundle)
    leaders = _leaders(candidates)
    winner = leaders[0] if len(leaders) == 1 else None

    def decide(status: DecisionStatus, reason: str, call: str | None = None) -> SummaryDecision:
        return SummaryDecision(
            status=status,
            reason=reason,
            candidates=candidates,
            leading=winner.text if winner is not None else None,
            winning_call=call,
            determined=determined if status == "accepted" else None,
        )

    if bundle.structural_violations:
        return decide("rejected", "structural-violation")
    if bundle.blocking_findings:
        return decide("unresolved", "blocking-finding")
    if not candidates:
        return decide("unresolved", "no-proposal")
    if not leaders:
        return decide("unresolved", "auxiliary-only-wording")
    if winner is None:
        return decide("alternatives", "no-unique-leader")
    if determined is not None:
        if determined.text != winner.text:
            return decide("unresolved", "trusted-rule-disagrees")
        if not winner.evidence:
            return decide("unresolved", "no-direct-source-evidence")
        call = next(p.call for p in winner.observations if p.disposition == "proposed")
        return decide("accepted", determined.rule, call)
    license = winner.calibrated
    if license is None:
        return decide("alternatives" if len(candidates) > 1 else "unresolved", "uncalibrated")
    if license.claim.probability < 0.4:
        return decide("rejected", "below-review-band")
    if license.claim.probability < 0.7:
        return decide("alternatives", "ordinary-review-band")
    if not winner.evidence:
        return decide("unresolved", "no-direct-source-evidence")
    if winner.licensed_score is None:
        return decide("not-emitted", "missing-raw-score", license.call)
    return decide("accepted", "ordinary-calibrated", license.call)


def _summary(decision: SummaryDecision) -> StatedSummary | SummaryGap:
    if decision.reason == "no-proposal":
        return SummaryGap(reason="not-proposed")
    if decision.status == "not-emitted":
        return SummaryGap(reason="not-emitted")
    if decision.status != "accepted":
        return SummaryGap(reason="not-accepted")
    winner = next(c for c in decision.candidates if c.text == decision.leading)
    assert decision.winning_call is not None
    rule = decision.determined
    return StatedSummary(
        text=winner.text,
        status="hypothesized",
        evidence=winner.evidence,
        origin=rule.basis if rule else decision.winning_call,
        procedure=decision.reason,
        credence=ClaimCredence(determining_rule=rule.rule) if rule else winner.credence(),
        alternatives=tuple(
            SummaryAlternative(text=c.text, credence=c.credence())
            for c in decision.candidates
            if c.text != winner.text
        ),
    )


def _check_calls(request: SummaryResolutionRequest) -> None:
    seen: dict[str, tuple[str, str, str]] = {}
    for bundle in request.bundles.values():
        for proposal in bundle.proposals:
            provider = proposal.provider_key
            if proposal.call in seen and seen[proposal.call] != provider:
                raise ValueError("call ID is reused with inconsistent provider metadata")
            seen[proposal.call] = provider


def _resolve_summaries(
    source: SupportedAccount,
    request: SummaryResolutionRequest,
    determined: Mapping[str, DeterminedSummary] | None = None,
) -> SummaryResolutionResult:
    """Resolve records; determinations are accepted only from a trusted local adapter."""
    checked = require_text_account(source)
    checked_request = _validate_instance(SummaryResolutionRequest, request)
    if checked_request.account_sha256 != digest(checked.model_dump(mode="json")):
        raise ValueError("summary request belongs to another account snapshot")
    _check_calls(checked_request)
    policy = checked_request.projection or SourceProjectionPolicy(recipe="account-source-layers/v3")
    entries: dict[str, StatedSummary | SummaryGap] = {}
    if policy.summaries is not None:
        # Validate the supplied catalog before replacing anything, including reassessed entries.
        prior = project_source(checked, policy).policy.summaries
        assert prior is not None
        entries.update(prior.entries)
    determinations = determined or {}
    if determinations.keys() - checked_request.bundles.keys():
        raise ValueError("determination requires a recorded proposal bundle")
    _validate_citations(
        checked,
        (
            s
            for bundle in checked_request.bundles.values()
            for proposal in bundle.proposals
            for s in proposal.evidence
        ),
        "source",
    )
    decisions = {
        segment: _decision(checked_request.bundles[segment], determinations.get(segment))
        for segment in sorted(checked_request.bundles)
    }
    entries.update((segment, _summary(decision)) for segment, decision in decisions.items())
    catalog = SegmentSummaries(account_sha256=checked_request.account_sha256, entries=entries)
    projected_policy = policy.model_copy(
        update={"recipe": "account-source-layers/v4", "summaries": catalog}
    )
    projection = project_source(checked, projected_policy)
    return SummaryResolutionResult(
        request_sha256=digest(checked_request.model_dump(mode="json")),
        projection=projection,
        decisions=decisions,
    )


def resolve_summaries(
    source: SupportedAccount, request: SummaryResolutionRequest
) -> SummaryResolutionResult:
    """Resolve ordinary producer records with calibrated 0.7 acceptance and 0.4 review bands."""
    return _resolve_summaries(source, request)


def verify_summary_resolution(
    source: SupportedAccount, request: SummaryResolutionRequest, result: SummaryResolutionResult
) -> SummaryResolutionResult:
    """Replay an ordinary result against the source account and saved request."""
    checked = _validate_instance(SummaryResolutionResult, result)
    expected = resolve_summaries(source, request)
    if checked != expected:
        raise ValueError("summary resolution differs from account or request")
    return expected
