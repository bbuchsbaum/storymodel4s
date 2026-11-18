"""Derive a source-wide story summary only from an attributed caller title."""

from __future__ import annotations

from typing import Literal
from unicodedata import category

from pydantic import Field, model_validator

from ._base import Digest, Model, Name, _validate_instance
from .model import Span, Support
from .rich_account import SupportedAccount, require_text_account
from .segment_summaries import StatedSummary
from .serialization import digest
from .source_transitions import (
    SourceProjection,
    SourceProjectionPolicy,
    _project_source_and_supports,
)
from .summary_resolution import (
    DeterminedSummary,
    SummaryBundle,
    SummaryProposal,
    SummaryResolutionRequest,
    SummaryResolutionResult,
    _resolve_summaries,
)

TITLE_RULE = "title-rule-v1"
NO_TITLE: Literal["no-title"] = "no-title"
TITLE_UNESTABLISHED: Literal["title-provenance-unrecorded"] = "title-provenance-unrecorded"


class StoryTitleRequest(Model):
    """A snapshot-bound caller title and the actual source-wide segment it may describe."""

    schema_version: Literal["storymodel.story-title-request/v1"] = (
        "storymodel.story-title-request/v1"
    )
    account_sha256: Digest
    document: Name
    root: Name
    title: str | None = None
    title_origin: Name | None = None
    projection: SourceProjectionPolicy = Field(
        default_factory=lambda: SourceProjectionPolicy(recipe="account-source-layers/v3")
    )

    @model_validator(mode="after")
    def attributed_title(self) -> StoryTitleRequest:
        if self.title_origin is None:
            return self
        if not self.title_origin.strip() or not self.title or not self.title.strip():
            raise ValueError("a caller-supplied title requires both a name and its origin")
        title = self.title.strip()
        if (
            len(title.encode("utf-16-le")) > 400
            or "/" in title
            or "\\" in title
            or any(category(c) in {"Cc", "Zl", "Zp"} for c in title)
        ):
            raise ValueError(
                "caller-supplied title must be a single name of at most 200 UTF-16 units"
            )
        return self

    @classmethod
    def for_source(
        cls,
        source: SupportedAccount,
        *,
        document: str,
        root: str,
        title: str | None = None,
        title_origin: str | None = None,
        projection: SourceProjectionPolicy | None = None,
    ) -> StoryTitleRequest:
        """Prepare a title request against one exact source snapshot and declared root."""
        checked = require_text_account(source)
        request = cls(
            account_sha256=digest(checked.model_dump(mode="json")),
            document=document,
            root=root,
            title=title,
            title_origin=title_origin,
            projection=projection or SourceProjectionPolicy(recipe="account-source-layers/v3"),
        )
        _scope(checked, request)
        return request


class StoryTitleOutcome(Model):
    """The derived title summary or a non-promoting abstention with its exact scope."""

    schema_version: Literal["storymodel.story-title/v1"] = "storymodel.story-title/v1"
    account_sha256: Digest
    request_sha256: Digest
    document: Name
    root: Name
    coverage: Literal["covered", "abstained"]
    abstention_reason: Literal["no-title", "title-provenance-unrecorded"] | None = None
    resolution: SummaryResolutionResult

    @model_validator(mode="after")
    def coherent(self) -> StoryTitleOutcome:
        catalog = self.projection.policy.summaries
        if (
            self.projection.account_sha256 != self.account_sha256
            or catalog is None
            or self.root not in catalog.entries
        ):
            raise ValueError("title result must describe a segment in its source projection")
        covered = self.coverage == "covered"
        if covered != (self.abstention_reason is None) or covered != (self.summary is not None):
            raise ValueError("title coverage differs from its reason or emitted summary")
        return self

    @property
    def projection(self) -> SourceProjection:
        """Expose the single serialized v4 projection retained by the shared resolver."""
        return self.resolution.projection

    @property
    def summary(self) -> StatedSummary | None:
        """Expose the root's accepted summary without duplicating it in the result wire form."""
        catalog = self.projection.policy.summaries
        if catalog is None:
            raise ValueError("story title resolution lacks its summary catalog")
        value = catalog.entries[self.root]
        return value if isinstance(value, StatedSummary) else None


