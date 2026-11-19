"""Ground chart roles in document-local mention occurrences before resolving referents."""

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Literal, cast

from ._base import Model, Name
from .attribution import HolderProposal
from .chart_evidence import ChartObservation
from .chart_placement import EmbeddedStep, PlacedConcept
from .model import (
    AnyContext,
    Document,
    Entity,
    EntityRole,
    Participation,
    Support,
    text_evidence,
)
from .proposition import ConceptKind, NodeTarget, ParticipantRole, PropositionRelation

type MentionGap = Literal[
    "non-entity-target",
    "missing-mention",
    "ambiguous-mention",
    "nonlocal-mention",
    "overlapping-mention",
]


class RoleReading(Model):
    """The chart edge and its outcome, including roles the situation graph cannot represent."""

    relation: PropositionRelation
    outcome: Literal["bound", "unnormalized-role", "unsupported-role"] | MentionGap
    mention: Name | None = None


class TextCoverage:
    """Answer half-open overlap queries without filling gaps or allocating by document length."""

    def __init__(self, supports: Iterable[Support]):
        intervals: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for s in supports:
            intervals[s.document].extend((p.start, p.end) for p in s.spans)
        self.axes: dict[str, tuple[list[int], list[int]]] = {}
        for doc, spans in intervals.items():
            starts: list[int] = []
            ends: list[int] = []
            for lo, hi in sorted(spans):
                starts.append(lo)
                ends.append(max(ends[-1], hi) if ends else hi)
            self.axes[doc] = starts, ends

    def overlaps(self, support: Support) -> bool:
        starts, ends = self.axes.get(support.document, ([], []))
        return any(
            (i := bisect_left(starts, span.end)) > 0 and ends[i - 1] > span.start
            for span in support.spans
        )


class _RoleIndex:
    def __init__(self, obs: ChartObservation):
        self.outgoing: dict[str, list[PropositionRelation]] = defaultdict(list)
        self.markers: dict[str, list[Support]] = defaultdict(list)
        self.nodes: dict[Support, set[str]] = defaultdict(set)
        self.edges: dict[PropositionRelation, list[Support]] = defaultdict(list)
        for rel in obs.chart.relations:
            self.outgoing[rel.from_id].append(rel)
        for a in obs.alignments:
            if isinstance(a.target, tuple):
                self.nodes[a.support].update(a.target)
                if len(a.target) == 1:
                    self.markers[a.target[0]].append(a.support)
            else:
                self.edges[a.target].append(a.support)


_LEGACY_ROLES: dict[ParticipantRole, EntityRole] = {
    ParticipantRole.AGENT: "agent",
    ParticipantRole.PATIENT: "patient",
    ParticipantRole.EXPERIENCER: "experiencer",
    ParticipantRole.LOCATION: "location",
}

# The proposition vocabulary deliberately leaves native discourse roles such as
# speaker and recipient unnormalized. They remain explicit chart source roles,
# not entity-valued proposition roles that this construction profile can bind.
_ENTITY_ROLES: dict[ParticipantRole, EntityRole] = {
    role: cast(EntityRole, role.value)
    for role in ParticipantRole
    if role not in (ParticipantRole.TIME, ParticipantRole.MANNER)
}


