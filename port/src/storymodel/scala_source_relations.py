"""Recover live relation evidence and retain the meaning of claims outside each projection."""

from __future__ import annotations

from graphlib import CycleError, TopologicalSorter
from typing import Literal, cast, get_args

from ._base import Model, Name
from .chronology import TemporalClaim, TemporalRelation
from .entity_membership import EntityMembership
from .model import Document, Relation, Support, contained_in
from .rich_account import Circumstance
from .scala_source_nodes import SourceNodeBindings, SourceNodes, text_support_for
from .scala_text_model import (
    ScalaClaimMeta,
    ScalaTextInterval,
    _array,
    _claim,
    _DecodedTextArchive,
    _field,
    _id,
    _object,
    _spans,
    _string,
)

CausalRelation = Literal["Causes", "Enables", "Prevents", "Terminates"]
BasisGap = Literal[
    "status-not-surface-explicit",
    "missing-positive-text-evidence",
    "has-upstream-premises",
]
RetentionReason = BasisGap | Literal["relation-not-causes", "cross-context"]
CircumstanceRetentionReason = (
    BasisGap | Literal["label-not-witnessed", "label-outside-claim-evidence"]
)


class RetainedCausalClaim(Model):
    """A checked causal record that cannot enter the legacy ``causes`` relation layer."""

    cause: Name
    relation: CausalRelation
    effect: Name
    meta: ScalaClaimMeta
    reason: RetentionReason


class CustomEntityRelation(Model):
    type: Literal["Custom"]
    namespace: str
    label: str


class RetainedEntityClaim(Model):
    """An archived entity relation with its original endpoints and attribution."""

    source: Name
    target: Name
    relation: Literal["MemberOf", "PartOf", "SameAs"] | CustomEntityRelation
    meta: ScalaClaimMeta
    reason: BasisGap | Literal["relation-not-membership"]


class ArchiveCircumstance(Model):
    """One archived circumstance, whether or not its literal text basis admits a live row."""

    situation: Name
    kind: Literal["time", "manner"]
    label: str
    support: tuple[ScalaTextInterval, ...]
    meta: ScalaClaimMeta
    live_id: Name | None
    reason: CircumstanceRetentionReason | None


_TEMPORAL_RELATIONS: dict[str, TemporalRelation] = {
    "Before": "before",
    "Meets": "meets",
    "Overlaps": "overlaps",
    "During": "during",
    "Contains": "contains",
    "Starts": "starts",
    "Finishes": "finishes",
    "Equal": "equal",
    "Unclear": "unclear",
    "After": "after",
    "MetBy": "met-by",
    "OverlappedBy": "overlapped-by",
    "StartedBy": "started-by",
    "FinishedBy": "finished-by",
}
_CAUSAL_RELATIONS = frozenset(get_args(CausalRelation))


def _text_evidence(meta: ScalaClaimMeta, doc: Document) -> tuple[Support, ...]:
    spans = tuple(span for item in meta.evidence for span in item.spans or ())
    return () if not spans else (text_support_for(spans, doc.id),)


def _basis_gap(meta: ScalaClaimMeta) -> BasisGap | None:
    if meta.status != "surface-explicit":
        return "status-not-surface-explicit"
    spans = tuple(s for evidence in meta.evidence for s in evidence.spans or ())
    if not spans or any(span.start == span.end for span in spans):
        return "missing-positive-text-evidence"
    if any(evidence.upstream for evidence in meta.evidence):
        return "has-upstream-premises"
    return None


def _label_witnessed(label: str, support: Support, text_utf16: bytes) -> bool:
    """Require every merged selector to be exactly the label, without crossing a text gap."""
    label_utf16 = label.encode("utf-16-le")
    return bool(support.spans) and all(
        text_utf16[2 * span.start : 2 * span.end] == label_utf16 for span in support.spans
    )


