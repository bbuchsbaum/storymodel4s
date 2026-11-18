"""Recover archived auxiliary hierarchy memberships without changing primary ancestry."""

from __future__ import annotations

from graphlib import CycleError, TopologicalSorter
from typing import Literal, cast

from ._base import Model, Name
from .hierarchy import HierarchySpec
from .hierarchy_threads import ThreadKind, ThreadMembership, ThreadRequest
from .scala_source_nodes import SourceNodeBindings
from .scala_summary_import import BasisGap, recovered_basis
from .scala_text_model import (
    ScalaClaimMeta,
    _array,
    _claim,
    _DecodedTextArchive,
    _double,
    _field,
    _id,
    _object,
    _string,
)

ArchiveThreadKind = Literal["GoalArc", "EntityThread", "LocationThread", "Theme"]


class ArchiveThreadRecord(Model):
    """One historical auxiliary edge, whether or not its basis permits a live membership."""

    member: Name
    member_kind: Literal["Situation", "Segment"]
    parent: Name
    kind: ArchiveThreadKind
    weight: float
    meta: ScalaClaimMeta
    reason: BasisGap | None
    claim: ThreadMembership | None

    @property
    def live_id(self) -> Name | None:
        """Expose the live identity without duplicating the full membership on the wire."""
        return None if self.claim is None else self.claim.id


class ImportedThreads(Model):
    """All archived auxiliary declarations in producer order."""

    records: tuple[ArchiveThreadRecord, ...]

    def request(self, hierarchy: HierarchySpec) -> ThreadRequest:
        """Rebuild the live request from the retained declaration order and a supplied hierarchy."""
        return ThreadRequest(
            hierarchy=hierarchy,
            memberships=tuple(record.claim for record in self.records if record.claim is not None),
        )


_KINDS: dict[str, ThreadKind] = {
    "GoalArc": "goal-arc",
    "EntityThread": "entity-thread",
    "LocationThread": "location-thread",
    "Theme": "theme",
}


def build_archive_threads(
    decoded: _DecodedTextArchive,
    bindings: SourceNodeBindings,
    groups: dict[str, str],
    document: str,
    archive_sha: str,
) -> ImportedThreads:
    """Recover basis-qualified auxiliary edges while keeping every original edge inspectable."""
    hierarchy = _object(_field(decoded.wire, "hierarchy", "$"), "$.hierarchy")
    wire = _array(_field(hierarchy, "containment", "$.hierarchy"), "$.hierarchy.containment")
    claim_ids = bindings._summary_premises()
    raw: list[ArchiveThreadRecord] = []
    seen: set[str] = set()

    for index, item in enumerate(wire):
        path = f"$.hierarchy.containment[{index}]"
        edge = _object(item, path)
        kind_name = _string(_field(edge, "kind", path), path + ".kind")
        if kind_name == "PrimarySegmentation":
            continue
        if kind_name not in _KINDS:
            raise ValueError("unknown auxiliary containment kind")
        member = _object(_field(edge, "member", path), path + ".member")
        member_type = _string(_field(member, "type", path + ".member"), path + ".member.type")
        member_id = _id(_field(member, "id", path + ".member"), path + ".member.id")
        if member_type == "Situation":
            if member_id not in bindings.situation_ids:
                raise ValueError("auxiliary membership names a foreign situation")
        elif member_type == "Segment":
            if member_id not in decoded.model.segments or member_id not in groups:
                raise ValueError("auxiliary membership names a foreign segment")
        else:
            raise ValueError("unknown auxiliary containment member type")
        parent = _id(_field(edge, "parent", path), path + ".parent")
        if parent not in decoded.model.segments or parent not in groups:
            raise ValueError("auxiliary membership names a foreign parent segment")
        if member_type == "Segment" and member_id == parent:
            raise ValueError("a segment cannot be its own auxiliary member")
        weight = _double(_field(edge, "weight", path), path + ".weight")
        if not 0 <= weight <= 1:
            raise ValueError("archive membership weight must be in [0, 1]")
        meta = _claim(_field(edge, "meta", path), path + ".meta", decoded.units, decoded.endpoints)
        if meta.id in seen:
            raise ValueError(f"duplicate auxiliary claim ID {meta.id!r}")
        seen.add(meta.id)
        raw.append(
            ArchiveThreadRecord(
                member=member_id,
                member_kind=cast(Literal["Situation", "Segment"], member_type),
                parent=parent,
                kind=cast(ArchiveThreadKind, kind_name),
                weight=weight,
                meta=meta,
                reason=None,
                claim=None,
            )
        )

    dependencies: dict[str, set[str]] = {}
    for record in raw:
        upstream = {claim for evidence in record.meta.evidence for claim in evidence.upstream}
        dependencies[record.meta.id] = upstream & seen
    try:
        order = tuple(TopologicalSorter(dependencies).static_order())
    except CycleError as error:
        raise ValueError("cyclic auxiliary membership premise graph") from error

    by_id = {record.meta.id: record for record in raw}
    for claim_id in order:
        record = by_id[claim_id]
        supports, premises, reason = recovered_basis(record.meta, document, claim_ids)
        if reason is not None:
            by_id[claim_id] = record.model_copy(update={"reason": reason})
            continue
        live_member = (
            bindings.situation_ids[record.member]
            if record.member_kind == "Situation"
            else groups[record.member]
        )
        claim = ThreadMembership(
            member=live_member,
            parent=groups[record.parent],
            kind=_KINDS[record.kind],
            weight=record.weight,
            status=record.meta.status,
            evidence=supports,
            premises=premises,
            origin=f"scala:{archive_sha}:{record.meta.id}",
            procedure="scala-archive-thread-import/v1",
            credence=record.meta.credence,
        )
        by_id[claim_id] = record.model_copy(update={"claim": claim})
        claim_ids[claim_id] = claim.id
    return ImportedThreads(records=tuple(by_id.values()))
