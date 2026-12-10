"""Project evidenced recall graph claims into participant-owned, scoreable detail occurrences."""

import re
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from ._admission import Quote
from ._base import Digest, Model, Name, _validate_instance
from .chart_evidence import AccountCharts, ChartObservation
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
    account_version_at_least,
    text_evidence,
    text_support,
)
from .proposition import ConceptKind, EmbeddingKind, NodeTarget, ParticipantRole, Polarity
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
    | tuple[Literal["chart-embedding"], Name, Name, EmbeddingKind, Name]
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
        "unresolved-holder",
        "missing-alignment",
    ]
    unit: Name | None
    detail: Name | None = None
    chart_holder: Name | None = Field(default=None, exclude_if=lambda value: value is None)


class InterviewProjection(Model):
    """An admitted detail account and the inputs to its traditional and structural profiles."""

    schema_version: Literal[
        "storymodel.interview-projection/v1",
        "storymodel.interview-projection/v2",
        "storymodel.interview-projection/v3",
    ] = "storymodel.interview-projection/v1"
    interview_sha256: Digest
    graph_sha256: Digest
    unit_readings_sha256: Digest | None
    charts_sha256: Digest | None = Field(default=None, exclude_if=lambda value: value is None)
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
    chart_holder: str | None = None


_EMBEDDED_STATES: dict[EmbeddingKind, MentalKind] = {
    EmbeddingKind.BELIEF: "belief",
    EmbeddingKind.INTENTION: "intention",
    EmbeddingKind.DESIRE: "desire",
    EmbeddingKind.MEMORY: "thought",
}


def _embedded_facts(obs: ChartObservation) -> Iterator[_Fact | ProjectedFact]:
    chart = obs.chart
    head = chart.focus
    embeddings = chart.embedded
    if not embeddings:
        return
    head_kinds = {e.kind for e in embeddings if e.container == head}
    state = _EMBEDDED_STATES.get(next(iter(head_kinds))) if len(head_kinds) == 1 else None
    if (
        head is None
        or chart.concepts[head].kind != ConceptKind.PREDICATE
        or chart.polarity_of(head) != Polarity.POSITIVE
        or chart.embedding_kinds(head)
    ):
        state = None

    # Each alignment is indexed once even when a predicate has many complements.
    aligned: dict[str, list[Support]] = defaultdict(list)
    role_support: list[Support] = []
    if head is not None and state is not None:
        frame = chart.concepts[head].frame
        # Only these bundled senses license interpreting an ARG0 agent as a mental holder.
        agent_holder = (
            frame is not None
            and frame.namespace == "propbank"
            and (
                (frame.id == "want-01" and state == "desire")
                or (frame.id == "think-01" and state == "belief")
            )
        )
        holder_roles = {
            r
            for r in chart.relations_from(head)
            if r.role.normalized == ParticipantRole.EXPERIENCER
            or (agent_holder and r.role.source.tag == "numbered" and r.role.source.value == 0)
        }
        targets = {r.to for r in holder_roles}
        target = next(iter(targets)) if len(targets) == 1 else None
        holder = (
            target.id
            if isinstance(target, NodeTarget)
            and chart.concepts[target.id].kind in (ConceptKind.ENTITY, ConceptKind.NAME)
            and all(
                r.role.normalized in (ParticipantRole.AGENT, ParticipantRole.EXPERIENCER)
                for r in holder_roles
            )
            else None
        )
        for a in obs.alignments:
            if isinstance(a.target, tuple):
                for node in a.target:
                    aligned[node].append(a.support)
            elif a.target in holder_roles and holder is not None:
                role_support.append(a.support)
    else:
        holder = None

    for e in embeddings:
        source: _Source = ("chart-embedding", obs.id, e.container, e.kind, e.content)
        if (
            state is None
            or e.container != head
            or chart.concepts[e.content].kind != ConceptKind.PREDICATE
        ):
            yield ProjectedFact(source=source, outcome="out-of-scope", unit=obs.owner)
            continue
        if holder is None:
            yield ProjectedFact(source=source, outcome="unresolved-holder", unit=obs.owner)
            continue
        parts = [aligned[node] for node in (e.container, holder, e.content)]
        if not all(parts):
            yield ProjectedFact(
                source=source, outcome="missing-alignment", unit=obs.owner, chart_holder=holder
            )
            continue
        yield _Fact(
            source,
            tuple(s for part in (*parts, role_support) for s in part),
            "mental",
            "thought-emotion",
            MentalFact(state=state),
            None,
            chart_holder=holder,
        )


