"""Construct an independent Python source account from a historical Scala text model."""

from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from ._base import Model, Name, _validate_instance
from .chronology import TemporalClaim
from .entity_membership import EntityMembership
from .hierarchy import HierarchyGroup, HierarchyRef, HierarchySpec, build_hierarchy
from .hierarchy_threads import ThreadIndex, ThreadRequest
from .model import LEGACY_ENTITY_ROLES, Document, Evidence, Recipe, Relation, acyclic
from .rich_account import Circumstance, RichAccount
from .scala_archive_participants import ArchiveParticipant
from .scala_archive_threads import ImportedThreads, build_archive_threads
from .scala_source_nodes import SourceNodeBindings, build_source_nodes, text_support_for
from .scala_source_relations import (
    ArchiveCircumstance,
    RetainedCausalClaim,
    RetainedEntityClaim,
    build_circumstances,
    build_entity_memberships,
    build_source_relations,
)
from .scala_summary_import import (
    ScalaSummaryImportRequest,
    ScalaSummaryImportResult,
    _apply_summary_bindings,
)
from .scala_text_model import (
    ScalaClaimMeta,
    ScalaStated,
    _array,
    _claim,
    _decode_text_archive,
    _DecodedTextArchive,
    _double,
    _field,
    _id,
    _object,
)
from .serialization import digest
from .source_transitions import SourceProjectionPolicy


class ArchiveMembership(Model):
    """Primary membership as asserted by the producer, with its own weight and claim."""

    parent: Name
    member_kind: Literal["Segment", "Situation"]
    member: Name
    weight: float
    meta: ScalaClaimMeta


ImportVersion = Literal[
    "storymodel.scala-source-import/v1",
    "storymodel.scala-source-import/v2",
    "storymodel.scala-source-import/v3",
    "storymodel.scala-source-import/v4",
    "storymodel.scala-source-import/v5",
    "storymodel.scala-source-import/v6",
]


