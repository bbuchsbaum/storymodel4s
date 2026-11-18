"""Ground chart roles in document-local mention occurrences before resolving referents."""

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable, Sequence
from typing import Literal

from ._base import Model, Name
from .attribution import HolderProposal, HolderProposals
from .chart_evidence import ChartObservation
from .chart_placement import EmbeddedStep, PlacedConcept
from .model import AnyContext, Document, Entity, Participation, Support, text_evidence
from .proposition import ConceptKind, NodeTarget, ParticipantRole, PropositionRelation


class RoleReading(Model):
    """The chart edge and its outcome, including roles the situation graph cannot represent."""

    relation: PropositionRelation
    outcome: Literal[
        "bound",
        "unnormalized-role",
        "unsupported-role",
        "non-entity-target",
        "missing-mention",
        "ambiguous-mention",
        "nonlocal-mention",
        "overlapping-mention",
    ]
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


_ROLES: dict[ParticipantRole, Literal["agent", "patient", "experiencer", "location"]] = {
    ParticipantRole.AGENT: "agent",
    ParticipantRole.PATIENT: "patient",
    ParticipantRole.EXPERIENCER: "experiencer",
    ParticipantRole.LOCATION: "location",
}


class ChartParticipants:
    """Resolve only chart-local, uniquely grounded mentions for this construction batch."""

    def __init__(self, entities: Sequence[Entity]):
        self.exact: dict[Support, list[Entity]] = defaultdict(list)
        for entity in entities:
            if len(entity.evidence) == 1 and isinstance(entity.evidence[0], Support):
                self.exact[entity.evidence[0]].append(entity)
        self.coverage = TextCoverage(s for e in entities for s in text_evidence(e.evidence))
        self.added: dict[str, Entity] = {}
        self.indexes: dict[str, _RoleIndex] = {}
        self.mentions: dict[tuple[str, str], str] = {}

    def bind(
        self,
        obs: ChartObservation,
        predicate: str,
        anchors: tuple[Support, ...],
        document: Document,
    ) -> tuple[tuple[RoleReading, ...], tuple[Participation, ...], tuple[Support, ...]]:
        index = self.indexes.get(obs.id)
        if index is None:
            index = self.indexes[obs.id] = _RoleIndex(obs)
        readings = []
        participants: dict[tuple[str, str], Participation] = {}
        evidence = dict.fromkeys(anchors)
        for rel in index.outgoing[predicate]:
            norm = rel.role.normalized
            if norm is None:
                readings.append(RoleReading(relation=rel, outcome="unnormalized-role"))
                continue
            if not isinstance(norm, ParticipantRole) or norm not in _ROLES:
                readings.append(RoleReading(relation=rel, outcome="unsupported-role"))
                continue
            if not isinstance(rel.to, NodeTarget) or (
                obs.chart.concepts[rel.to.id].kind != ConceptKind.ENTITY
            ):
                readings.append(RoleReading(relation=rel, outcome="non-entity-target"))
                continue
            node = rel.to.id
            markers = index.markers[node]
            if not markers:
                readings.append(RoleReading(relation=rel, outcome="missing-mention"))
                continue
            if len(markers) != 1 or index.nodes[markers[0]] != {node}:
                readings.append(RoleReading(relation=rel, outcome="ambiguous-mention"))
                continue
            anchor = markers[0]
            existing = self.exact.get(anchor, [])
            if len(existing) > 1:
                readings.append(RoleReading(relation=rel, outcome="ambiguous-mention"))
                continue
            if existing:
                entity = existing[0]
            else:
                if self.coverage.overlaps(anchor):
                    readings.append(RoleReading(relation=rel, outcome="overlapping-mention"))
                    continue
                if (
                    len(anchor.spans) != 1
                    or not (label := anchor.spans[0].slice(document.text)).strip()
                ):
                    readings.append(RoleReading(relation=rel, outcome="nonlocal-mention"))
                    continue
                entity = Entity.create(document.id, label, (anchor,))
                self.added[entity.id] = entity
            self.mentions[(obs.id, node)] = entity.id
            role = _ROLES[norm]
            key = (entity.id, role)
            # Distinct chart edges may express the same graph role. Preserve both receipts
            # and union the exact supports without filling the text between them.
            prior = participants.get(key)
            parts = tuple(
                dict.fromkeys(
                    (
                        *(text_evidence(prior.evidence) if prior else ()),
                        *anchors,
                        anchor,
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
        account_sha256: str,
        contexts: dict[str, AnyContext],
        placements: Iterable[tuple[str, PlacedConcept, tuple[str, ...]]],
    ) -> HolderProposals:
        candidates: dict[str, set[str]] = defaultdict(set)
        incomplete: set[str] = set()
        for obs, placed, frames in placements:
            for step, frame in zip(placed.steps, frames, strict=True):
                if not isinstance(step, EmbeddedStep) or step.holders is None:
                    continue
                mentions = candidates[frame]
                # An uninterpreted numbered argument can still be a holder. Omitting it
                # would allow a single readable candidate to win by default.
                unknown_argument = any(
                    r.role.source.tag == "numbered" and r.role.normalized is None
                    for r in self.indexes[obs].outgoing[step.embedding.container]
                )
                if step.holders.unresolved_fillers or unknown_argument:
                    incomplete.add(frame)
                for node in step.holders.nodes:
                    entity = self.mentions.get((obs, node))
                    if entity is None:
                        incomplete.add(frame)
                    else:
                        mentions.add(entity)
        proposals = []
        for frame, mentions in sorted(candidates.items()):
            if frame in incomplete:
                proposals.append(
                    HolderProposal(
                        context=frame, status="unsupported", reason="unresolved chart holder filler"
                    )
                )
            else:
                proposals.append(
                    HolderProposal(
                        context=frame,
                        status="completed",
                        candidates=tuple(sorted(mentions)),
                        evidence=text_evidence(contexts[frame].evidence),
                    )
                )
        return HolderProposals(
            account_sha256=account_sha256,
            origin="constructed-chart-participants/v1",
            contexts=tuple(proposals),
        )
