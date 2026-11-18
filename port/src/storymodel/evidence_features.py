"""Reduce a document's token measurements over the exact supports of account objects."""

from bisect import bisect_left, bisect_right
from typing import Literal, Self

from pydantic import FiniteFloat, model_validator

from ._base import Digest, Model, Name, _validate_instance
from .feature_windows import Lexicon
from .model import AnySupport, Support, text_evidence
from .rich_account import SupportedAccount, validate_supported_account
from .serialization import digest
from .surface_windows import (
    MeasuredSurfaceSample,
    SurfaceSample,
    TokenFeatureTrack,
    WindowStatus,
    _measured_samples,
    _Reducer,
    _ReductionPolicy,
    _samples,
    _ScalarIndex,
    _TokenRuns,
)


class _GraphFeatureSpec(_ReductionPolicy):
    """Bind graph owners and their scalar feature to one document."""

    document: Name
    targets: tuple[Name, ...]
    measure: Literal["length", "type-frequency"] | Lexicon | TokenFeatureTrack = "length"
    eligibility: Literal["lexical-tokens", "all-tokens"] = "lexical-tokens"
    reducer: _Reducer = "mean"

    @model_validator(mode="after")
    def check_selection(self) -> Self:
        if len(set(self.targets)) != len(self.targets):
            raise ValueError("duplicate graph target")
        if isinstance(self.measure, TokenFeatureTrack):
            if self.measure.document != self.document:
                raise ValueError("feature track belongs to a different document")
        elif self.reducer == "weighted-mean":
            raise ValueError("weighted mean requires a supplied token track")
        return self


class EvidenceFeatureSpec(_GraphFeatureSpec):
    """Select ordered graph owners and the scalar measure to aggregate over their evidence."""

    schema_version: Literal["storymodel.evidence-feature-spec/v1"] = (
        "storymodel.evidence-feature-spec/v1"
    )


type _Family = Literal["situation", "row", "scene", "recall", "detail"]


class FeatureOwner(Model):
    """A graph occurrence and the text and token coordinates of its own evidence."""

    target: Name
    family: _Family
    evidence: tuple[Support, ...]
    token_ranges: _TokenRuns


class EvidenceFeatureRow(Model):
    """One graph owner's original citations, deduplicated token ranges and reduction."""

    target: Name
    kind: Literal["situation", "unit", "detail"]
    evidence: tuple[Support, ...]
    token_ranges: _TokenRuns
    eligible: int
    observed: int
    status: WindowStatus | Literal["no-overlapping-tokens"]
    value: FiniteFloat | None


class EvidenceFeatureResult(Model):
    """The account and measure needed to replay every measured graph owner."""

    schema_version: Literal["storymodel.evidence-features/v1"] = "storymodel.evidence-features/v1"
    account_sha256: Digest
    spec: EvidenceFeatureSpec
    samples: tuple[MeasuredSurfaceSample | SurfaceSample, ...]
    rows: tuple[EvidenceFeatureRow, ...]


def _token_runs(evidence: tuple[Support, ...], starts: list[int], ends: list[int]) -> _TokenRuns:
    runs: list[tuple[int, int]] = []
    for span in sorted((s for support in evidence for s in support.spans), key=lambda s: s.start):
        lo, hi = bisect_right(ends, span.start), bisect_left(starts, span.end)
        if lo == hi:
            continue
        if runs and lo <= runs[-1][1]:
            runs[-1] = runs[-1][0], max(hi, runs[-1][1])
        else:
            runs.append((lo, hi))
    return tuple(runs)


def _graph_inputs(
    account: SupportedAccount,
    spec: _GraphFeatureSpec,
) -> tuple[tuple[SurfaceSample, ...], tuple[FeatureOwner, ...]]:
    document = next((d for d in account.documents if d.id == spec.document), None)
    if document is None:
        raise ValueError("feature document is outside the supplied account")
    samples: tuple[SurfaceSample, ...]
    if isinstance(spec.measure, TokenFeatureTrack):
        samples = _measured_samples(document, spec.measure, spec.eligibility)
    else:
        samples = _samples(document, spec.measure)
    owners: dict[str, tuple[_Family, tuple[AnySupport, ...]]] = {}
    owners.update((s.id, ("situation", s.evidence)) for s in account._situations())
    owners.update((u.id, (u.kind, (u.support,))) for u in account.units)
    owners.update((d.id, ("detail", (d.support,))) for d in account.details)
    starts = [s.span.start for s in samples]
    ends = [s.span.end for s in samples]
    members = []
    for target in spec.targets:
        if target not in owners:
            raise ValueError("unknown situation, unit or detail in the supplied account")
        kind, original = owners[target]
        supports = text_evidence(original)
        if any(s.document != document.id for s in supports):
            raise ValueError("all target evidence must belong to the selected document")
        runs = _token_runs(supports, starts, ends)
        members.append(
            FeatureOwner(target=target, family=kind, evidence=supports, token_ranges=runs)
        )
    return samples, tuple(members)


def evidence_features(
    account: SupportedAccount, spec: EvidenceFeatureSpec
) -> EvidenceFeatureResult:
    """Score graph-owned evidence using each overlapping token once, in document coordinates."""
    account = validate_supported_account(account)
    spec = _validate_instance(EvidenceFeatureSpec, spec)
    samples, members = _graph_inputs(account, spec)
    index = _ScalarIndex(samples, spec.reducer)
    rows = []
    for member in members:
        reduced = index.reduce(member.token_ranges, spec, member.target)
        rows.append(
            EvidenceFeatureRow(
                target=member.target,
                kind=member.family if member.family in ("situation", "detail") else "unit",
                evidence=member.evidence,
                token_ranges=member.token_ranges,
                eligible=reduced.eligible,
                observed=reduced.observed,
                status=reduced.status if member.token_ranges else "no-overlapping-tokens",
                value=reduced.value,
            )
        )
    return EvidenceFeatureResult(
        account_sha256=digest(account.model_dump(mode="json")),
        spec=spec,
        samples=samples,
        rows=tuple(rows),
    )
