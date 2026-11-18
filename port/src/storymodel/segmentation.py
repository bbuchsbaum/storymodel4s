"""Select nested sentence segments from scored gaps and group existing narrative occurrences."""

from bisect import bisect_right
from typing import Annotated, Literal, Self

from pydantic import Field, FiniteFloat, model_validator

from ._base import Digest, Model, _validate_instance
from .boundary_scores import BoundaryRequest, BoundaryResult, _score_sentences
from .hierarchy import (
    HierarchyGroup,
    HierarchyRef,
    HierarchyResult,
    HierarchySpec,
    SituationMembership,
    build_hierarchy,
)
from .model import Span, Support
from .rich_account import SupportedAccount
from .serialization import digest


class SegmentRule(Model):
    """Select cuts at or above the threshold on one scoring level."""

    level: Annotated[int, Field(ge=0)]
    threshold: FiniteFloat
    kind: Literal["scene", "episode", "arc"]


class HierarchyAttachment(Model):
    """Request a primary tree over existing anchors, respecting declared memberships."""

    memberships: tuple[SituationMembership, ...] = ()


class SegmentationRequest(Model):
    """Declared fine-to-coarse selection rules and treatment of unscored gaps."""

    schema_version: Literal["storymodel.segmentation-request/v1"] = (
        "storymodel.segmentation-request/v1"
    )
    scoring: BoundaryRequest
    rules: Annotated[tuple[SegmentRule, ...], Field(min_length=1)]
    unscored: Literal["join", "error"]
    hierarchy: HierarchyAttachment | None = None

    @model_validator(mode="after")
    def check_levels(self) -> Self:
        levels = [r.level for r in self.rules]
        if levels != sorted(set(levels)):
            raise ValueError("selection levels must be distinct and increasing from fine to coarse")
        if set(levels) - {score.level for score in self.scoring.levels}:
            raise ValueError("selection requires a configured score at each requested level")
        return self


class SentenceRange(Model):
    """Half-open sentence ordinals in the result's document axis."""

    start: int
    stop: int


class SegmentPartition(Model):
    """Why each gap cut or joined and the resulting ordered ranges at one level."""

    rule: SegmentRule
    decisions: tuple[
        Literal["threshold-cut", "coarser-cut", "below-threshold", "unscored-join"], ...
    ]
    segments: tuple[SentenceRange, ...]


class SegmentationResult(Model):
    """Retain all candidate scores together with the selected segments and optional tree."""

    schema_version: Literal["storymodel.segmentation/v1"] = "storymodel.segmentation/v1"
    request_sha256: Digest
    boundaries: BoundaryResult
    sentences: tuple[Span, ...]
    partitions: tuple[SegmentPartition, ...]
    hierarchy: HierarchyResult | None


def _partitions(
    req: SegmentationRequest, scores: BoundaryResult, sentence_count: int
) -> tuple[SegmentPartition, ...]:
    positions = {r.level: i for i, r in enumerate(req.scoring.levels)}
    inherited: set[int] = set()
    partitions = []
    for rule in reversed(req.rules):
        decisions: list[
            Literal["threshold-cut", "coarser-cut", "below-threshold", "unscored-join"]
        ] = []
        cuts = []
        for i, gap in enumerate(scores.gaps):
            score = gap.scores[positions[rule.level]]
            if score.raw_score is None and req.unscored == "error":
                raise ValueError(
                    f"unscored gap after sentence {i} at level {rule.level}: {score.status}"
                )
            if score.raw_score is not None and score.raw_score >= rule.threshold:
                decisions.append("threshold-cut")
            elif i in inherited:
                decisions.append("coarser-cut")
            elif score.raw_score is None:
                decisions.append("unscored-join")
                continue
            else:
                decisions.append("below-threshold")
                continue
            cuts.append(i + 1)
            inherited.add(i)
        ends = [0, *cuts, sentence_count] if sentence_count else []
        partitions.append(
            SegmentPartition(
                rule=rule,
                decisions=tuple(decisions),
                segments=tuple(SentenceRange(start=a, stop=b) for a, b in zip(ends, ends[1:])),
            )
        )
    return tuple(reversed(partitions))


def _attach(
    account: SupportedAccount,
    attachment: HierarchyAttachment,
    scores: BoundaryResult,
    sentences: tuple[Span, ...],
    partitions: tuple[SegmentPartition, ...],
) -> HierarchyResult:
    # Resolve mandatory parents and verify declared semantic memberships before adding groups.
    base = HierarchySpec(account_sha256=scores.account_sha256, memberships=attachment.memberships)
    forest = build_hierarchy(
        account,
        base.model_copy(
            update={
                "completeness": "partial",
                "reason": "Resolve existing occurrence roots for segmentation",
            }
        ),
    )
    fine = partitions[0].segments
    starts = [sentences[s.start].start for s in fine]
    members: list[list[HierarchyRef]] = [[] for _ in fine]
    for node in forest.nodes:
        if node.parent is not None:
            continue
        spans: list[Span] = []
        for support in node.evidence:
            if not isinstance(support, Support) or support.document != scores.document:
                raise ValueError(
                    f"existing root {node.anchor} has evidence outside the segmented document"
                )
            spans.extend(support.spans)
        lo, hi = min(s.start for s in spans), max(s.end for s in spans)
        position = bisect_right(starts, lo) - 1
        if position < 0 or hi > sentences[fine[position].stop - 1].end:
            raise ValueError(f"existing root {node.anchor} does not fit a single finest segment")
        members[position].append(HierarchyRef(kind="anchor", key=node.anchor))

    groups = []
    previous: list[tuple[int, HierarchyRef]] = []
    for i, partition in enumerate(partitions):
        if i:
            members = [[] for _ in partition.segments]
            parent = 0
            for start, ref in previous:
                while start >= partition.segments[parent].stop:
                    parent += 1
                members[parent].append(ref)
        previous = []
        for segment, children in zip(partition.segments, members, strict=True):
            if not children:
                raise ValueError(
                    f"segment [{segment.start}, {segment.stop}) contains no existing occurrence"
                )
            key = f"level-{partition.rule.level}/{segment.start}-{segment.stop}"
            groups.append(
                HierarchyGroup(key=key, kind=partition.rule.kind, members=tuple(children))
            )
            previous.append((segment.start, HierarchyRef(kind="group", key=key)))
    if previous:
        groups.append(
            HierarchyGroup(key="story", kind="story", members=tuple(ref for _, ref in previous))
        )
    return build_hierarchy(account, base.model_copy(update={"groups": tuple(groups)}))


def segment_boundaries(
    account: SupportedAccount, request: SegmentationRequest
) -> SegmentationResult:
    """Compute candidate scores once, select nested cuts, and optionally attach checked anchors."""
    checked = _validate_instance(SegmentationRequest, request)
    scores, sentences = _score_sentences(account, checked.scoring)
    partitions = _partitions(checked, scores, len(sentences))
    tree = (
        _attach(account, checked.hierarchy, scores, sentences, partitions)
        if checked.hierarchy
        else None
    )
    return SegmentationResult(
        request_sha256=digest(checked.model_dump(mode="json")),
        boundaries=scores,
        sentences=sentences,
        partitions=partitions,
        hierarchy=tree,
    )


def verify_segmentation(
    account: SupportedAccount, request: SegmentationRequest, result: SegmentationResult
) -> None:
    """Recompute the selection and optional attachment from the original account and policy."""
    actual = _validate_instance(SegmentationResult, result)
    if segment_boundaries(account, request) != actual:
        raise ValueError("segmentation differs from the replayed account and specification")