class ChartParticipants:
    """Resolve only chart-local, uniquely grounded mentions for this construction batch."""

    def __init__(
        self,
        entities: Sequence[Entity],
        documents: dict[str, Document],
        *,
        entity_roles: bool = False,
    ):
        self.documents = documents
        self.entities = {e.id: e for e in entities}
        self.exact: dict[Support, list[Entity]] = defaultdict(list)
        for entity in entities:
            if len(entity.evidence) == 1 and isinstance(entity.evidence[0], Support):
                self.exact[entity.evidence[0]].append(entity)
        self.coverage = TextCoverage(s for e in entities for s in text_evidence(e.evidence))
        self.created: dict[Support, Entity] = {}
        self.conflicts: set[Support] = set()
        self.indexes: dict[str, _RoleIndex] = {}
        self.roles = _ENTITY_ROLES if entity_roles else _LEGACY_ROLES

    def prepare(self, selections: Iterable[tuple[ChartObservation, str, PlacedConcept]]) -> None:
        """Classify competing new mentions together so iteration order cannot choose a winner."""
        for obs, predicate, placed in selections:
            if obs.id not in self.indexes:
                self.indexes[obs.id] = _RoleIndex(obs)
            index = self.indexes[obs.id]
            nodes = {
                r.to.id
                for r in index.outgoing[predicate]
                if isinstance(r.to, NodeTarget)
                and isinstance(r.role.normalized, ParticipantRole)
                and r.role.normalized in self.roles
            }
            for step in placed.steps:
                if isinstance(step, EmbeddedStep) and step.holders is not None:
                    nodes.update(step.holders.nodes)
            for node in nodes:
                self._mention(obs, node)
        # Only fresh, individually unambiguous, contiguous anchors reach this sweep.
        # Of preceding intervals, the furthest end detects all overlapping components.
        previous: Support | None = None
        for anchor in sorted(
            self.created, key=lambda a: (a.document, a.spans[0].start, a.spans[0].end)
        ):
            span = anchor.spans[0]
            if previous is not None and previous.document == anchor.document:
                prior = previous.spans[0]
                if span.start < prior.end:
                    self.conflicts.update((previous, anchor))
                    if span.end <= prior.end:
                        continue
            previous = anchor

    def _mention(self, obs: ChartObservation, node: str) -> Entity | MentionGap:
        if obs.chart.concepts[node].kind != ConceptKind.ENTITY:
            return "non-entity-target"
        index = self.indexes[obs.id]
        markers = index.markers[node]
        if not markers:
            return "missing-mention"
        if len(markers) != 1 or index.nodes[markers[0]] != {node}:
            return "ambiguous-mention"
        anchor = markers[0]
        existing = self.exact.get(anchor, [])
        if len(existing) > 1:
            return "ambiguous-mention"
        if existing:
            return existing[0]
        if anchor in self.conflicts:
            return "overlapping-mention"
        if anchor in self.created:
            return self.created[anchor]
        if self.coverage.overlaps(anchor):
            return "overlapping-mention"
        if len(anchor.spans) != 1:
            return "nonlocal-mention"
        label = anchor.spans[0].slice(self.documents[anchor.document].text)
        if not label.strip():
            return "nonlocal-mention"
        entity = Entity.create(anchor.document, label, (anchor,))
        self.created[anchor] = entity
        return entity

    def bind(
        self,
        obs: ChartObservation,
        predicate: str,
        anchors: tuple[Support, ...],
    ) -> tuple[tuple[RoleReading, ...], tuple[Participation, ...], tuple[Support, ...]]:
        index = self.indexes[obs.id]
        readings = []
        participants: dict[tuple[str, str], Participation] = {}
        evidence = dict.fromkeys(anchors)
        for rel in index.outgoing[predicate]:
            norm = rel.role.normalized
            if norm is None:
                readings.append(RoleReading(relation=rel, outcome="unnormalized-role"))
                continue
            if not isinstance(norm, ParticipantRole) or norm not in self.roles:
                readings.append(RoleReading(relation=rel, outcome="unsupported-role"))
                continue
            if not isinstance(rel.to, NodeTarget):
                readings.append(RoleReading(relation=rel, outcome="non-entity-target"))
                continue
            entity = self._mention(obs, rel.to.id)
            if isinstance(entity, str):
                readings.append(RoleReading(relation=rel, outcome=entity))
                continue
            self.entities[entity.id] = entity
            role = self.roles[norm]
            key = (entity.id, role)
            # Distinct chart edges may express the same graph role. Preserve both receipts
            # and union the exact supports without filling the text between them.
            prior = participants.get(key)
            parts = tuple(
                dict.fromkeys(
                    (
                        *(text_evidence(prior.evidence) if prior else ()),
                        *anchors,
                        *text_evidence(entity.evidence),
                        *index.edges[rel],
                    )
                )
            )
            participants[key] = Participation(entity=entity.id, role=role, evidence=parts)
            evidence.update(dict.fromkeys(parts))
            readings.append(RoleReading(relation=rel, outcome="bound", mention=entity.id))
        return tuple(readings), tuple(participants.values()), tuple(evidence)

    def holder_proposals(
        self,
        contexts: dict[str, AnyContext],
        placements: Iterable[tuple[ChartObservation, PlacedConcept, tuple[str, ...]]],
    ) -> tuple[HolderProposal, ...]:
        candidates: dict[str, dict[str, Entity]] = defaultdict(dict)
        incomplete: set[str] = set()
        for obs, placed, frames in placements:
            for step, frame in zip(placed.steps, frames, strict=True):
                if not isinstance(step, EmbeddedStep) or step.holders is None:
                    continue
                mentions = candidates[frame]
                # An uninterpreted argument can still be a holder. Omitting it
                # would allow a single readable candidate to win by default.
                unknown_argument = any(
                    not isinstance(r.role.normalized, ParticipantRole)
                    for r in self.indexes[obs.id].outgoing[step.embedding.container]
                )
                if step.holders.unresolved_fillers or unknown_argument:
                    incomplete.add(frame)
                for node in step.holders.nodes:
                    entity = self._mention(obs, node)
                    if isinstance(entity, str):
                        incomplete.add(frame)
                    else:
                        mentions[entity.id] = entity
        proposals = []
        for frame, mentions in sorted(candidates.items()):
            if frame in incomplete:
                proposals.append(
                    HolderProposal(
                        context=frame, status="unsupported", reason="unresolved chart holder filler"
                    )
                )
            else:
                self.entities.update(mentions)
                proposals.append(
                    HolderProposal(
                        context=frame,
                        status="completed",
                        candidates=tuple(sorted(mentions)),
                        evidence=text_evidence(contexts[frame].evidence),
                    )
                )
        return tuple(proposals)
