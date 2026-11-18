"""Account-bound, evidence-backed summaries for narrative segments."""

from collections.abc import Mapping
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, Field, field_validator, model_validator

from ._base import Digest, Model, Name, _validate_instance
from .chronology import EpistemicStatus
from .claim_basis import ClaimCredence, canonical_premises, validate_claim_basis
from .model import AnySupport
from .rich_account import (
    RichAccount,
    SupportedAccount,
    _validate_citations,
    validate_supported_account,
)
from .serialization import digest


def _nonblank_summary_text(text: str) -> str:
    if not text.strip():
        raise ValueError("summary text must not be whitespace only")
    return text


type SummaryText = Annotated[
    Name,
    AfterValidator(_nonblank_summary_text),
]


class SummaryAlternative(Model):
    """A rival segment description remains inspectable after one summary is selected."""

    text: SummaryText
    credence: ClaimCredence = ClaimCredence()


class StatedSummary(Model):
    """One selected segment description with its evidence, provenance, and rival readings."""

    kind: Literal["stated"] = "stated"
    text: SummaryText
    status: EpistemicStatus
    evidence: tuple[AnySupport, ...] = ()
    premises: tuple[Name, ...] = ()
    origin: Name
    procedure: Name
    adjudicator: Name | None = None
    credence: ClaimCredence = ClaimCredence()
    alternatives: tuple[SummaryAlternative, ...] = ()

    @field_validator("premises")
    @classmethod
    def order_premises(cls, premises: tuple[str, ...]) -> tuple[str, ...]:
        return canonical_premises(premises)

    @model_validator(mode="after")
    def attributed(self) -> Self:
        validate_claim_basis(
            status=self.status,
            evidence=self.evidence,
            premises=self.premises,
            adjudicator=self.adjudicator,
            subject="summary",
        )
        alternatives = tuple(alternative.text for alternative in self.alternatives)
        if len(set(alternatives)) != len(alternatives):
            raise ValueError("duplicate summary alternative")
        if self.text in alternatives:
            raise ValueError("selected summary repeats an alternative")
        return self


class SummaryGap(Model):
    """A typed derivation-state explains why a segment has no stated summary."""

    kind: Literal["unsummarized"] = "unsummarized"
    reason: Literal["not-proposed", "not-accepted", "not-emitted"]


type SegmentSummary = Annotated[
    StatedSummary | SummaryGap,
    Field(discriminator="kind", json_schema_extra={"required": ["kind"]}),
]


class SegmentSummaries(Model):
    """Bind a sparse summary catalog to the exact account that supports its claims."""

    schema_version: Literal["storymodel.segment-summaries/v1"] = "storymodel.segment-summaries/v1"
    account_sha256: Digest
    entries: dict[Name, SegmentSummary]

    @classmethod
    def for_account(
        cls, account: SupportedAccount, entries: Mapping[str, SegmentSummary]
    ) -> "SegmentSummaries":
        """Create a snapshot-bound catalog, revalidating its claims before returning it."""
        checked = validate_supported_account(account)
        result = cls(account_sha256=digest(checked.model_dump(mode="json")), entries=dict(entries))
        return _validate_instance(cls, result)

    def _check_projection(
        self, account: SupportedAccount, account_sha256: Digest, segment_ids: set[str]
    ) -> None:
        """Called with revalidated account and catalog and actual derived segments."""
        if self.account_sha256 != account_sha256:
            raise ValueError("segment summaries belong to another account snapshot")
        if any(segment not in segment_ids for segment in self.entries):
            raise ValueError("segment summary requires an existing segment")

        stated = tuple(
            summary for summary in self.entries.values() if isinstance(summary, StatedSummary)
        )
        _validate_citations(
            account, (support for summary in stated for support in summary.evidence), "source"
        )

        upstream = {situation.id for situation in account._situations()} | {
            relation.id for relation in account.relations
        }
        if isinstance(account, RichAccount):
            upstream.update(relation.id for relation in account.temporal_relations)
            upstream.update(circumstance.id for circumstance in account.circumstances)
        if any(premise not in upstream for summary in stated for premise in summary.premises):
            raise ValueError("summary cites an unknown upstream claim")
