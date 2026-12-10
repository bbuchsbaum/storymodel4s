"""Reconstruct source occurrences and retain the Scala fields outside the live account."""

from collections import defaultdict
from collections.abc import Iterable
from graphlib import TopologicalSorter
from typing import Any, Literal

from ._base import Model, Name
from .model import (
    Context,
    Document,
    Entity,
    Event,
    ExtendedContext,
    Participation,
    Span,
    State,
    Support,
)
from .proposition import ParticipantRole
from .scala_archive_participants import ArchiveParticipant, archive_participants
from .scala_summary_import import _intervals
from .scala_text_model import (
    ScalaClaimMeta,
    ScalaTextInterval,
    _array,
    _claim,
    _field,
    _id,
    _object,
    _spans,
    _stated,
    _string,
)
from .segment_summaries import SummaryAlternative


class ArchiveHolder(Model):
    """The archive names an entity or records the reason attribution was unresolved."""

    holder: Literal["named", "unattributed"]
    entity: Name | None = None
    gap: Literal["no-candidate", "several-candidates", "unresolved-candidate"] | None = None


class ArchiveAttribute(Model):
    """An entity attribute remains scoped to its archived context and claim."""

    context: Name
    key: str
    value: str
    claim: Name


class CustomEntityType(Model):
    type: Literal["Custom"]
    namespace: str
    label: str


class EntityDescription(Model):
    """Original entity classification and alternative readings, available for inspection."""

    entity_type: Literal["Person", "Group", "Object", "Location", "Abstract"] | CustomEntityType
    mentions: tuple[Name, ...]
    attributes: tuple[ArchiveAttribute, ...]
    alternatives: tuple[SummaryAlternative, ...]


class SituationDescription(Model):
    """The Python predicate keeps the lemma. The archive retains the producer's other wording."""

    description: str
    mentions: tuple[Name, ...]
    frame: str | None
    gloss: str


class SourceNodeBindings(Model):
    """Bind historical IDs, claim owners, qualifications and provenance to the live account."""

    context_ids: dict[Name, Name]
    entity_ids: dict[Name, Name]
    situation_ids: dict[Name, Name]
    claim_metadata: dict[Name, ScalaClaimMeta]
    claim_owners: dict[Name, Name]
    holders: dict[Name, ArchiveHolder]
    entity_descriptions: dict[Name, EntityDescription]
    situation_descriptions: dict[Name, SituationDescription]

    def _summary_premises(self) -> dict[str, str]:
        """Translate only claim owners represented in the Python summary premise vocabulary."""
        result = {}
        for archive_claim, owner in self.claim_owners.items():
            kind, _, key = owner.partition(":")
            if kind == "situation":
                result[archive_claim] = self.situation_ids[key]
            elif kind in ("temporal", "causal", "circumstance"):
                result[archive_claim] = key
        return result


class SourceNodes(Model):
    retained_participants: tuple[ArchiveParticipant, ...] = ()
    contexts: tuple[Context | ExtendedContext, ...]
    entities: tuple[Entity, ...]
    events: tuple[Event, ...]
    states: tuple[State, ...]
    bindings: SourceNodeBindings


def text_support_for(spans: Iterable[ScalaTextInterval], document: str) -> Support:
    """Normalize positive intervals into an exact Python text support."""
    pairs = _intervals((span.start, span.end) for span in spans)
    if not pairs or any(start == end for start, end in pairs):
        raise ValueError("source occurrence requires nonempty text spans")
    return Support(document=document, spans=tuple(Span(start=a, end=b) for a, b in pairs))


_CONTEXTS: dict[str, tuple[type[Context] | type[ExtendedContext], str]] = {
    "NarratedWorld": (Context, "narrated"),
    "Speech": (Context, "reported"),
    "Belief": (Context, "believed"),
    "Intention": (Context, "intended"),
    "Desire": (ExtendedContext, "desire"),
    "Memory": (ExtendedContext, "memory"),
    "Imagination": (ExtendedContext, "imagination"),
    "Hypothetical": (ExtendedContext, "hypothetical"),
    "Counterfactual": (ExtendedContext, "counterfactual"),
}
_UNHELD = {"NarratedWorld", "Hypothetical", "Counterfactual"}


