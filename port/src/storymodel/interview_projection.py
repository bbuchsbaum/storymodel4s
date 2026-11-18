"""Project evidenced recall graph claims into participant-owned, scoreable detail occurrences."""

import re
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from ._admission import Quote
from ._base import Digest, Model, Name, _validate_instance
from .detail_admission import (
    DetailDraft,
    DetailProposal,
    DetailUnitProposal,
    admit_details,
    detail_request_digest,
    prepare_details,
)
from .interview import Boundary, _utf16_offsets, prepare_interview
from .interview_induction import EpisodeReadings
from .interview_protocol import InterviewProtocol
from .interview_routing import DetailWeight, InterviewDetailWeights
from .interview_scores import Facet
from .interview_scoring import _unit_details
from .interview_structure import (
    MentalFact,
    MentalKind,
    Modality,
    PerceptualFact,
    Reading,
    RelationFact,
    SituationFact,
    StructuralReadings,
    Unassessed,
)
from .model import (
    Account,
    Document,
    Event,
    Evidence,
    Recipe,
    Span,
    State,
    Support,
    text_evidence,
    text_support,
)
from .rich_account import RichAccount, SupportedAccount, require_text_account, upgrade_account
from .serialization import canonical, digest

# These are graph predicate lemmas. Transcript words and entity labels do not classify a fact.
_SENSES: dict[str, Modality] = {
    "see": "visual",
    "hear": "auditory",
    "smell": "olfactory",
    "taste": "gustatory",
}
_MENTAL: dict[str, MentalKind] = {
    "think": "thought",
    "believe": "belief",
    "intend": "intention",
    "fear": "emotion",
    "doubt": "uncertainty",
}

type _Kind = Literal[
    "event", "participant", "spatial", "temporal", "attribute", "relation", "perceptual", "mental"
]
type _Source = (
    tuple[Literal["event", "state", "circumstance", "relation", "temporal-claim"], Name]
    | tuple[Literal["role"], Name, Name, Name]
    | tuple[Literal["unit-time", "unit-place"], Name, Name]
    | tuple[Literal["experience"], Name, Name]
)


class ProjectedFact(Model):
    """A graph fact's outcome, with its graph reference and observed participant ownership."""

    source: _Source
    outcome: Literal[
        "projected",
        "outside-response",
        "prior-inventory",
        "indistinguishable",
        "out-of-scope",
        "already-in-graph",
        "no-unique-quote",
    ]
    unit: Name | None
    detail: Name | None = None


class InterviewProjection(Model):
    """An admitted detail account and the inputs to its traditional and structural profiles."""

    schema_version: Literal[
        "storymodel.interview-projection/v1", "storymodel.interview-projection/v2"
    ] = "storymodel.interview-projection/v1"
    interview_sha256: Digest
    graph_sha256: Digest
    unit_readings_sha256: Digest | None
    facts: tuple[ProjectedFact, ...]
    account: RichAccount
    weights: InterviewDetailWeights
    structure: StructuralReadings


@dataclass(frozen=True)
class _Fact:
    source: _Source
    evidence: Evidence
    kind: _Kind
    facet: Facet
    reading: Reading
    situation: str | None
    anchor: str | None = None


def _experience(s: Event | State) -> _Fact | None:
    if isinstance(s, State) and (s.polarity != "positive" or s.modality != "asserted"):
        return None
    holders = [p.entity for p in s.participants if p.role == "experiencer"]
    if len(holders) != 1:
        return None
    source: _Source = ("experience", s.id, holders[0])
    lemma = s.predicate.casefold()
    if lemma in _SENSES:
        perception = PerceptualFact(modality=_SENSES[lemma], situation=s.id)
        return _Fact(source, s.evidence, "perceptual", "perceptual", perception, s.id)
    if lemma in _MENTAL:
        mental = MentalFact(state=_MENTAL[lemma])
        return _Fact(source, s.evidence, "mental", "thought-emotion", mental, s.id)
    return None