def build_circumstances(
    decoded: _DecodedTextArchive, bindings: SourceNodeBindings, doc: Document
) -> tuple[tuple[Circumstance, ...], SourceNodeBindings, tuple[ArchiveCircumstance, ...]]:
    """Project only directly witnessed Time/Manner labels while retaining every archive record."""
    path = "$.graph.relations"
    relations = _object(_field(decoded.wire["graph"], "relations", "$.graph"), path)
    metadata = dict(bindings.claim_metadata)
    owners = dict(bindings.claim_owners)
    live: dict[str, Circumstance] = {}
    archive: list[ArchiveCircumstance] = []
    text_utf16 = doc.text.encode("utf-16-le")
    for index, item in enumerate(_array(_field(relations, "circumstances", path), path)):
        record_path = f"{path}.circumstances[{index}]"
        record = _object(item, record_path)
        situation = _id(_field(record, "situation", record_path), record_path + ".situation")
        if situation not in bindings.situation_ids:
            raise ValueError(f"{record_path} names a foreign situation")
        kind_name = _string(_field(record, "kind", record_path), record_path + ".kind")
        if kind_name not in ("Time", "Manner"):
            raise ValueError("unknown archived circumstance kind")
        kind = cast(Literal["time", "manner"], kind_name.lower())
        label = _string(_field(record, "label", record_path), record_path + ".label")
        support = _spans(
            _field(record, "support", record_path),
            record_path + ".support",
            decoded.units,
            decoded.endpoints,
        )
        meta = _claim(
            _field(record, "meta", record_path),
            record_path + ".meta",
            decoded.units,
            decoded.endpoints,
        )
        if meta.id in metadata:
            raise ValueError(f"duplicate archived claim ID {meta.id!r}")

        reason: CircumstanceRetentionReason | None = _basis_gap(meta)
        normalized_support: Support | None = None
        if reason is None and any(span.start == span.end for span in support):
            reason = "missing-positive-text-evidence"
        if reason is None:
            normalized_support = text_support_for(support, doc.id)
            if not _label_witnessed(label, normalized_support, text_utf16):
                reason = "label-not-witnessed"
            elif not contained_in(normalized_support, _text_evidence(meta, doc)):
                reason = "label-outside-claim-evidence"

        live_id: Name | None = None
        if reason is None:
            assert normalized_support is not None
            projected = Circumstance(
                situation=bindings.situation_ids[situation],
                kind=kind,
                label=label,
                evidence=(normalized_support,),
            )
            # Independent archive claims can cite the same phrase at the same occurrence.
            # The account stores its content identity once; each claim keeps its own receipt.
            live[projected.id] = projected
            live_id = projected.id
            metadata[meta.id] = meta
            owners[meta.id] = f"circumstance:{projected.id}"
        archive.append(
            ArchiveCircumstance(
                situation=situation,
                kind=kind,
                label=label,
                support=support,
                meta=meta,
                live_id=live_id,
                reason=reason,
            )
        )
    return (
        tuple(live.values()),
        bindings.model_copy(update={"claim_metadata": metadata, "claim_owners": owners}),
        tuple(archive),
    )


def build_entity_memberships(
    decoded: _DecodedTextArchive, bindings: SourceNodeBindings, doc: Document
) -> tuple[tuple[EntityMembership, ...], SourceNodeBindings, tuple[RetainedEntityClaim, ...]]:
    """Only directly licensed MemberOf edges enlarge a situation's cast."""
    path = "$.graph.relations"
    relations = _object(_field(decoded.wire["graph"], "relations", "$.graph"), path)
    members = []
    retained = []
    metadata = dict(bindings.claim_metadata)
    owners = dict(bindings.claim_owners)
    for i, item in enumerate(_array(_field(relations, "entityRelations", path), path)):
        key = f"{path}.entityRelations[{i}]"
        row = _object(item, key)
        source = _id(_field(row, "from", key), key + ".from")
        target = _id(_field(row, "to", key), key + ".to")
        if (
            source == target
            or source not in bindings.entity_ids
            or target not in bindings.entity_ids
        ):
            raise ValueError(f"{key} requires two distinct existing entities")
        relation = _field(row, "relation", key)
        meta = _claim(_field(row, "meta", key), key + ".meta", decoded.units, decoded.endpoints)
        reason = _basis_gap(meta) if relation == "MemberOf" else "relation-not-membership"
        if reason is not None:
            retained.append(
                RetainedEntityClaim.model_validate(
                    dict(source=source, target=target, relation=relation, meta=meta, reason=reason)
                )
            )
            continue
        if meta.id in metadata:
            raise ValueError(f"duplicate archived claim ID {meta.id!r}")
        members.append(
            EntityMembership(
                member=bindings.entity_ids[source],
                group=bindings.entity_ids[target],
                evidence=_text_evidence(meta, doc),
                origin=meta.id,
            )
        )
        metadata[meta.id] = meta
        owners[meta.id] = f"entity-membership:{i}"
    return (
        tuple(members),
        bindings.model_copy(update={"claim_metadata": metadata, "claim_owners": owners}),
        tuple(retained),
    )