def _experience(s: Event | State, *, qualified_events: bool) -> _Fact | None:
    if isinstance(s, State) and (s.polarity != "positive" or s.modality != "asserted"):
        return None
    if (
        isinstance(s, Event)
        and qualified_events
        and (
            s.qualifiers is None
            or s.qualifiers.polarity != "positive"
            or s.qualifiers.modality != "asserted"
        )
    ):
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
    qualified_events = account_version_at_least(graph.schema_version, 10)
    for s in graph._situations():
        reading = SituationFact(kind="situation", situation=s.id)
        event = isinstance(s, Event)
        experience = (
            _experience(s, qualified_events=qualified_events)
            if experience_predicates and s.context in narrated
            else None
        )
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
    mental_charts: AccountCharts | None = None,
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
    charts_sha = None
    chart_units: set[str] | None = None
    if mental_charts is None:
        observations_to_project = _facts(graph, experience_predicates)
    else:
        if unit_readings is not None or experience_predicates:
            raise ValueError("mental chart coding is a separate counting method from graph coding")
        charts = _validate_instance(AccountCharts, mental_charts)
        observations = charts._bind(checked, "recall")
        chart_units = set(observations)
        if observations.keys() - {u.id for u in prepared.account.units}:
            raise ValueError("mental charts require participant response units as owners")
        observations_to_project = (
            fact for obs in observations.values() for fact in _embedded_facts(obs)
        )
        charts_sha = digest(charts.model_dump(mode="json"))
        method = "interview embedded mental propositions/v1"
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
    for fact in observations_to_project:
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
                chart_holder=fact.chart_holder,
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
                    source=f.source,
                    outcome="indistinguishable",
                    unit=unit,
                    chart_holder=f.chart_holder,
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
                    reason="aligned embedded mental propositions only"
                    if charts_sha
                    else "evidenced recall graph facts only",
                    details=tuple(sorted(drafts[u], key=lambda d: (d.quotes[0].span.start, d.key))),
                )
                if chart_units is None or u in chart_units
                else DetailUnitProposal(
                    unit=u, status="not-attempted", reason="no response chart supplied"
                )
                for u in selected
            ),
        )
        admission = admit_details(request, canonical(proposal.model_dump(mode="json")))
        projected = admission.account
        for receipt in admission.receipts:
            if (
                chart_units is not None
                and receipt.unit not in chart_units
                and receipt.status == "not-attempted"
            ):
                continue
            if receipt.status != "partial":
                raise ValueError(f"projected details failed admission: {receipt.reason}")
            for key, detail in receipt.accepted.items():
                f = by_key[key]
                receipts[f.source] = ProjectedFact(
                    source=f.source,
                    outcome="projected",
                    unit=receipt.unit,
                    detail=detail,
                    chart_holder=f.chart_holder,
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
                        *((charts_sha,) if charts_sha else ()),
                    ),
                ),
                "export_permission": permission,
            }
        )
    )
    return InterviewProjection(
        schema_version=(
            "storymodel.interview-projection/v3"
            if charts_sha
            else "storymodel.interview-projection/v2"
            if experience_predicates
            else "storymodel.interview-projection/v1"
        ),
        interview_sha256=interview_sha,
        graph_sha256=graph_sha,
        charts_sha256=charts_sha,
        unit_readings_sha256=readings_sha,
        facts=tuple(receipts[k] for k in sorted(receipts)),
        account=projected,
        weights=InterviewDetailWeights.bind(
            projected, origin=method, details=weights, export_permission=permission
        ),
        structure=StructuralReadings.bind(projected, origin=method, readings=readings),
    )