def _facts(graph: RichAccount, experience_predicates: bool) -> Iterator[_Fact | ProjectedFact]:
    entities = {e.id: e.label for e in graph.entities}
    narrated = {c.id for c in graph.contexts if c.kind == "narrated"}
    for s in graph._situations():
        reading = SituationFact(kind="situation", situation=s.id)
        event = isinstance(s, Event)
        experience = _experience(s) if experience_predicates and s.context in narrated else None
        yield experience or _Fact(
            ("event" if event else "state", s.id),
            s.evidence,
            "event" if event else "attribute",
            "event" if event else "other",
            reading,
            s.id,
        )
        for role in s.participants:
            place = role.role == "location"
            yield _Fact(
                ("role", s.id, role.role, role.entity),
                role.evidence,
                "spatial" if place else "participant",
                "place" if place else "event",
                SituationFact(kind="place-anchor", situation=s.id) if place else reading,
                s.id,
                entities[role.entity] if place else None,
            )
    for c in graph.circumstances:
        time = c.kind == "time"
        yield _Fact(
            ("circumstance", c.id),
            c.evidence,
            "temporal" if time else "attribute",
            "time" if time else "other",
            SituationFact(kind="time-anchor" if time else "situation", situation=c.situation),
            c.situation,
            c.label if time else None,
        )
    for r in graph.relations:
        if r.kind in ("before", "causes"):
            yield _Fact(
                ("relation", r.id),
                r.evidence,
                "relation",
                "time" if r.kind == "before" else "event",
                RelationFact(claim=r.id),
                None,
            )
        else:
            yield ProjectedFact(source=("relation", r.id), outcome="out-of-scope", unit=None)
    for t in graph.temporal_relations:
        if (
            t.status in ("surface-explicit", "human-adjudicated")
            and t.relation != "unclear"
            and t.evidence
        ):
            yield _Fact(
                ("temporal-claim", t.id),
                t.evidence,
                "relation",
                "time",
                RelationFact(claim=t.id),
                None,
            )
        else:
            yield ProjectedFact(source=("temporal-claim", t.id), outcome="out-of-scope", unit=None)


def _support(evidence: Evidence) -> Support:
    parts = text_evidence(evidence)
    spans: list[Span] = []
    for span in sorted((s for p in parts for s in p.spans), key=lambda s: (s.start, s.end)):
        if spans and span.start <= spans[-1].end:
            spans[-1] = Span(start=spans[-1].start, end=max(spans[-1].end, span.end))
        else:
            spans.append(span)
    return Support(document=parts[0].document, spans=tuple(spans))


def _unique_span(text: str, label: str, lo: int, hi: int, offsets: list[int]) -> Span | None:
    if not any(c.isalnum() for c in label):
        return None
    # A lookahead counts overlapping phrases. Include the adjacent scalar when testing
    # the right boundary so a speaker change inside a word cannot create an anchor.
    pattern = re.compile(r"(?<!\w)(?=(" + re.escape(label) + r")(?!\w))")
    found = None
    for m in pattern.finditer(text, lo, min(hi + 1, len(text))):
        if m.end(1) <= hi:
            if found is not None:
                return None
            found = Span(start=offsets[m.start(1)], end=offsets[m.end(1)])
    return found


def _unit_anchors(
    data: EpisodeReadings,
    document: Document,
    bounds: list[tuple[int, int, str]],
    active: set[str],
    graph_anchors: set[tuple[str, _Kind, str]],
) -> Iterator[tuple[str, _Fact | ProjectedFact]]:
    offsets = _utf16_offsets(document.text)
    for start, end, unit in bounds:
        row = data.units[unit]
        lo, hi = bisect_right(offsets, start) - 1, bisect_right(offsets, end) - 1
        for time, labels in ((True, row.times), (False, row.locations)):
            kind: _Kind = "temporal" if time else "spatial"
            for label in labels:
                source: _Source = ("unit-time" if time else "unit-place", unit, label)
                if unit not in active:
                    yield unit, ProjectedFact(source=source, outcome="prior-inventory", unit=unit)
                elif (unit, kind, label) in graph_anchors:
                    yield unit, ProjectedFact(source=source, outcome="already-in-graph", unit=unit)
                elif (span := _unique_span(document.text, label, lo, hi, offsets)) is not None:
                    yield (
                        unit,
                        _Fact(
                            source,
                            (Support(document=document.id, spans=(span,)),),
                            kind,
                            "time" if time else "place",
                            Unassessed(reason="no linked situation"),
                            None,
                        ),
                    )
                else:
                    yield unit, ProjectedFact(source=source, outcome="no-unique-quote", unit=unit)