def _scope(source: SupportedAccount, request: StoryTitleRequest) -> tuple[Support, ...]:
    """Require a real whole-document root and return its independent full-document citation."""
    projection, supports = _project_source_and_supports(source, request.projection)
    if request.account_sha256 != projection.account_sha256:
        raise ValueError("story title request belongs to another account snapshot")
    document = next((item for item in source.documents if item.id == request.document), None)
    if document is None or document.side != "source":
        raise ValueError("story title requires an actual source document")
    node = next((item for item in projection.nodes if item.anchor == request.root), None)
    if node is None or node.kind != "segment":
        raise ValueError("story title requires an actual source segment")
    if node.parent is not None:
        raise ValueError("story title requires the root segment, not a child scope")
    evidence = supports[request.root]
    if not evidence or any(item.document != document.id for item in evidence):
        raise ValueError("story title root must not cross or leave its source document")
    encoded = document.text.encode("utf-16-le")
    length = len(encoded) // 2
    end = 0
    for span in sorted((span for item in evidence for span in item.spans), key=lambda s: s.start):
        if encoded[2 * end : 2 * span.start].decode("utf-16-le").strip():
            raise ValueError("story title root leaves source content outside its scope")
        end = max(end, span.end)
    if not length or encoded[2 * end :].decode("utf-16-le").strip():
        raise ValueError("story title root leaves source content outside its scope")
    return (Support(document=document.id, spans=(Span(start=0, end=length),)),)


def derive_story_title(source: SupportedAccount, request: StoryTitleRequest) -> StoryTitleOutcome:
    """Apply the one deterministic title rule, then delegate acceptance to the shared resolver."""
    checked = require_text_account(source)
    checked_request = _validate_instance(StoryTitleRequest, request)
    evidence = _scope(checked, checked_request)

    request_sha = digest(checked_request.model_dump(mode="json"))
    proposal: SummaryProposal | None = None
    determined: dict[str, DeterminedSummary] = {}
    reason: Literal["no-title", "title-provenance-unrecorded"] | None = None
    if checked_request.title is None or not checked_request.title.strip():
        reason = NO_TITLE
    elif checked_request.title_origin is None:
        reason = TITLE_UNESTABLISHED
    else:
        established = checked_request.title.strip()
        # A deterministic ID ties the source proposal to the retained request without allowing a
        # filename, document key, or unestablished title to become output text.
        call = "title-" + request_sha
        proposal = SummaryProposal(
            call=call,
            provider="caller",
            model="title-rule",
            version="v1",
            text=established,
            evidence=evidence,
        )
        determined[checked_request.root] = DeterminedSummary(
            text=established,
            rule=TITLE_RULE,
            basis=checked_request.title_origin,
        )
    bundle = SummaryBundle(proposals=() if proposal is None else (proposal,))
    resolver_request = SummaryResolutionRequest(
        account_sha256=checked_request.account_sha256,
        bundles={checked_request.root: bundle},
        projection=checked_request.projection,
    )
    resolution = _resolve_summaries(checked, resolver_request, determined=determined)
    return StoryTitleOutcome(
        account_sha256=checked_request.account_sha256,
        request_sha256=request_sha,
        document=checked_request.document,
        root=checked_request.root,
        coverage="covered" if reason is None else "abstained",
        abstention_reason=reason,
        resolution=resolution,
    )


def verify_story_title(
    source: SupportedAccount, request: StoryTitleRequest, result: StoryTitleOutcome
) -> StoryTitleOutcome:
    """Replay title preparation and shared resolution rather than trusting a saved artifact."""
    checked = _validate_instance(StoryTitleOutcome, result)
    expected = derive_story_title(source, request)
    if checked != expected:
        raise ValueError("story title result differs from source or request")
    return expected