def _context_kind(raw: Any) -> tuple[str, ArchiveHolder | None]:
    if isinstance(raw, str):
        if raw not in _UNHELD:
            raise ValueError("holder-bearing context requires a holder record")
        return raw, None
    obj = _object(raw, "context.kind")
    kind = _string(_field(obj, "type", "context.kind"), "context.kind.type")
    if kind in _UNHELD or kind not in _CONTEXTS:
        raise ValueError("unknown or holderless context kind with holder record")
    holder = ArchiveHolder.model_validate(_field(obj, "holder", "context.kind"))
    if (holder.entity is not None) != (holder.holder == "named") or (holder.gap is not None) != (
        holder.holder == "unattributed"
    ):
        raise ValueError("archive context holder requires exactly its entity or attribution gap")
    return kind, holder


def _mentions(node: dict[str, Any]) -> tuple[str, ...]:
    result = tuple(
        _id(x, "mention ID") for x in _array(_field(node, "mentions", "node"), "node.mentions")
    )
    if not result:
        raise ValueError("archived occurrence must have a mention")
    return result


def build_source_nodes(
    graph: dict[str, Any],
    doc: Document,
    units: dict[str, ScalaTextInterval],
    endpoints: frozenset[int],
    *,
    extended_roles: bool = False,
    event_qualifiers: bool = False,
) -> SourceNodes:
    """Convert graph nodes from the same checked envelope as the canonical document."""
    claims: dict[str, ScalaClaimMeta] = {}
    owners: dict[str, str] = {}

    def own(meta: ScalaClaimMeta, owner: str) -> str:
        if meta.id in claims:
            raise ValueError(f"duplicate archived claim ID {meta.id!r}")
        claims[meta.id], owners[meta.id] = meta, owner
        return meta.id

    def meta(record: dict[str, Any], owner: str) -> ScalaClaimMeta:
        return _claim(_field(record, "meta", owner), owner + ".meta", units, endpoints)

    def support(record: dict[str, Any], owner: str) -> Support:
        return text_support_for(
            _spans(_field(record, "support", owner), owner + ".support", units, endpoints), doc.id
        )

    def records(family: str) -> dict[str, Any]:
        return _object(_field(graph, family, "$.graph"), "$.graph." + family)

    def identity(key: str, node: dict[str, Any], family: str) -> str:
        if key != _id(_field(node, "id", family), family + ".id"):
            raise ValueError(f"{family} map key/ID mismatch")
        return f"{family}:{key}"

    contexts_wire = records("contexts")
    ordering: TopologicalSorter[str] = TopologicalSorter()
    for key, item in contexts_wire.items():
        record = _object(item, "context")
        identity(key, record, "context")
        parent = record.get("parent")
        if parent is None:
            ordering.add(key)
        else:
            parent = _id(parent, "context.parent")
            if parent not in contexts_wire:
                raise ValueError("foreign context parent")
            ordering.add(key, parent)
    contexts: dict[str, Context | ExtendedContext] = {}
    holders: dict[str, ArchiveHolder] = {}
    for key in ordering.static_order():
        record = contexts_wire[key]
        owner = f"context:{key}"
        own(meta(record, owner), owner)
        kind, holder = _context_kind(_field(record, "kind", owner))
        parent = record.get("parent")
        context_type, python_kind = _CONTEXTS[kind]
        contexts[key] = context_type.model_validate(
            {
                "side": "source",
                "kind": python_kind,
                "parent": contexts[parent].id if parent else None,
                "evidence": (support(record, owner),),
            }
        )
        if holder:
            holders[key] = holder

    entities: dict[str, Entity] = {}
    descriptions: dict[str, EntityDescription] = {}
    for key, item in sorted(records("entities").items()):
        record = _object(item, "entity")
        owner = identity(key, record, "entity")
        own(meta(record, owner), owner)
        label = _stated(_field(record, "label", owner), owner + ".label", units, endpoints)
        own(label.meta, f"entity-label:{key}")
        attrs = []
        for i, item in enumerate(
            _array(_field(record, "attributes", owner), owner + ".attributes")
        ):
            attr = _object(item, "attribute")
            context = _id(_field(attr, "context", "attribute"), "attribute.context")
            if context not in contexts:
                raise ValueError("foreign scoped attribute context")
            attr_owner = f"entity-attribute:{key}:{i}"
            attrs.append(
                ArchiveAttribute(
                    context=context,
                    key=_field(attr, "key", attr_owner),
                    value=_field(attr, "value", attr_owner),
                    claim=own(meta(attr, attr_owner), attr_owner),
                )
            )
        entities[key] = Entity.create(doc.id, label.text, (support(record, owner),))
        descriptions[key] = EntityDescription(
            entity_type=_field(record, "entityType", owner),
            mentions=_mentions(record),
            attributes=tuple(attrs),
            alternatives=label.alternatives,
        )
    if any(
        holder.entity is not None and holder.entity not in entities for holder in holders.values()
    ):
        raise ValueError("foreign context holder entity")

    situations = records("situations")
    roles: dict[str, list[Participation]] = defaultdict(list)
    role_spans: dict[tuple[str, str, str], list[ScalaTextInterval]] = defaultdict(list)
    retained_roles = []
    for i, row in enumerate(archive_participants(graph, units, endpoints)):
        role = row.role
        if extended_roles and row.retention_reason is not None:
            retained_roles.append(row)
            continue
        if not isinstance(role, ParticipantRole) or (
            not extended_roles and role.value not in ("agent", "patient", "experiencer", "location")
        ):
            raise ValueError("participant role has no live Python projection")
        own(row.meta, f"participant:{i}")
        spans = [s for e in row.meta.evidence for s in e.spans or ()]
        if extended_roles:
            role_spans[row.situation, row.entity, role.value].extend(spans)
        else:
            roles[row.situation].append(
                Participation.model_validate(
                    {
                        "entity": entities[row.entity].id,
                        "role": role.value,
                        "evidence": (text_support_for(spans, doc.id),),
                    }
                )
            )
    for (sid, eid, role_name), citations in role_spans.items():
        roles[sid].append(
            Participation.model_validate(
                {
                    "entity": entities[eid].id,
                    "role": role_name,
                    "evidence": (text_support_for(citations, doc.id),),
                }
            )
        )

    events = []
    states = []
    situation_ids = {}
    wording = {}
    for key, item in sorted(situations.items()):
        wrapper = _object(item, "situation")
        tag = _field(wrapper, "type", "situation")
        record = _object(_field(wrapper, "node", "situation"), "situation.node")
        owner = identity(key, record, "situation")
        own(meta(record, owner), owner)
        context = _id(_field(record, "context", owner), owner + ".context")
        if context not in contexts:
            raise ValueError("foreign situation context")
        predicate = _object(_field(record, "predicate", owner), owner + ".predicate")
        shape = {
            "context": contexts[context].id,
            "predicate": _field(predicate, "lemma", "predicate"),
            "side": "source",
            "participants": tuple(roles[key]),
            "evidence": (support(record, owner),),
        }
        polarity = _string(_field(record, "polarity", owner), owner + ".polarity")
        modality = _string(_field(record, "modality", owner), owner + ".modality")
        if tag == "State":
            if polarity not in ("Positive", "Negative", "Unknown") or modality not in (
                "Asserted",
                "Possible",
                "Probable",
                "Necessary",
                "Intended",
                "Desired",
                "Counterfactual",
                "Reported",
                "Unknown",
            ):
                raise ValueError("unknown archived state qualifier")
            state = State.model_validate(
                {**shape, "polarity": polarity.lower(), "modality": modality.lower()}
            )
            states.append(state)
            situation_ids[key] = state.id
        elif tag == "Event":
            aspect = record.get("aspect")
            if event_qualifiers:
                qualifiers = {"polarity": polarity, "modality": modality}
                if aspect is not None:
                    qualifiers["aspect"] = _string(aspect, owner + ".aspect")
                # The Scala codec spells each enum case in title case. Event validates
                # the vocabulary, including the distinction between Unknown and no aspect.
                if any(value != value.capitalize() for value in qualifiers.values()):
                    raise ValueError("unknown archived event qualifier")
                shape["qualifiers"] = {key: value.lower() for key, value in qualifiers.items()}
            elif (polarity, modality, aspect) != ("Positive", "Asserted", None):
                raise ValueError("event qualifiers have no lossless live projection")
            event = Event.model_validate(shape)
            events.append(event)
            situation_ids[key] = event.id
        else:
            raise ValueError("unknown archived situation type")
        wording[key] = SituationDescription(
            description=_field(record, "description", owner),
            mentions=_mentions(record),
            frame=predicate.get("frame"),
            gloss=_field(predicate, "gloss", "predicate"),
        )
    return SourceNodes(
        retained_participants=tuple(retained_roles),
        contexts=tuple(contexts[k] for k in sorted(contexts)),
        entities=tuple(entities.values()),
        events=tuple(events),
        states=tuple(states),
        bindings=SourceNodeBindings(
            context_ids={k: c.id for k, c in contexts.items()},
            entity_ids={k: e.id for k, e in entities.items()},
            situation_ids=situation_ids,
            claim_metadata=claims,
            claim_owners=owners,
            holders=holders,
            entity_descriptions=descriptions,
            situation_descriptions=wording,
        ),
    )
