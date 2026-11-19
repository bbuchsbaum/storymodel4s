"""Read typed participant claims from Scala archives independently of full graph reconstruction."""

from hashlib import sha256
from typing import Any, Literal

from ._base import Digest, Model, Name
from .proposition import CustomParticipantRole, ParticipantRole
from .scala_text_model import (
    ScalaClaimMeta,
    ScalaTextInterval,
    _array,
    _claim,
    _decode_text_archive,
    _field,
    _id,
    _object,
)

_STANDARD = {r.value.capitalize(): r for r in ParticipantRole}


class ArchiveParticipant(Model):
    """One producer assertion with its original situation, entity, role, evidence and credence."""

    situation: Name
    entity: Name
    role: ParticipantRole | CustomParticipantRole
    meta: ScalaClaimMeta

    @property
    def retention_reason(self) -> str | None:
        """Why this reading has to remain outside a live entity-role assignment."""
        if isinstance(self.role, CustomParticipantRole):
            return "custom-role"
        if self.role in (ParticipantRole.TIME, ParticipantRole.MANNER):
            return "circumstance-role"
        if self.meta.status == "human-adjudicated":
            return "unknown-adjudicator"
        if self.meta.status in (
            "structurally-derived",
            "world-knowledge-inferred",
            "linguistically-entailed",
        ) and not any(e.upstream for e in self.meta.evidence):
            return "unbound-premises"
        spans = [s for e in self.meta.evidence for s in e.spans or ()]
        if not spans or any(s.start == s.end for s in spans):
            return "missing-positive-text-evidence"
        return None


class ArchiveParticipantReport(Model):
    """Role assertions in producer order, bound to the original archive and canonical edition."""

    schema_version: Literal["storymodel.scala-participants/v1"] = "storymodel.scala-participants/v1"
    archive_sha256: Digest
    story: Name
    canonical_sha256: Digest
    participants: tuple[ArchiveParticipant, ...]


def archive_participants(
    graph: dict[str, Any], units: dict[str, ScalaTextInterval], endpoints: frozenset[int]
) -> tuple[ArchiveParticipant, ...]:
    entities = _object(_field(graph, "entities", "$.graph"), "entities")
    situations = _object(_field(graph, "situations", "$.graph"), "situations")
    relations = _object(_field(graph, "relations", "$.graph"), "relations")
    rows = []
    seen = set()
    for i, item in enumerate(
        _array(_field(relations, "participants", "relations"), "participants")
    ):
        path = f"$.graph.relations.participants[{i}]"
        edge = _object(item, path)
        entity = _id(_field(edge, "entity", path), path + ".entity")
        situation = _id(_field(edge, "situation", path), path + ".situation")
        if entity not in entities or situation not in situations:
            raise ValueError("foreign participant edge endpoint")
        e = _object(entities[entity], "entity")
        s = _object(situations[situation], "situation")
        if (
            e.get("id") != entity
            or s.get("type") not in ("Event", "State")
            or _object(_field(s, "node", "situation"), "situation.node").get("id") != situation
        ):
            raise ValueError("participant endpoint identity differs from archived graph")
        value = _field(edge, "role", path)
        role: ParticipantRole | CustomParticipantRole
        if isinstance(value, dict) and value.get("type") == "Custom":
            role = CustomParticipantRole(
                namespace=_field(value, "namespace", path), label=_field(value, "label", path)
            )
        elif isinstance(value, str) and value in _STANDARD:
            role = _STANDARD[value]
        else:
            raise ValueError("unknown archived participant role")
        meta = _claim(_field(edge, "meta", path), path + ".meta", units, endpoints)
        if meta.id in seen:
            raise ValueError("duplicate archived participant claim ID")
        seen.add(meta.id)
        rows.append(ArchiveParticipant(situation=situation, entity=entity, role=role, meta=meta))
    return tuple(rows)


def inspect_scala_participants(archive: bytes) -> ArchiveParticipantReport:
    """Inspect source role readings even when another graph layer cannot yet be reconstructed."""
    decoded = _decode_text_archive(archive)
    return ArchiveParticipantReport(
        archive_sha256=sha256(archive).hexdigest(),
        canonical_sha256=sha256(decoded.model.canonical_text.encode()).hexdigest(),
        story=decoded.model.story_id,
        participants=archive_participants(decoded.wire["graph"], decoded.units, decoded.endpoints),
    )