class ScalaSourceImport(Model):
    """A reusable source account, original-to-Python identities and its inference projection."""

    schema_version: ImportVersion
    account: RichAccount
    bindings: SourceNodeBindings
    primary_membership: tuple[ArchiveMembership, ...]
    summaries: ScalaSummaryImportResult
    archive_only: dict[str, int]
    # v1 receipts predate typed causal records. Preserve their exact wire shape.
    retained_causal: tuple[RetainedCausalClaim, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    retained_entity_relations: tuple[RetainedEntityClaim, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    circumstance_records: tuple[ArchiveCircumstance, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    retained_participants: tuple[ArchiveParticipant, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    threads: ImportedThreads | None = Field(default=None, exclude_if=lambda value: value is None)

    def thread_request(self) -> ThreadRequest:
        """Query recovered auxiliary claims against the same primary hierarchy used by inference."""
        hierarchy = self.summaries.projection.policy.hierarchy
        if self.threads is None or hierarchy is None:
            raise ValueError("thread queries require a source receipt with recovered threads")
        return self.threads.request(hierarchy)

    @model_validator(mode="after")
    def check_receipt_version(self) -> Self:
        if (self.retained_causal is None) != (
            self.schema_version == "storymodel.scala-source-import/v1"
        ):
            raise ValueError("retained causal records require receipt v2 or later")
        if (self.retained_entity_relations is not None) != (
            self.schema_version
            not in ("storymodel.scala-source-import/v1", "storymodel.scala-source-import/v2")
        ):
            raise ValueError("retained entity relations require receipt v3 or later")
        if (self.circumstance_records is not None) != (
            self.schema_version
            in (
                "storymodel.scala-source-import/v4",
                "storymodel.scala-source-import/v5",
                "storymodel.scala-source-import/v6",
            )
        ):
            raise ValueError("circumstance records require receipt v4 or later")
        if (self.threads is not None) != (
            self.schema_version
            in ("storymodel.scala-source-import/v5", "storymodel.scala-source-import/v6")
        ):
            raise ValueError("thread records require receipt v5 or later")
        if (self.retained_participants is not None) != (
            self.schema_version == "storymodel.scala-source-import/v6"
        ):
            raise ValueError("retained participant records require receipt v6")
        return self


def _memberships(
    decoded: _DecodedTextArchive, situation_ids: dict[str, str]
) -> tuple[tuple[ArchiveMembership, ...], dict[str, list[HierarchyRef]]]:
    children: dict[str, list[HierarchyRef]] = defaultdict(list)
    memberships = []
    attached: set[str] = set()
    for edge in decoded.wire["hierarchy"]["containment"]:
        if edge["kind"] != "PrimarySegmentation":
            continue
        key = "$.hierarchy.containment"
        parent = _id(_field(edge, "parent", key), key)
        if parent not in decoded.model.segments:
            raise ValueError("primary membership names an unknown archive segment")
        member = edge["member"]
        child = _id(_field(member, "id", key), key)
        if member["type"] == "Segment":
            ref = HierarchyRef(kind="group", key=child)
        else:
            if child not in situation_ids or child in attached:
                raise ValueError("primary situation membership requires a unique known occurrence")
            attached.add(child)
            ref = HierarchyRef(kind="anchor", key=situation_ids[child])
        children[parent].append(ref)
        weight = _double(_field(edge, "weight", key), key)
        if not 0 <= weight <= 1:
            raise ValueError("archive membership weight must be in [0, 1]")
        meta = _claim(_field(edge, "meta", key), key + ".meta", decoded.units, decoded.endpoints)
        memberships.append(
            ArchiveMembership(
                parent=parent, member_kind=member["type"], member=child, weight=weight, meta=meta
            )
        )
    if attached != situation_ids.keys():
        raise ValueError("each archived situation needs primary membership")
    return tuple(memberships), children


def _archive_only(
    wire: dict[str, Any], admitted: dict[str, int], thread_count: int
) -> dict[str, int]:
    """Count populated layers left in the archive, using the producer's collection names."""
    relations = _object(_field(wire["graph"], "relations", "$.graph"), "$.graph.relations")
    counts = {
        f"graph.relations.{key}": len(_array(value, f"$.graph.relations.{key}"))
        - admitted.get(key, 0)
        for key, value in relations.items()
        if key != "participants"
    }
    hierarchy = wire["hierarchy"]
    counts["hierarchy.auxiliaryMemberships"] = (
        sum(e["kind"] != "PrimarySegmentation" for e in hierarchy["containment"]) - thread_count
    )
    counts["hierarchy.boundaryBeliefs"] = len(
        _array(_field(hierarchy, "boundaryBeliefs", "$.hierarchy"), "$.hierarchy.boundaryBeliefs")
    )
    trajectory = _object(_field(wire, "trajectory", "$"), "$.trajectory")
    counts["trajectory.steps"] = len(
        _array(_field(trajectory, "steps", "$.trajectory"), "$.trajectory.steps")
    )
    for key in ("featureRefs", "descriptors", "hypotheses"):
        counts[key] = len(_array(_field(wire, key, "$"), key))
    for key in ("featureSpaces", "sidecars", "sensoryProfiles"):
        counts[key] = len(_object(_field(wire, key, "$"), key))
    return {key: count for key, count in counts.items() if count}


def _check_claims(
    decoded: _DecodedTextArchive,
    bindings: SourceNodeBindings,
    memberships: tuple[ArchiveMembership, ...],
    other_ids: tuple[str, ...],
) -> None:
    """Each live claim has a unique identity and a traceable basis inside the recovered graph."""
    live = list(bindings.claim_metadata.values())
    live.extend(edge.meta for edge in memberships)
    described = []
    for segment in decoded.model.segments.values():
        if segment.meta is not None:
            live.append(segment.meta)
        if isinstance(segment.summary, ScalaStated):
            described.append(segment.summary.meta.id)
    graph_ids = [claim.id for claim in live] + list(other_ids)
    if len(set(graph_ids)) != len(graph_ids) or set(graph_ids).intersection(described):
        raise ValueError("duplicate claim ID across archived graph records")
    live_ids = {claim.id for claim in live}
    links: list[tuple[str, str]] = []
    for claim in live:
        if claim.status == "human-adjudicated":
            raise ValueError(f"archive claim {claim.id!r} has no bound adjudicator")
        premises = {p for e in claim.evidence for p in e.upstream}
        if premises - live_ids:
            raise ValueError(
                f"archived claim {claim.id!r} cites premises outside the constructed graph"
            )
        if (
            claim.status
            in ("structurally-derived", "linguistically-entailed", "world-knowledge-inferred")
            and not premises
        ):
            raise ValueError(f"inferred archive claim {claim.id!r} needs bound premises")
        direct = any(s.end > s.start for e in claim.evidence for s in e.spans or ())
        if not direct and (claim.status == "surface-explicit" or not premises):
            raise ValueError(f"archived claim {claim.id!r} has no grounded text evidence")
        links.extend((p, claim.id) for p in premises)
    acyclic(links, "archive claim premises")


def import_scala_source(
    archive: bytes, *, export_permission: Literal["allowed", "denied"] = "denied"
) -> ScalaSourceImport:
    """Recover a reusable source with scoped relations, primary nesting and summaries."""
    return _import_source(archive, export_permission, "storymodel.scala-source-import/v6")


def _import_source(
    archive: bytes, export_permission: Literal["allowed", "denied"], version: ImportVersion
) -> ScalaSourceImport:
    decoded = _decode_text_archive(archive)
    model = decoded.model
    archive_sha = sha256(archive).hexdigest()
    doc = Document.create(model.story_id, "source", model.canonical_text)
    extended_roles = version == "storymodel.scala-source-import/v6"
    nodes = build_source_nodes(
        decoded.wire["graph"], doc, decoded.units, decoded.endpoints, extended_roles=extended_roles
    )
    bindings = nodes.bindings
    retained: tuple[RetainedCausalClaim, ...] | None = None
    relations: tuple[Relation, ...] = ()
    temporal: tuple[TemporalClaim, ...] = ()
    if version != "storymodel.scala-source-import/v1":
        temporal, relations, bindings, retained = build_source_relations(decoded, nodes, doc)
    entity_memberships: tuple[EntityMembership, ...] = ()
    retained_entities: tuple[RetainedEntityClaim, ...] | None = None
    if version not in ("storymodel.scala-source-import/v1", "storymodel.scala-source-import/v2"):
        entity_memberships, bindings, retained_entities = build_entity_memberships(
            decoded, bindings, doc
        )
    circumstances: tuple[Circumstance, ...] = ()
    circumstance_records: tuple[ArchiveCircumstance, ...] | None = None
    recover_threads = extended_roles or version == "storymodel.scala-source-import/v5"
    recover_basis = recover_threads or version == "storymodel.scala-source-import/v4"
    if recover_basis:
        circumstances, bindings, circumstance_records = build_circumstances(decoded, bindings, doc)
    account_fields: dict[str, Any] = dict(
        schema_version="storymodel.account/v5",
        documents=(doc,),
        units=(),
        contexts=nodes.contexts,
        entities=nodes.entities,
        events=nodes.events,
        states=nodes.states,
        recipe=Recipe(
            name="scala-text-source/v3"
            if circumstances
            else "scala-text-source/v2"
            if temporal or relations
            else "scala-text-source/v1",
            input_sha256=(doc.sha256, archive_sha),
        ),
        relations=relations,
        circumstances=circumstances,
        export_permission=export_permission,
    )
    if temporal:
        account_fields["temporal_relations"] = temporal
        account_fields["schema_version"] = "storymodel.account/v7"
    if any(
        p.role not in LEGACY_ENTITY_ROLES
        for situations in (nodes.events, nodes.states)
        for situation in situations
        for p in situation.participants
    ):
        account_fields["schema_version"] = "storymodel.account/v9"
    account = RichAccount.model_validate(account_fields)
    account_sha = digest(account.model_dump(mode="json"))
    memberships, children = _memberships(decoded, nodes.bindings.situation_ids)
    other_claim_ids = (
        tuple(row.meta.id for row in nodes.retained_participants)
        + tuple(row.meta.id for row in (retained or ()))
        + tuple(row.meta.id for row in (retained_entities or ()))
        + tuple(row.meta.id for row in (circumstance_records or ()) if row.live_id is None)
    )
    groups = []
    scopes: dict[str, Evidence] = {}
    for key, segment in sorted(model.segments.items()):
        if key not in children:
            raise ValueError(f"archived primary segment {key!r} has no members")
        groups.append(
            HierarchyGroup.model_validate(
                {"key": key, "kind": segment.kind.lower(), "members": tuple(children[key])}
            )
        )
        scopes[key] = (text_support_for(segment.support, doc.id),)
    hierarchy_spec = HierarchySpec(
        schema_version="storymodel.hierarchy-spec/v2",
        account_sha256=account_sha,
        groups=tuple(groups),
        group_supports=scopes,
    )
    hierarchy = build_hierarchy(account, hierarchy_spec)
    threads = None
    thread_count = 0
    if recover_threads:
        threads = build_archive_threads(decoded, bindings, hierarchy.groups, doc.id, archive_sha)
        other_claim_ids += tuple(row.meta.id for row in threads.records)
        if threads.records:
            thread_request = threads.request(hierarchy_spec)
            ThreadIndex(account, thread_request)
            thread_count = len(thread_request.memberships)
    _check_claims(decoded, bindings, memberships, other_claim_ids)
    request = ScalaSummaryImportRequest(
        schema_version="storymodel.scala-summary-import-request/v4"
        if extended_roles
        else "storymodel.scala-summary-import-request/v3"
        if recover_threads
        else "storymodel.scala-summary-import-request/v2"
        if recover_basis
        else "storymodel.scala-summary-import-request/v1",
        account_sha256=account_sha,
        archive_sha256=archive_sha,
        document=doc.id,
        bindings=hierarchy.groups,
        projection=SourceProjectionPolicy(
            recipe="account-source-layers/v5",
            hierarchy=hierarchy_spec,
            entity_memberships=entity_memberships,
        )
        if entity_memberships
        else SourceProjectionPolicy(recipe="account-source-layers/v3", hierarchy=hierarchy_spec),
    )
    summaries = _apply_summary_bindings(
        account,
        model,
        request,
        hierarchy.groups,
        set(),
        bindings._summary_premises() if recover_basis else {},
    )
    archive_only = _archive_only(
        decoded.wire,
        {
            "temporal": len(temporal),
            "causal": len(relations),
            "entityRelations": len(entity_memberships),
            "circumstances": sum(row.live_id is not None for row in (circumstance_records or ())),
        },
        thread_count,
    )
    if nodes.retained_participants:
        archive_only["graph.relations.participants"] = len(nodes.retained_participants)
    return ScalaSourceImport(
        retained_participants=nodes.retained_participants if extended_roles else None,
        schema_version=version,
        account=account,
        bindings=bindings,
        primary_membership=memberships,
        summaries=summaries,
        archive_only=archive_only,
        retained_causal=retained,
        retained_entity_relations=retained_entities,
        circumstance_records=circumstance_records,
        threads=threads,
    )


def verify_scala_source(
    archive: bytes,
    result: ScalaSourceImport,
    *,
    export_permission: Literal["allowed", "denied"] = "denied",
) -> ScalaSourceImport:
    """Replay the account, crosswalk, graph membership and summaries against the original bytes."""
    actual = _validate_instance(ScalaSourceImport, result)
    expected = _import_source(archive, export_permission, actual.schema_version)
    if expected != actual:
        raise ValueError("saved Scala source import differs from replay")
    return expected