def project_interview_details(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    recall_account: SupportedAccount,
    *,
    boundary: Boundary = "turn",
    unit_readings: EpisodeReadings | None = None,
    experience_predicates: bool = False,
) -> InterviewProjection:
    """Project graph claims whose complete support belongs to a single participant response."""
    prepared = prepare_interview(protocol, raw, participant, boundary=boundary)
    if not isinstance(experience_predicates, bool):
        raise ValueError("experience_predicates must be a boolean")
    method = (
        "interview graph projection with English experience predicates/v1"
        if experience_predicates
        else "interview graph projection/v1"
    )
    checked = require_text_account(recall_account)
    population = _unit_details(prepared, checked)
    if checked.details:
        raise ValueError("project from the graph snapshot before detail admission")
    graph = upgrade_account(checked) if isinstance(checked, Account) else checked
    graph_sha = digest(checked.model_dump(mode="json"))
    interview_sha = digest(prepared.model_dump(mode="json"))
    # Prepared interview units always have one continuous span in the same canonical document.
    bounds = sorted(
        (text_support(u.support).spans[0].start, text_support(u.support).spans[0].end, u.id)
        for u in prepared.account.units
    )
    starts = [a for a, _, _ in bounds]
    selected = tuple(
        r.owner.unit for r in population if r.inventory is None or r.inventory.status != "completed"
    )
    active = set(selected)
    receipts: dict[_Source, ProjectedFact] = {}
    grouped: dict[tuple[str, _Kind, Support], list[_Fact]] = defaultdict(list)
    graph_anchors = set()
    for fact in _facts(graph, experience_predicates):
        if isinstance(fact, ProjectedFact):
            receipts[fact.source] = fact
            continue
        support = _support(fact.evidence)
        i = bisect_right(starts, support.spans[0].start) - 1
        unit = bounds[i][2] if i >= 0 and support.spans[-1].end <= bounds[i][1] else None
        if unit is None or unit not in active:
            receipts[fact.source] = ProjectedFact(
                source=fact.source,
                outcome="outside-response" if unit is None else "prior-inventory",
                unit=unit,
            )
        else:
            grouped[(unit, fact.kind, support)].append(fact)
            if fact.anchor is not None:
                graph_anchors.add((unit, fact.kind, fact.anchor))
    data = _validate_instance(EpisodeReadings, unit_readings) if unit_readings is not None else None
    readings_sha = None
    if data is not None:
        data.check(prepared)
        readings_sha = digest(data.model_dump(mode="json"))
        for item in _unit_anchors(
            data, prepared.account.documents[0], bounds, active, graph_anchors
        ):
            unit, fact = item
            if isinstance(fact, ProjectedFact):
                receipts[fact.source] = fact
            else:
                group = (unit, fact.kind, text_support(fact.evidence[0]))
                # The account identifies occurrences by kind and quoted spans. A
                # literal alias supplies no second occurrence or better situation link.
                if group in grouped:
                    receipts[fact.source] = ProjectedFact(
                        source=fact.source, outcome="already-in-graph", unit=unit
                    )
                else:
                    grouped[group].append(fact)
    drafts: dict[str, list[DetailDraft]] = defaultdict(list)
    by_key = {}
    encoded = prepared.account.documents[0].text.encode("utf-16-le")
    for (unit, kind, support), facts in grouped.items():
        if len(facts) > 1:
            for f in facts:
                receipts[f.source] = ProjectedFact(
                    source=f.source, outcome="indistinguishable", unit=unit
                )
            continue
        f = facts[0]
        key = digest(f.source)
        by_key[key] = f
        drafts[unit].append(
            DetailDraft(
                key=key,
                kind=kind,
                address="unresolved",
                discourse="content",
                situation=f.situation,
                quotes=tuple(
                    Quote(span=s, text=encoded[2 * s.start : 2 * s.end].decode("utf-16-le"))
                    for s in support.spans
                ),
            )
        )
    projected = graph
    weights = {}
    readings = {}
    if selected:
        request = prepare_details(graph, selected)
        proposal = DetailProposal(
            schema_version="storymodel.detail-proposal/v1",
            request_sha256=detail_request_digest(request),
            units=tuple(
                DetailUnitProposal(
                    unit=u,
                    status="search-limited",
                    reason="evidenced recall graph facts only",
                    details=tuple(sorted(drafts[u], key=lambda d: (d.quotes[0].span.start, d.key))),
                )
                for u in selected
            ),
        )
        admission = admit_details(request, canonical(proposal.model_dump(mode="json")))
        projected = admission.account
        for receipt in admission.receipts:
            if receipt.status != "partial":
                raise ValueError(f"projected details failed admission: {receipt.reason}")
            for key, detail in receipt.accepted.items():
                f = by_key[key]
                receipts[f.source] = ProjectedFact(
                    source=f.source, outcome="projected", unit=receipt.unit, detail=detail
                )
                weights[detail] = DetailWeight(count_mass=1, facets={f.facet: 1})
                readings[detail] = f.reading
    permission: Literal["allowed", "denied"] = (
        "allowed"
        if graph.export_permission == prepared.account.export_permission == "allowed"
        and (data is None or data.export_permission == "allowed")
        else "denied"
    )
    projected = RichAccount.model_validate(
        projected.model_copy(
            update={
                "recipe": Recipe(
                    name=method,
                    input_sha256=(
                        *(d.sha256 for d in graph.documents),
                        graph_sha,
                        interview_sha,
                        *((readings_sha,) if readings_sha else ()),
                    ),
                ),
                "export_permission": permission,
            }
        )
    )
    return InterviewProjection(
        schema_version=(
            "storymodel.interview-projection/v2"
            if experience_predicates
            else "storymodel.interview-projection/v1"
        ),
        interview_sha256=interview_sha,
        graph_sha256=graph_sha,
        unit_readings_sha256=readings_sha,
        facts=tuple(receipts[k] for k in sorted(receipts)),
        account=projected,
        weights=InterviewDetailWeights.bind(
            projected, origin=method, details=weights, export_permission=permission
        ),
        structure=StructuralReadings.bind(projected, origin=method, readings=readings),
    )
