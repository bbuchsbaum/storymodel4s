"""Bind historical Scala summary claims to actual Python source-segment occurrences."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from hashlib import sha256
from typing import Literal

from pydantic import Field

from ._base import Digest, Model, Name, _validate_instance
from .model import Span, Support
from .rich_account import SupportedAccount, require_text_account
from .scala_text_model import (
    ScalaClaimMeta,
    ScalaSegment,
    ScalaStated,
    ScalaTextModel,
    parse_scala_text_model,
)
from .segment_summaries import SegmentSummaries, SegmentSummary, StatedSummary
from .serialization import digest
from .source_transitions import (
    SourceProjection,
    SourceProjectionPolicy,
    _project_source_and_supports,
    project_source,
)

type SummaryRequestVersion = Literal[
    "storymodel.scala-summary-import-request/v1",
    "storymodel.scala-summary-import-request/v2",
    "storymodel.scala-summary-import-request/v3",
    "storymodel.scala-summary-import-request/v4",
    "storymodel.scala-summary-import-request/v5",
]


class ScalaSummaryImportRequest(Model):
    """Pin both input snapshots and any explicit occurrence correspondences."""

    schema_version: SummaryRequestVersion = "storymodel.scala-summary-import-request/v1"
    account_sha256: Digest
    archive_sha256: Digest
    document: Name
    bindings: dict[Name, Name] = Field(default_factory=dict)
    projection: SourceProjectionPolicy = Field(
        default_factory=lambda: SourceProjectionPolicy(recipe="account-source-layers/v3")
    )

    @classmethod
    def for_source(
        cls,
        source: SupportedAccount,
        archive: bytes,
        *,
        document: str,
        bindings: Mapping[str, str] | None = None,
        projection: SourceProjectionPolicy | None = None,
        bind_recovered_premises: bool = False,
    ) -> ScalaSummaryImportRequest:
        """Declare the target document; supplied bindings must pass the same geometry checks."""
        checked = require_text_account(source)
        version: SummaryRequestVersion = "storymodel.scala-summary-import-request/v1"
        if bind_recovered_premises:
            version = (
                "storymodel.scala-summary-import-request/v5"
                if any(e.qualifiers is not None for e in checked.events)
                else "storymodel.scala-summary-import-request/v4"
            )
        return cls(
            schema_version=version,
            account_sha256=digest(checked.model_dump(mode="json")),
            archive_sha256=sha256(archive).hexdigest(),
            document=document,
            bindings=dict(bindings or {}),
            projection=projection or SourceProjectionPolicy(recipe="account-source-layers/v3"),
        )


type BasisGap = Literal[
    "unbound-premises", "unknown-adjudicator", "no-direct-evidence", "empty-evidence-span"
]


type ImportStatus = (
    BasisGap
    | Literal[
        "imported",
        "already-present",
        "existing-summary-conflict",
        "unmatched",
        "ambiguous",
    ]
)


class ImportedSegment(Model):
    """Keep the original claims inspectable even when they cannot contribute to scoring."""

    segment: ScalaSegment
    target: Name | None
    matching: Literal["unique-support", "explicit"] | None
    status: ImportStatus


class ScalaSummaryImportResult(Model):
    """The projection consumed by inference and one accountable outcome per archive segment."""

    schema_version: Literal[
        "storymodel.scala-summary-import/v1", "storymodel.scala-summary-import/v2"
    ] = "storymodel.scala-summary-import/v1"
    archive_version: Name
    archive_sha256: Digest
    request_sha256: Digest
    story_id: Name
    document: Name
    segments: tuple[ImportedSegment, ...]
    projection: SourceProjection


type Intervals = tuple[tuple[int, int], ...]


def _intervals(pairs: Iterable[tuple[int, int]]) -> Intervals:
    """Exact coverage in one edition, independent of how its producer divided touching spans."""
    merged: list[tuple[int, int]] = []
    empty: list[tuple[int, int]] = []
    for start, end in sorted(pairs):
        if start == end:
            # Scala can record an empty span even inside another span. Keep that distinction.
            empty.append((start, end))
        elif merged and start <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(merged[-1][1], end)
        else:
            merged.append((start, end))
    return tuple(merged + empty)


def _matched_ancestors(parents: dict[str, str | None], matched: set[str]) -> dict[str, str | None]:
    """Nearest matched ancestor, skipping unpaired levels in either primary hierarchy."""
    cache: dict[str, str | None] = {}
    for key in matched:
        path = [key]
        parent = parents[key]
        while parent is not None and parent not in matched:
            if parent in cache:
                parent = cache[parent]
                break
            path.append(parent)
            parent = parents[parent]
        for item in path:
            cache[item] = parent
    return cache


def _bind(
    model: ScalaTextModel,
    request: ScalaSummaryImportRequest,
    projection: SourceProjection,
    supports: dict[str, tuple[Support, ...]],
) -> tuple[dict[str, str], set[str]]:
    python_keys: dict[str, Intervals] = {}
    for node in projection.nodes:
        values = supports[node.anchor]
        if (
            node.kind == "segment"
            and values
            and all(s.document == request.document for s in values)
        ):
            python_keys[node.anchor] = _intervals(
                (span.start, span.end) for s in values for span in s.spans
            )
    targets: dict[Intervals, list[str]] = defaultdict(list)
    for anchor, key in python_keys.items():
        targets[key].append(anchor)
    archived: dict[Intervals, list[str]] = defaultdict(list)
    for segment in model.segments.values():
        archived[_intervals((s.start, s.end) for s in segment.support)].append(segment.id)
    bound = dict(request.bindings)
    if bound.keys() - model.segments.keys() or len(set(bound.values())) != len(bound):
        raise ValueError("archive bindings must identify distinct existing segment occurrences")
    ambiguous: set[str] = set()
    for geometry, old_ids in archived.items():
        candidates = targets.get(geometry, [])
        for old in old_ids:
            if old in bound:
                if python_keys.get(bound[old]) != geometry:
                    raise ValueError(
                        "explicit segment binding disagrees with source document or exact support"
                    )
            elif len(old_ids) == 1 and len(candidates) == 1:
                bound[old] = candidates[0]
            elif candidates:
                ambiguous.add(old)
    # The induced primary tree on matched occurrences must agree in both directions.
    old_up = _matched_ancestors(
        {s.id: s.primary_parent for s in model.segments.values()}, set(bound)
    )
    new_up = _matched_ancestors({n.anchor: n.parent for n in projection.nodes}, set(bound.values()))
    for old, new in bound.items():
        parent = old_up[old]
        if (None if parent is None else bound[parent]) != new_up[new]:
            raise ValueError("segment bindings disagree about primary ancestry")
    return bound, ambiguous


def recovered_basis(
    meta: ScalaClaimMeta, document: str, claim_ids: Mapping[str, str]
) -> tuple[tuple[Support, ...], tuple[str, ...], BasisGap | None]:
    """Translate a claim only when its complete cited basis can travel with it."""
    if meta.status == "human-adjudicated":
        return (), (), "unknown-adjudicator"
    upstream = {p for e in meta.evidence for p in e.upstream}
    if any(p not in claim_ids for p in upstream) or (
        not upstream
        and meta.status
        in (
            "structurally-derived",
            "world-knowledge-inferred",
            "linguistically-entailed",
        )
    ):
        return (), (), "unbound-premises"
    supports = []
    for evidence in meta.evidence:
        if evidence.spans:
            if any(s.start == s.end for s in evidence.spans):
                return (), (), "empty-evidence-span"
            coordinates = _intervals((s.start, s.end) for s in evidence.spans)
            supports.append(
                Support(
                    document=document, spans=tuple(Span(start=a, end=b) for a, b in coordinates)
                )
            )
    if not supports and (not upstream or meta.status == "surface-explicit"):
        return (), (), "no-direct-evidence"
    return tuple(supports), tuple(sorted({claim_ids[p] for p in upstream})), None


def _transfer(
    segment: ScalaSegment,
    document: str,
    archive_sha: str,
    claim_ids: Mapping[str, str],
) -> tuple[SegmentSummary | None, ImportStatus]:
    claim = segment.summary
    if not isinstance(claim, ScalaStated):
        return claim, "imported"
    supports, premises, gap = recovered_basis(claim.meta, document, claim_ids)
    if gap is not None:
        return None, gap
    return StatedSummary(
        text=claim.text,
        status=claim.meta.status,
        evidence=supports,
        premises=premises,
        origin=f"scala:{archive_sha}:{claim.meta.id}",
        procedure="scala-summary-import/v2" if premises else "scala-summary-import/v1",
        credence=claim.meta.credence,
        alternatives=claim.alternatives,
    ), "imported"


def import_scala_summaries(
    source: SupportedAccount, archive: bytes, request: ScalaSummaryImportRequest | None = None
) -> ScalaSummaryImportResult:
    """Import grounded summaries and typed gaps; retain every untransferred record."""
    checked = require_text_account(source)
    account_sha = digest(checked.model_dump(mode="json"))
    archive_sha = sha256(archive).hexdigest()
    claim_ids: dict[str, str] = {}
    recovered_targets: dict[str, str] | None = None
    if request is not None:
        request = _validate_instance(ScalaSummaryImportRequest, request)
        if (request.account_sha256, request.archive_sha256) != (account_sha, archive_sha):
            raise ValueError(
                "Scala summary import request belongs to a different account or archive"
            )
        if request.schema_version != "storymodel.scala-summary-import-request/v1":
            # Reconstruct the owners from the same bytes before allowing an archived
            # claim ID to resolve. Coincident text coordinates cannot establish ownership.
            from .scala_source_import import SUMMARY_REPLAY, _import_source

            recovered = _import_source(
                archive,
                checked.export_permission,
                SUMMARY_REPLAY[request.schema_version],
            )
            if recovered.account != checked or request.document != recovered.summaries.document:
                raise ValueError(
                    "archive premises require the exact reconstructed source account and document"
                )
            default_projection = request.projection == SourceProjectionPolicy(
                recipe="account-source-layers/v3"
            )
            if (
                default_projection
                or request.projection.hierarchy == recovered.summaries.projection.policy.hierarchy
            ):
                recovered_targets = {
                    row.segment.id: row.target
                    for row in recovered.summaries.segments
                    if row.target is not None
                }
                if any(
                    recovered_targets.get(key) != target for key, target in request.bindings.items()
                ):
                    raise ValueError(
                        "explicit binding disagrees with the recovered segment occurrence"
                    )
            if default_projection:
                # Recover primary memberships even for segments with identical spans.
                return recovered.summaries.model_copy(
                    update={"request_sha256": digest(request.model_dump(mode="json"))}
                )
            claim_ids = recovered.bindings._summary_premises()
    model = parse_scala_text_model(archive)
    documents = [
        d.id for d in checked.documents if d.side == "source" and d.text == model.canonical_text
    ]
    if request is None:
        if len(documents) != 1:
            raise ValueError(
                "import requires exactly one matching source document or an explicit document ID"
            )
        request = ScalaSummaryImportRequest(
            account_sha256=account_sha, archive_sha256=archive_sha, document=documents[0]
        )
    if request.document not in documents:
        raise ValueError("selected source document differs from the Scala canonical edition")
    base, supports = _project_source_and_supports(checked, request.projection)
    if recovered_targets is None:
        bound, ambiguous = _bind(model, request, base, supports)
    else:
        bound, ambiguous = recovered_targets, set()
    return _apply_summary_bindings(
        checked,
        model,
        request,
        bound,
        ambiguous,
        claim_ids,
        recovered_primary=recovered_targets is not None,
    )


def _apply_summary_bindings(
    checked: SupportedAccount,
    model: ScalaTextModel,
    request: ScalaSummaryImportRequest,
    bound: dict[str, str],
    ambiguous: set[str],
    claim_ids: Mapping[str, str],
    *,
    recovered_primary: bool = False,
) -> ScalaSummaryImportResult:
    """Apply proven occurrence bindings from either an external or archive-built hierarchy."""
    account_sha, archive_sha = request.account_sha256, request.archive_sha256
    prior = request.projection.summaries
    entries = dict(prior.entries) if prior is not None else {}
    rows = []
    for old, segment in sorted(model.segments.items()):
        target = bound.get(old)
        matching: Literal["unique-support", "explicit"] | None = None
        status: ImportStatus
        if target is None:
            status = "ambiguous" if old in ambiguous else "unmatched"
        else:
            matching = (
                "explicit" if recovered_primary or old in request.bindings else "unique-support"
            )
            summary, status = _transfer(segment, request.document, archive_sha, claim_ids)
            if summary is not None:
                if target in entries:
                    status = (
                        "already-present"
                        if entries[target] == summary
                        else "existing-summary-conflict"
                    )
                else:
                    entries[target] = summary
        rows.append(
            ImportedSegment(segment=segment, target=target, matching=matching, status=status)
        )
    catalog = SegmentSummaries(account_sha256=account_sha, entries=entries)
    projection = project_source(checked, request.projection.with_summaries(catalog))
    return ScalaSummaryImportResult(
        schema_version="storymodel.scala-summary-import/v2"
        if request.schema_version != "storymodel.scala-summary-import-request/v1"
        else "storymodel.scala-summary-import/v1",
        archive_version=model.schema_version,
        archive_sha256=archive_sha,
        request_sha256=digest(request.model_dump(mode="json")),
        story_id=model.story_id,
        document=request.document,
        segments=tuple(rows),
        projection=projection,
    )


def verify_scala_summary_import(
    source: SupportedAccount,
    archive: bytes,
    result: ScalaSummaryImportResult,
    request: ScalaSummaryImportRequest | None = None,
) -> ScalaSummaryImportResult:
    """Replay matching, archival evidence and the full projection from both original snapshots."""
    checked = _validate_instance(ScalaSummaryImportResult, result)
    expected = import_scala_summaries(source, archive, request)
    if checked != expected:
        raise ValueError("saved Scala summary import differs from replay")
    return expected
