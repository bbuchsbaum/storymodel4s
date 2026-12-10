"""Small, checked narrative accounts with explicit evidence and reference semantics.

These are experimental wire types, not a translation of the Scala object hierarchy.
Public consumers call ``validate_account`` even when given an existing Python object.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from typing import Annotated, Any, ClassVar, Literal, Self

from pydantic import (
    AliasChoices,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from ._base import Digest as Digest
from ._base import Identified as Identified
from ._base import Model as Model
from ._base import Name as Name
from ._base import Side as Side
from ._base import _validate_instance as _validate_instance
from .playback import (
    MediaSource,
    PlaybackSupport,
    contains_playback,
    union_playback,
    validate_playback,
)
from .serialization import canonical as canonical
from .serialization import digest as digest
from .serialization import strict_json

Polarity = Literal["positive", "negative", "unknown"]
"""Declared truth polarity shared by events and states."""

Modality = Literal[
    "asserted",
    "possible",
    "probable",
    "necessary",
    "intended",
    "desired",
    "counterfactual",
    "reported",
    "unknown",
]
"""Declared epistemic or modal status shared by events and states."""

Aspect = Literal["perfective", "imperfective", "habitual", "inchoative", "unknown"]
"""Optional event-internal viewpoint, distinct from situation polarity and modality."""


def _utf16_offsets(text: str, origin: int = 0) -> list[int]:
    """Map Python character boundaries to UTF-16 offsets, optionally inside a larger document."""
    offsets = [origin]
    for character in text:
        offsets.append(offsets[-1] + (2 if ord(character) > 0xFFFF else 1))
    return offsets


class Span(Model):
    """Half-open canonical UTF-16 support, never ordinary Python character indices."""

    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(ge=0)]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.end <= self.start:
            raise ValueError("evidence span must be nonempty and ordered")
        return self

    def slice(self, text: str) -> str:
        encoded = text.encode("utf-16-le")
        if self.end * 2 > len(encoded):
            raise ValueError("span exceeds document")
        try:
            return encoded[self.start * 2 : self.end * 2].decode("utf-16-le")
        except UnicodeDecodeError as error:
            raise ValueError("span splits a surrogate pair") from error


class Document(Identified):
    """A named source edition or recall session and its exact canonical text."""

    namespace: ClassVar[str] = "document"
    key: Name
    side: Side
    text: str
    sha256: Digest
    canonicalization: Literal["identity/v1"] = "identity/v1"

    @model_validator(mode="after")
    def checksum(self) -> Self:
        if hashlib.sha256(self.text.encode("utf-8")).hexdigest() != self.sha256:
            raise ValueError("document checksum differs")
        return self

    @classmethod
    def create(cls, key: str, side: Side, text: str) -> Document:
        return cls(key=key, side=side, text=text, sha256=hashlib.sha256(text.encode()).hexdigest())


class Support(Model):
    """Discontinuous evidence in exactly one named document."""

    document: Name
    spans: Annotated[tuple[Span, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if any(a.end > b.start for a, b in zip(self.spans, self.spans[1:])):
            raise ValueError("support spans must be sorted and disjoint")
        return self


AnySupport = Support | PlaybackSupport
Evidence = Annotated[tuple[AnySupport, ...], Field(min_length=1)]


def support_origin(value: AnySupport) -> str:
    """Return the actual text or media source identity without converting coordinate kinds."""
    return value.document if isinstance(value, Support) else value.source


def text_support(value: AnySupport) -> Support:
    """Narrow only for an explicitly text-dependent consumer; never invent media text."""
    if not isinstance(value, Support):
        raise ValueError("unsupported modality: this consumer requires text evidence")
    return value


def text_evidence(values: Iterable[AnySupport]) -> tuple[Support, ...]:
    """Require all supports to be text, preserving every original span."""
    return tuple(text_support(v) for v in values)


class Unit(Identified):
    """An occurrence anchored in a source or recall document."""

    namespace: ClassVar[str] = "unit"
    kind: Literal["row", "scene", "recall"]
    support: AnySupport
    parent: str | None = None


class Context(Identified):
    """Narrated worlds and attributed content remain separate on each account side."""

    namespace: ClassVar[str] = "context"
    side: Side
    kind: Literal["narrated", "reported", "believed", "intended"]
    parent: str | None = None
    evidence: tuple[Support, ...] = ()


class ExtendedContext(Identified):
    """Additional v5 context kinds keep holderless possibility distinct from unattributed minds."""

    namespace: ClassVar[str] = "context"
    side: Side
    kind: Literal["desire", "memory", "imagination", "hypothetical", "counterfactual"]
    parent: str | None = None
    evidence: tuple[AnySupport, ...] = ()


class AnchoredContext(Identified):
    """An old context kind with native evidence stays disjoint from the legacy text record."""

    namespace: ClassVar[str] = "context"
    side: Side
    kind: Literal["reported", "believed", "intended"]
    parent: str | None = None
    evidence: Evidence

    @model_validator(mode="after")
    def native_evidence(self) -> Self:
        if not any(isinstance(e, PlaybackSupport) for e in self.evidence):
            raise ValueError("anchored context requires playback evidence")
        return self


AnyContext = Context | ExtendedContext | AnchoredContext


def _has_holder(context: AnyContext) -> bool:
    return context.kind in ("reported", "believed", "intended", "desire", "memory", "imagination")


def _holder_scopes(contexts: Mapping[str, AnyContext]) -> dict[str, str | None]:
    """Index the nearest holder-bearing frame for every context in a validated hierarchy."""
    scopes: dict[str, str | None] = {}
    for context_id in contexts:
        current: str | None = context_id
        path: list[str] = []
        while current is not None and current not in scopes:
            context = contexts[current]
            if _has_holder(context):
                scopes[current] = current
                break
            path.append(current)
            current = context.parent
        nearest = scopes[current] if current is not None else None
        for child in path:
            scopes[child] = nearest
    return scopes


class Inventory(Model):
    """Explicit extraction completeness; zero details alone says nothing about processing."""

    unit: Name
    status: Literal["completed", "not-attempted", "failed", "search-limited"]
    reason: str | None = None

    @model_validator(mode="after")
    def explanation(self) -> Self:
        if self.status != "completed" and not self.reason:
            raise ValueError("incomplete inventory requires a reason")
        return self


class Entity(Identified):
    """Document-local identity; v2 permits recall origins without source identity claims.

    ``source_document`` is the retained wire name for the origin document, preserving IDs.
    """

    namespace: ClassVar[str] = "entity"
    source_document: Name = Field(
        validation_alias=AliasChoices("source_document", "origin_document"),
        serialization_alias="source_document",
    )
    label: Name
    evidence: Evidence

    @property
    def origin_document(self) -> Name:
        """The idiomatic Python name for this entity's document-local origin."""
        return self.source_document

    @property
    def origin_source(self) -> Name:
        """The actual document or media source; the historical wire field retains its name."""
        return self.source_document

    @classmethod
    def create(cls, origin_document: str, label: str, evidence: Evidence) -> Entity:
        """Construct with a statically typed origin name while retaining legacy wire fields."""
        return cls(source_document=origin_document, label=label, evidence=evidence)