def build_source_relations(
    decoded: _DecodedTextArchive, nodes: SourceNodes, doc: Document
) -> tuple[
    tuple[TemporalClaim, ...],
    tuple[Relation, ...],
    SourceNodeBindings,
    tuple[RetainedCausalClaim, ...],
]:
    """Bind Scala relation claims without broadening their evidence or epistemic status."""
    relations = _object(_field(decoded.wire["graph"], "relations", "$.graph"), "$.graph.relations")
    temporal_wire = _array(_field(relations, "temporal", "$.graph.relations"), "temporal")
    causal_wire = _array(_field(relations, "causal", "$.graph.relations"), "causal")
    situations = nodes.bindings.situation_ids
    situation_contexts = {event.id: event.context for event in nodes.events}
    situation_contexts.update((state.id, state.context) for state in nodes.states)

    claim_metadata = dict(nodes.bindings.claim_metadata)
    claim_owners = dict(nodes.bindings.claim_owners)

    def bind(meta: ScalaClaimMeta, owner: str) -> None:
        if meta.id in claim_metadata:
            raise ValueError(f"duplicate archived claim ID {meta.id!r}")
        claim_metadata[meta.id] = meta
        claim_owners[meta.id] = owner

    raw_to_live = {
        claim: situations[owner.removeprefix("situation:")]
        for claim, owner in claim_owners.items()
        if owner.startswith("situation:")
    }

    causes: list[Relation] = []
    retained: list[RetainedCausalClaim] = []
    for index, item in enumerate(causal_wire):
        path = f"$.graph.relations.causal[{index}]"
        record = _object(item, path)
        cause = _id(_field(record, "cause", path), path + ".cause")
        effect = _id(_field(record, "effect", path), path + ".effect")
        relation_name = _string(_field(record, "relation", path), path + ".relation")
        if relation_name not in _CAUSAL_RELATIONS:
            raise ValueError("unknown archived causal relation")
        causal_relation = cast(CausalRelation, relation_name)
        if cause not in situations or effect not in situations or cause == effect:
            raise ValueError("foreign or self causal endpoint")
        meta = _claim(
            _field(record, "meta", path), path + ".meta", decoded.units, decoded.endpoints
        )
        reason: RetentionReason
        if causal_relation != "Causes":
            reason = "relation-not-causes"
        elif (gap := _basis_gap(meta)) is not None:
            reason = gap
        elif situation_contexts[situations[cause]] != situation_contexts[situations[effect]]:
            reason = "cross-context"
        else:
            projected = Relation(
                kind="causes",
                source=situations[cause],
                target=situations[effect],
                context=situation_contexts[situations[cause]],
                evidence=_text_evidence(meta, doc),
            )
            causes.append(projected)
            raw_to_live[meta.id] = projected.id
            bind(meta, f"causal:{projected.id}")
            continue
        retained.append(
            RetainedCausalClaim(
                cause=cause,
                relation=causal_relation,
                effect=effect,
                meta=meta,
                reason=reason,
            )
        )

    raw_temporal: dict[str, tuple[str, str, TemporalRelation, str, ScalaClaimMeta]] = {}
    for index, item in enumerate(temporal_wire):
        path = f"$.graph.relations.temporal[{index}]"
        record = _object(item, path)
        source = _id(_field(record, "from", path), path + ".from")
        target = _id(_field(record, "to", path), path + ".to")
        relation_name = _string(_field(record, "relation", path), path + ".relation")
        temporal_relation = _TEMPORAL_RELATIONS.get(relation_name)
        if temporal_relation is None:
            raise ValueError("unknown archived temporal relation")
        context = _id(_field(record, "context", path), path + ".context")
        if source not in situations or target not in situations or source == target:
            raise ValueError("foreign or self temporal endpoint")
        if context not in nodes.bindings.context_ids:
            raise ValueError("foreign temporal context")
        meta = _claim(
            _field(record, "meta", path), path + ".meta", decoded.units, decoded.endpoints
        )
        if meta.id in raw_temporal or meta.id in claim_metadata:
            raise ValueError(f"duplicate archived claim ID {meta.id!r}")
        raw_temporal[meta.id] = (source, target, temporal_relation, context, meta)

    dependencies: dict[str, set[str]] = {}
    for _, _, _, _, meta in raw_temporal.values():
        upstream = {claim for item in meta.evidence for claim in item.upstream}
        if any(p not in raw_temporal and p not in raw_to_live for p in upstream):
            raise ValueError("temporal claim names an ineligible or foreign premise")
        dependencies[meta.id] = {p for p in upstream if p in raw_temporal}
    try:
        order = tuple(TopologicalSorter(dependencies).static_order())
    except CycleError as error:
        raise ValueError("cyclic temporal premise graph") from error

    promoted_temporal: dict[str, TemporalClaim] = {}
    for archive_claim in order:
        source, target, relation, context, meta = raw_temporal[archive_claim]
        premise_ids = tuple(
            sorted(raw_to_live[item] for evidence in meta.evidence for item in evidence.upstream)
        )
        claim = TemporalClaim.create(
            source=situations[source],
            target=situations[target],
            relation=relation,
            context=nodes.bindings.context_ids[context],
            status=meta.status,
            evidence=_text_evidence(meta, doc),
            premises=premise_ids,
            origin=meta.provenance.software_version,
            procedure=meta.provenance.config_hash,
        )
        promoted_temporal[archive_claim] = claim
        raw_to_live[archive_claim] = claim.id
        bind(meta, f"temporal:{claim.id}")

    bindings = nodes.bindings.model_copy(
        update={"claim_metadata": claim_metadata, "claim_owners": claim_owners}
    )
    return (
        tuple(promoted_temporal[key] for key in raw_temporal),
        tuple(causes),
        bindings,
        tuple(retained),
    )
