"""Changes between situations in discourse order on a declared text or playback axis."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from functools import cache
from typing import Literal

from ._base import Digest, Model, Name, _validate_instance
from ._coordinates import tick
from .boundary_scores import BoundaryRequest, BoundaryResult, boundary_scores
from .chronology import TemporalPolicy, TemporalRow
from .chronology_workflow import temporal_table
from .hierarchy import _union
from .model import AnySupport, Evidence, Side, Support, acyclic, support_origin
from .rich_account import SupportedAccount, _validate_citations, validate_supported_account
from .serialization import digest


class EntityMembership(Model):
    """An evidenced member-to-group declaration used to expand the observed cast."""

    member: Name
    group: Name
    evidence: Evidence
    origin: Name


class TrajectoryRequest(Model):
    """Choose one evidence axis and declare which participant inventories were checked."""

    schema_version: Literal["storymodel.trajectory-request/v1"] = "storymodel.trajectory-request/v1"
    axis: Name
    situations: tuple[Name, ...] | None = None
    cast: dict[Name, Literal["complete", "incomplete"]] = {}
    memberships: tuple[EntityMembership, ...] = ()
    temporal: TemporalPolicy = TemporalPolicy()
    boundaries: BoundaryRequest | None = None


class FlowOccurrence(Model):
    """A situation projected onto the selected axis with its exact evidence and cast."""

    situation: Name
    context: Name
    support: AnySupport
    participants: tuple[Name, ...]
    expanded: tuple[Name, ...]
    cast: Literal["complete", "incomplete", "unassessed"]


type _Transition = Literal[
    "continues", "jump-forward", "jump-backward", "simultaneous-thread-switch", "unresolved"
]


class FlowStep(Model):
    """An adjacent pair, its participant turnover, scoped temporal claims and intervening gaps."""

    source: Name
    target: Name
    tied_bounds: bool
    context_change: bool
    world_time_context: Name
    transition: _Transition
    temporal_claims: tuple[TemporalRow, ...]
    entity_turnover: float | None
    gap_indices: tuple[int, ...]


class TrajectoryResult(Model):
    """Replayable observations and steps; boundary indices address the accompanying score table."""

    schema_version: Literal["storymodel.trajectory/v1"] = "storymodel.trajectory/v1"
    account_sha256: Digest
    request_sha256: Digest
    axis: Name
    occurrences: tuple[FlowOccurrence, ...]
    steps: tuple[FlowStep, ...]
    boundaries: BoundaryResult | None

    def steps_in(self, context: str) -> tuple[FlowStep, ...]:
        """Select steps whose world-time transition is scoped to this exact context."""
        return tuple(step for step in self.steps if step.world_time_context == context)

    def step_from(self, situation: str) -> FlowStep | None:
        """Find the next step from an occurrence on the selected discourse axis."""
        return next((step for step in self.steps if step.source == situation), None)


def _bounds(support: AnySupport) -> tuple[int, int]:
    if isinstance(support, Support):
        return support.spans[0].start, support.spans[-1].end
    # Both collections are canonical and ordered. A point never contributes a duration.
    if not support.points:
        return tick(support.intervals[0].start), tick(support.intervals[-1].end)
    lo, hi = tick(support.points[0]), tick(support.points[-1])
    if support.intervals:
        lo = min(lo, tick(support.intervals[0].start))
        hi = max(hi, tick(support.intervals[-1].end))
    return lo, hi


def _occurrences(
    account: SupportedAccount, request: TrajectoryRequest, side: Side
) -> list[FlowOccurrence]:
    situations = {s.id: s for s in account._situations()}
    selected = tuple(situations) if request.situations is None else request.situations
    keys = set(selected)
    if len(keys) != len(selected) or keys - situations.keys():
        raise ValueError("trajectory requires distinct existing situations")
    if request.cast.keys() - keys:
        raise ValueError("cast declarations must refer to selected situations")
    origins = {d.id for d in account.documents if d.side == side}
    origins.update(m.id for m in account._media_sources() if m.side == side)
    entities = {e.id for e in account.entities if e.origin_source in origins}
    groups: dict[str, set[str]] = defaultdict(set)
    members: dict[str, set[str]] = defaultdict(set)
    for link in request.memberships:
        if link.group not in entities or link.member not in entities:
            raise ValueError("group and member must be existing entities on the selected side")
        groups[link.member].add(link.group)
        members[link.group].add(link.member)
    acyclic(
        ((child, parent) for child, parents in groups.items() for parent in parents),
        "entity membership",
    )
    _validate_citations(account, (e for link in request.memberships for e in link.evidence), side)

    @cache
    def expanded(entity: str) -> frozenset[str]:
        # Scala includes transitive containing groups and direct members of a participating group.
        ancestors: set[str] = set()
        pending = list(groups.get(entity, ()))
        while pending:
            parent = pending.pop()
            if parent not in ancestors:
                ancestors.add(parent)
                pending.extend(groups.get(parent, ()))
        return frozenset((entity,)).union(ancestors, members.get(entity, ()))

    result = []
    for key in selected:
        s = situations[key]
        refs = tuple(e for e in s.evidence if support_origin(e) == request.axis)
        if not refs or s.side != side:
            raise ValueError(f"selected situation {key} lacks support on the trajectory axis")
        (support,) = _union(refs)
        direct = tuple(sorted({p.entity for p in s.participants}))
        result.append(
            FlowOccurrence(
                situation=key,
                context=s.context,
                support=support,
                participants=direct,
                expanded=tuple(sorted({p for ent in direct for p in expanded(ent)})),
                cast=request.cast.get(key, "unassessed"),
            )
        )
    result.sort(key=lambda r: (*_bounds(r.support), r.situation))
    return result


def _transition(row: TemporalRow, source: str) -> _Transition:
    if row.relation == "unclear":
        return "unresolved"
    if row.relation in ("meets", "before"):
        if row.source != source:
            return "jump-backward"
        return "continues" if row.relation == "meets" else "jump-forward"
    # Stored temporal rows use the canonical direction, including reversed after/met-by.
    return "simultaneous-thread-switch"


def discourse_trajectory(account: SupportedAccount, request: TrajectoryRequest) -> TrajectoryResult:
    """Derive adjacent discourse steps on one axis from recorded casts, chronology and scores."""
    account = validate_supported_account(account)
    req = _validate_instance(TrajectoryRequest, request)
    axes = {d.id: d.side for d in account.documents}
    axes.update(
        {m.id: m.side for m in account._media_sources() if m.axis_kind == "edition-playback"}
    )
    if req.axis not in axes:
        raise ValueError("trajectory axis must be an account document or edition playback source")
    ordered = _occurrences(account, req, axes[req.axis])
    parents = {c.id: c.parent for c in account.contexts}

    @cache
    def common_context(a: str, b: str) -> str:
        path = {a}
        while (above := parents[a]) is not None:
            path.add(above)
            a = above
        while b not in path:
            above = parents[b]
            if above is None:
                raise ValueError("trajectory situations must have a common context")
            b = above
        return b

    temporal: dict[tuple[str, str, str], list[TemporalRow]] = defaultdict(list)
    for row in temporal_table(account, policy=req.temporal):
        temporal[row.context, min(row.source, row.target), max(row.source, row.target)].append(row)
    boundaries = None
    if req.boundaries is not None:
        if req.boundaries.document != req.axis:
            raise ValueError("boundary scores must use the trajectory document")
        boundaries = boundary_scores(account, req.boundaries)
    gaps = boundaries.gaps if boundaries is not None else ()
    ends = [g.left.end for g in gaps]
    starts = [g.right.start for g in gaps]
    steps = []
    for left, right in zip(ordered, ordered[1:]):
        a, b = left.situation, right.situation
        scope = common_context(left.context, right.context)
        rows = tuple(temporal.get((scope, min(a, b), max(a, b)), ()))
        transitions = {_transition(row, a) for row in rows}
        turnover = None
        if left.cast == right.cast == "complete":
            lcast, rcast = set(left.expanded), set(right.expanded)
            size = len(lcast | rcast)
            turnover = len(lcast ^ rcast) / size if size else 0.0
        lb, rb = _bounds(left.support), _bounds(right.support)
        steps.append(
            FlowStep(
                source=a,
                target=b,
                tied_bounds=lb == rb,
                context_change=left.context != right.context,
                world_time_context=scope,
                transition=transitions.pop() if len(transitions) == 1 else "unresolved",
                temporal_claims=rows,
                entity_turnover=turnover,
                gap_indices=tuple(range(bisect_left(ends, lb[1]), bisect_right(starts, rb[0]))),
            )
        )
    return TrajectoryResult(
        account_sha256=digest(account.model_dump(mode="json")),
        request_sha256=digest(req.model_dump(mode="json")),
        axis=req.axis,
        occurrences=tuple(ordered),
        steps=tuple(steps),
        boundaries=boundaries,
    )


def verify_trajectory(
    account: SupportedAccount, request: TrajectoryRequest, result: TrajectoryResult
) -> None:
    """Recompute an exported trajectory against the original inputs."""
    actual = _validate_instance(TrajectoryResult, result)
    if discourse_trajectory(account, request) != actual:
        raise ValueError("discourse trajectory differs from the replayed account and specification")