LEGACY_ENTITY_ROLES: frozenset[str] = frozenset(
    {"agent", "patient", "speaker", "recipient", "experiencer", "location"}
)
"""The six role labels admitted by every account wire version through v8."""


EntityRole = Literal[
    "agent",
    "patient",
    "speaker",
    "recipient",
    "experiencer",
    "location",
    "theme",
    "stimulus",
    "instrument",
    "beneficiary",
    "source",
    "destination",
    "cause",
    "result",
]
"""Named participant vocabulary; time and manner remain circumstance semantics."""


def account_version_at_least(schema_version: str, minimum: int) -> bool:
    """Compare numeric account-wire versions without relying on lexical tag order."""
    prefix, separator, raw_version = schema_version.rpartition("/v")
    return (
        prefix == "storymodel.account"
        and bool(separator)
        and raw_version.isdecimal()
        and int(raw_version) >= minimum
    )


class Participation(Model):
    """An evidenced role assignment, distinct from entity identity."""

    entity: Name
    role: EntityRole
    evidence: Evidence


class EventQualifiers(Model):
    """Explicit event qualifications preserve Scala event semantics when supplied."""

    polarity: Polarity
    modality: Modality
    aspect: Aspect | None = None

    @model_serializer(mode="wrap")
    def wire_fields(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.aspect is None:
            data.pop("aspect", None)
        return data


class Event(Identified):
    """An occurrence can group many details without making each detail an event."""

    namespace: ClassVar[str] = "event"
    side: Side
    context: Name
    predicate: Name
    participants: tuple[Participation, ...] = ()
    evidence: Evidence
    qualifiers: EventQualifiers | None = None

    @model_serializer(mode="wrap")
    def wire_fields(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.qualifiers is None:
            data.pop("qualifiers", None)
        return data


class State(Identified):
    """A contextual condition is distinct from an event, with explicit unknown truth attributes."""

    namespace: ClassVar[str] = "state"
    side: Side
    context: Name
    predicate: Name
    participants: tuple[Participation, ...] = ()
    evidence: Evidence
    polarity: Polarity = "unknown"
    modality: Modality = "unknown"


def situation_qualifiers(
    situation: Event | State,
) -> tuple[Polarity | None, Modality | None, Aspect | None]:
    """Read declared polarity, modality and aspect; an unqualified event declares none."""
    if isinstance(situation, State):
        return situation.polarity, situation.modality, None
    if situation.qualifiers is None:
        return None, None, None
    return situation.qualifiers.polarity, situation.qualifiers.modality, situation.qualifiers.aspect


class Relation(Identified):
    """Typed, evidenced relationships between contextualized occurrences."""

    namespace: ClassVar[str] = "relation"
    kind: Literal["part_of", "before", "causes", "references"]
    source: Name
    target: Name
    context: Name
    evidence: Evidence


class Detail(Identified):
    """Recall content has occurrence identity independent of its later fidelity assessment."""

    namespace: ClassVar[str] = "detail"
    unit: Name
    kind: Literal[
        "event",
        "participant",
        "attribute",
        "temporal",
        "spatial",
        "perceptual",
        "dialogue",
        "mental",
        "relation",
        "knowledge",
        "discourse",
    ]
    content: Name
    support: Support
    address: Literal["target", "other", "personal", "general", "unresolved", "extended"]
    discourse: Literal["content", "commentary", "inference", "repair", "repetition"] = "content"
    event: str | None = None

    def identity_fields(self) -> dict[str, Any]:
        return self.model_dump(mode="json", include={"unit", "kind", "content", "support"})


class Hypothesis(Identified):
    """A single, joint, broad or external reference; no invented probability."""

    namespace: ClassVar[str] = "hypothesis"
    kind: Literal["single", "joint", "broad", "external"]
    targets: tuple[str, ...] = ()
    external: Literal["personal", "general", "other_episode"] | None = None

    @model_validator(mode="after")
    def shape(self) -> Self:
        if len(set(self.targets)) != len(self.targets):
            raise ValueError("duplicate hypothesis target")
        if self.kind == "external":
            if self.targets or self.external is None:
                raise ValueError("external hypothesis needs a destination and no source targets")
        elif self.external is not None or not self.targets:
            raise ValueError("source hypothesis needs targets and no external destination")
        elif self.kind in ("single", "broad") and len(self.targets) != 1:
            raise ValueError("single/broad hypothesis needs one source unit")
        elif self.kind == "joint" and len(self.targets) < 2:
            raise ValueError("joint hypothesis needs multiple source units")
        return self


class Reference(Model):
    """Reference processing status and reference outcome are orthogonal."""

    status: Literal["attempted", "not-attempted", "failed", "search-limited"]
    interpretation: Literal["narrative", "referent"] = "referent"
    outcome: Literal["resolved", "alternative", "unresolved"] | None = None
    hypotheses: tuple[Hypothesis, ...] = ()
    reason: str | None = None

    @model_validator(mode="after")
    def shape(self) -> Self:
        if self.status != "attempted":
            if self.outcome is not None or self.hypotheses or not self.reason:
                raise ValueError("unattempted/failed/search-limited reference needs only a reason")
        elif self.outcome == "unresolved":
            if self.hypotheses or not self.reason:
                raise ValueError("unresolved reference needs a reason and no hypotheses")
        elif self.outcome in ("resolved", "alternative"):
            n = len(self.hypotheses)
            if (self.outcome == "resolved" and n != 1) or (self.outcome == "alternative" and n < 2):
                raise ValueError("reference hypothesis count differs from its meaning")
            if len({h.id for h in self.hypotheses}) != n:
                raise ValueError("duplicate alternative hypothesis")
        else:
            raise ValueError("attempted reference requires an outcome")
        return self


class Assessment(Model):
    """Fidelity is conditional on one explicit reference hypothesis."""

    hypothesis: Name
    status: Literal["pending", "completed", "unavailable", "refused"]
    grade: (
        Literal[
            "supported",
            "gist-detail-error",
            "contradicted",
            "recaller-inference",
            "external",
            "invented",
            "unverifiable",
            "misread",
        ]
        | None
    ) = None
    severity: Literal["minor", "major"] | None = None
    reason: str | None = None
    evidence: tuple[AnySupport, ...] = ()

    @model_validator(mode="after")
    def shape(self) -> Self:
        if self.status == "completed":
            if self.grade is None:
                raise ValueError("completed assessment needs a grade")
            if self.grade in ("supported", "contradicted", "gist-detail-error", "invented"):
                if not self.evidence:
                    raise ValueError("substantive source fidelity requires evidence")
            if (self.grade == "gist-detail-error") != (self.severity is not None):
                raise ValueError("severity belongs exactly to gist-detail-error")
        elif self.grade is not None or self.severity is not None or not self.reason:
            raise ValueError("unassessed fidelity needs a reason and no grade/severity")
        return self


class Binding(Model):
    """Reference and conditional fidelity attach to an already admitted recall detail."""

    detail: Name
    reference: Reference
    assessments: tuple[Assessment, ...] = ()


class Recipe(Model):
    """A named derivation and its input digests, with no credential material."""

    name: Name
    input_sha256: Annotated[tuple[Digest, ...], Field(min_length=1)]


def indexed[T: Identified](items: Iterable[T], label: str) -> dict[str, T]:
    result: dict[str, T] = {}
    for item in items:
        if item.id in result:
            raise ValueError(f"duplicate {label} identity")
        result[item.id] = item
    return result


def contained(child: AnySupport, parent: AnySupport) -> bool:
    """Containment in the exact support union, not the hull across gaps."""
    if isinstance(child, PlaybackSupport):
        return isinstance(parent, PlaybackSupport) and contains_playback(child, parent)
    if not isinstance(parent, Support) or child.document != parent.document:
        return False
    for part in child.spans:
        reach = part.start
        for span in parent.spans:
            if span.start <= reach < span.end:
                reach = span.end
            if reach >= part.end:
                break
        if reach < part.end:
            return False
    return True


def contained_in(child: AnySupport, parents: Iterable[AnySupport]) -> bool:
    """Combine same-document evidence without inventing support across gaps."""
    values = tuple(parents)
    if isinstance(child, PlaybackSupport):
        matching = [
            p for p in values if isinstance(p, PlaybackSupport) and p.source == child.source
        ]
        return bool(matching) and contains_playback(child, union_playback(matching))
    spans = sorted(
        (
            s
            for p in values
            if isinstance(p, Support) and p.document == child.document
            for s in p.spans
        ),
        key=lambda s: (s.start, s.end),
    )
    merged: list[Span] = []
    for span in spans:
        if merged and span.start <= merged[-1].end:
            merged[-1] = Span(start=merged[-1].start, end=max(merged[-1].end, span.end))
        else:
            merged.append(span)
    return bool(merged) and contained(child, Support(document=child.document, spans=tuple(merged)))


def acyclic(edges: Iterable[tuple[str, str]], label: str) -> None:
    """Sparse Kahn traversal; graph validation does not allocate all pairs."""
    outgoing: dict[str, list[str]] = {}
    incoming: dict[str, int] = {}
    for source, target in edges:
        outgoing.setdefault(source, []).append(target)
        incoming.setdefault(source, 0)
        incoming[target] = incoming.get(target, 0) + 1
    ready = [node for node, degree in incoming.items() if degree == 0]
    seen = 0
    while ready:
        source = ready.pop()
        seen += 1
        for target in outgoing.get(source, []):
            incoming[target] -= 1
            if incoming[target] == 0:
                ready.append(target)
    if seen != len(incoming):
        raise ValueError(f"cyclic {label}")


class _AccountFields(Model):
    """Shared flat fields and relational checks; public wire versions declare their own schema."""

    schema_version: str = "storymodel.account/v1"
    documents: tuple[Document, ...]
    units: tuple[Unit, ...]
    contexts: tuple[AnyContext, ...]
    entities: tuple[Entity, ...] = ()
    events: tuple[Event, ...] = ()
    relations: tuple[Relation, ...] = ()
    details: tuple[Detail, ...] = ()
    inventories: tuple[Inventory, ...] = ()
    bindings: tuple[Binding, ...] = ()
    recipe: Recipe
    export_permission: Literal["allowed", "denied"] = "denied"

    def _situations(self) -> tuple[Event | State, ...]:
        return self.events

    def _media_sources(self) -> tuple[MediaSource, ...]:
        return ()

    @model_validator(mode="after")
    def validate_relations(self) -> Self:
        docs = indexed(self.documents, "document")
        media = indexed(self._media_sources(), "media source")
        sources: dict[str, Document | MediaSource] = {**docs, **media}
        units = indexed(self.units, "unit")
        contexts = indexed(self.contexts, "context")
        entities = indexed(self.entities, "entity")
        events = indexed(self._situations(), "event")
        details = indexed(self.details, "detail")
        indexed(self.relations, "relation")
        if len({(d.side, d.key) for d in sources.values()}) != len(sources):
            raise ValueError("source session/edition keys must be unique per side")

        def support(value: AnySupport, side: Side | None = None) -> None:
            if isinstance(value, PlaybackSupport):
                if not account_version_at_least(self.schema_version, 6):
                    raise ValueError("playback evidence requires account v6")
                source = media.get(value.source)
                if source is None or (side is not None and source.side != side):
                    raise ValueError("foreign media evidence source or wrong account side")
                validate_playback(source, value)
                return
            document = docs.get(value.document)
            if document is None or (side is not None and document.side != side):
                raise ValueError("foreign evidence document or wrong account side")
            for span in value.spans:
                span.slice(document.text)

        for unit in units.values():
            support(unit.support, "recall" if unit.kind == "recall" else "source")
            if unit.parent is not None:
                parent = units.get(unit.parent)
                if parent is None or not contained(unit.support, parent.support):
                    raise ValueError("unit parent must contain exact child support")
                if unit.kind != "recall" and parent.kind != "scene":
                    raise ValueError("source hierarchy parents must be scene containers")
        acyclic(
            ((u.id, u.parent) for u in units.values() if u.parent is not None), "unit hierarchy"
        )

        inventoried: set[str] = set()
        for inventory in self.inventories:
            inventory_unit = units.get(inventory.unit)
            if (
                inventory_unit is None
                or inventory_unit.kind != "recall"
                or inventory_unit.id in inventoried
            ):
                raise ValueError("foreign or duplicate recall inventory")
            inventoried.add(inventory_unit.id)

        for context in contexts.values():
            if isinstance(context, ExtendedContext) and not account_version_at_least(
                self.schema_version, 5
            ):
                raise ValueError("extended context kinds require account v5")
            for evidence in context.evidence:
                support(evidence, context.side)
            if context.kind == "narrated":
                if context.parent is not None:
                    raise ValueError("narrated world must be a root")
            else:
                parent_context = contexts.get(context.parent or "")
                if (
                    parent_context is None
                    or parent_context.side != context.side
                    or not context.evidence
                ):
                    raise ValueError("attributed context requires same-side parent and evidence")
        acyclic(((c.id, c.parent) for c in contexts.values() if c.parent), "context hierarchy")
        for side in ("source", "recall"):
            narrated = sum(c.kind == "narrated" and c.side == side for c in contexts.values())
            present = any(source.side == side for source in sources.values())
            if account_version_at_least(self.schema_version, 3):
                if present and narrated != 1:
                    raise ValueError("each present account side needs exactly one narrated world")
                if not present and any(context.side == side for context in contexts.values()):
                    raise ValueError("absent account sides cannot have contexts")
            elif narrated != 1:
                raise ValueError("each account side needs exactly one narrated world")
        for entity in entities.values():
            origin = sources.get(entity.origin_source)
            if origin is None or (self.schema_version.endswith("/v1") and origin.side != "source"):
                raise ValueError(
                    "entity requires a source-local identity in v1, a local origin in v2"
                )
            for evidence in entity.evidence:
                support(evidence, origin.side)
                if support_origin(evidence) != entity.origin_source:
                    raise ValueError("entity evidence belongs to another source")
        for event in events.values():
            event_context = contexts.get(event.context)
            if event_context is None or event_context.side != event.side:
                raise ValueError("event requires a context on its own account side")
            if len({(p.entity, p.role) for p in event.participants}) != len(event.participants):
                raise ValueError("duplicate participant")
            if not account_version_at_least(self.schema_version, 9) and any(
                p.role not in LEGACY_ENTITY_ROLES for p in event.participants
            ):
                raise ValueError("expanded entity roles require account v9")
            if (
                isinstance(event, Event)
                and event.qualifiers is not None
                and not account_version_at_least(self.schema_version, 10)
            ):
                raise ValueError("event qualifiers require account v10")
            if any(p.entity not in entities for p in event.participants):
                raise ValueError("foreign event participant")
            for participation in event.participants:
                origin = sources[entities[participation.entity].origin_source]
                if origin.side == "recall" and (
                    event.side != "recall"
                    or any(support_origin(e) != origin.id for e in event.evidence)
                ):
                    raise ValueError("recall entity belongs to another event document or side")
                if event.side == "source" and not any(
                    support_origin(e) == entities[participation.entity].origin_source
                    for e in event.evidence
                ):
                    raise ValueError("source event uses an entity from another source")
                for evidence in participation.evidence:
                    support(evidence, event.side)
                    if not contained_in(evidence, event.evidence):
                        raise ValueError("participant role evidence lies outside event support")
            for evidence in event.evidence:
                support(evidence, event.side)
        for relation in self.relations:
            left, right = events.get(relation.source), events.get(relation.target)
            if left is None or right is None or left.id == right.id:
                raise ValueError("relation requires distinct existing event endpoints")
            if relation.context != left.context or left.side != right.side:
                raise ValueError("relation context/side differs from its source event")
            if relation.kind != "references" and left.context != right.context:
                raise ValueError("relation crosses attributed contexts")
            for evidence in relation.evidence:
                support(evidence, left.side)
        for kind in ("part_of", "before", "causes"):
            acyclic(((r.source, r.target) for r in self.relations if r.kind == kind), kind)
        for detail in details.values():
            detail_unit = units.get(detail.unit)
            support(detail.support, "recall")
            if (
                detail_unit is None
                or detail_unit.kind != "recall"
                or not contained(detail.support, detail_unit.support)
            ):
                raise ValueError("detail lies outside its recall unit's exact support")
            if detail.event:
                detail_event = events.get(detail.event)
                if detail_event is None or detail_event.side != "recall":
                    raise ValueError("detail event must belong to recall")
                if not contained_in(detail.support, detail_event.evidence):
                    raise ValueError("detail evidence lies outside its recall event")
        slots: set[tuple[str, str]] = set()
        for binding in self.bindings:
            slot = (binding.detail, binding.reference.interpretation)
            if binding.detail not in details or slot in slots:
                raise ValueError("foreign or duplicate detail binding")
            slots.add(slot)
            hypotheses = indexed(binding.reference.hypotheses, "hypothesis")
            for hypothesis in hypotheses.values():
                for target in hypothesis.targets:
                    if target not in units or units[target].kind == "recall":
                        raise ValueError("reference target must be an existing source unit")
                if hypothesis.kind == "broad" and units[hypothesis.targets[0]].kind != "scene":
                    raise ValueError("broad reference requires a scene container")
            assessed: set[str] = set()
            for assessment in binding.assessments:
                if assessment.hypothesis not in hypotheses or assessment.hypothesis in assessed:
                    raise ValueError("foreign or duplicate fidelity hypothesis")
                assessed.add(assessment.hypothesis)
                for evidence in assessment.evidence:
                    support(evidence)
                    hypothesis = hypotheses[assessment.hypothesis]
                    if isinstance(evidence, PlaybackSupport):
                        if not account_version_at_least(self.schema_version, 8):
                            raise ValueError("playback assessment evidence requires account v8")
                        if not contained_in(
                            evidence, (units[target].support for target in hypothesis.targets)
                        ):
                            raise ValueError(
                                "native fidelity evidence lies outside its source hypothesis"
                            )
                    if hypothesis.kind != "external" and assessment.grade in (
                        "supported",
                        "contradicted",
                        "gist-detail-error",
                        "invented",
                    ):
                        if not contained_in(
                            evidence, (units[t].support for t in hypothesis.targets)
                        ):
                            raise ValueError("fidelity evidence lies outside its source hypothesis")
        required = {s.sha256 for s in sources.values()}
        if not required <= set(self.recipe.input_sha256):
            raise ValueError("recipe does not bind all source/recall document inputs")
        return self


class Account(_AccountFields):
    """One validated paired account; absent information stays absent."""

    schema_version: Literal[
        "storymodel.account/v1", "storymodel.account/v2", "storymodel.account/v3"
    ] = "storymodel.account/v1"
    contexts: tuple[Context, ...]

    @classmethod
    def model_json_schema(cls, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Export the historical wire schema; old tags still refuse all native evidence."""
        from ._legacy import legacy_account_schema

        return legacy_account_schema(*args, **kwargs)


def validate_account(value: Account | str | bytes) -> Account:
    """Revalidate even model_copy/model_construct results at every public operation."""
    if isinstance(value, _AccountFields) and not isinstance(value, Account):
        raise ValueError("legacy account consumer cannot accept a different wire version")
    if isinstance(value, Account):
        return _validate_instance(Account, value)
    return Account.model_validate_json(canonical(strict_json(value)))


def account_digest(value: Account) -> str:
    return digest(validate_account(value).model_dump(mode="json"))
