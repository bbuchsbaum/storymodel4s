"""Bind a supplied proposition chart to its evidenced occurrence in an independent account."""

from typing import Annotated, Literal, Self
from urllib.parse import quote

from pydantic import Field, field_validator, model_validator

from ._base import Digest, Identified, Model, Name
from .model import (
    LEGACY_ENTITY_ROLES,
    AnyContext,
    Entity,
    Event,
    EventQualifiers,
    Evidence,
    State,
    Support,
    account_version_at_least,
    contained_in,
    text_evidence,
)
from .proposition import (
    CompatibilityReport,
    Concept,
    ConceptKind,
    EmbeddedProposition,
    EmbeddingKind,
    NodeTarget,
    ParticipantRole,
    Polarity,
    PropositionChart,
    PropositionRelation,
    RoleAssignment,
    SourceRole,
)
from .rich_account import SupportedAccount, require_text_account
from .sequence import Facet, Probability
from .serialization import digest


class ChartAlignment(Model):
    """One attested span set can support several concepts or one structural relation."""

    target: Annotated[tuple[Name, ...], Field(min_length=1)] | PropositionRelation
    support: Support

    @field_validator("target")
    @classmethod
    def sort_concepts(
        cls, target: tuple[str, ...] | PropositionRelation
    ) -> tuple[str, ...] | PropositionRelation:
        if isinstance(target, tuple):
            if len(set(target)) != len(target):
                raise ValueError("duplicate aligned concept")
            return tuple(sorted(target))
        return target


class ChartObservation(Identified):
    """A producer's chart, source spans, and receipt stay attached to the original occurrence."""

    namespace = "chart-observation"
    owner: Name
    support: Annotated[tuple[Support, ...], Field(min_length=1)]
    producer: Name
    receipt_sha256: Digest
    chart: PropositionChart
    # Event qualifiers retain the source declaration that a proposition chart alone cannot carry.
    event_qualifiers: EventQualifiers | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    alignments: tuple[ChartAlignment, ...] = Field(default=(), exclude_if=lambda value: not value)

    @model_validator(mode="after")
    def check_alignments(self) -> Self:
        if self.event_qualifiers is not None:
            if (
                self.chart.focus is None
                or self.chart.focus not in self.chart.concepts
                or self.chart.concepts[self.chart.focus].kind != ConceptKind.PREDICATE
                or self.chart.polarity_of(self.chart.focus)
                != Polarity(self.event_qualifiers.polarity)
            ):
                raise ValueError(
                    "event-qualified chart requires a predicate focus with matching polarity"
                )
        relations = set(self.chart.relations)
        if len(set(self.alignments)) != len(self.alignments):
            raise ValueError("duplicate chart alignment")
        for item in self.alignments:
            if isinstance(item.target, tuple):
                if any(concept not in self.chart.concepts for concept in item.target):
                    raise ValueError("alignment references an unknown concept")
            elif item.target not in relations:
                raise ValueError("aligned relation is absent from chart")
            if not contained_in(item.support, self.support):
                raise ValueError("alignment support escapes the chart observation")
        return self

    def supports_for(self, target: str | PropositionRelation) -> tuple[Support, ...]:
        """Return the cited spans for this chart element, preserving discontinuities."""
        if isinstance(target, str):
            if target not in self.chart.concepts:
                raise ValueError("unknown chart concept")
            return tuple(
                dict.fromkeys(
                    item.support
                    for item in self.alignments
                    if isinstance(item.target, tuple) and target in item.target
                )
            )
        if target not in self.chart.relations:
            raise ValueError("unknown chart relation")
        return tuple(item.support for item in self.alignments if item.target == target)


def chart_owner_evidence(account: SupportedAccount) -> dict[str, Evidence]:
    """Index accepted situations and input units eligible to own a recorded chart."""
    owners = {s.id: s.evidence for s in account._situations()}
    owners.update((u.id, (u.support,)) for u in account.units if u.kind in ("row", "recall"))
    return owners


class AccountCharts(Model):
    """A sparse chart inventory can be reused only with the account revision it describes."""

    account_sha256: Digest
    observations: tuple[ChartObservation, ...]

    @model_validator(mode="after")
    def unique_owners(self) -> Self:
        if len({r.owner for r in self.observations}) != len(self.observations):
            raise ValueError("two chart observations claim the same occurrence")
        return self

    def lookup(self, account: SupportedAccount, observation_id: str) -> ChartObservation:
        """Resolve a scoring receipt to an observation checked against its original account."""
        account = require_text_account(account)
        if not account.documents:
            raise ValueError("chart lookup requires an account with text")
        records = AccountCharts.model_validate(self)._bind(account, account.documents[0].side)
        for record in records.values():
            if record.id == observation_id:
                return record
        raise ValueError("unknown chart observation ID")

    def _bind(
        self, account: SupportedAccount, side: Literal["source", "recall"]
    ) -> dict[str, ChartObservation]:
        if not account.documents or any(d.side != side for d in account.documents):
            raise ValueError(f"{side} charts require a separate {side} account")
        if digest(account.model_dump(mode="json")) != self.account_sha256:
            raise ValueError(f"{side} chart inventory belongs to a different account revision")
        owners = chart_owner_evidence(account)
        documents = {d.id: d for d in account.documents}
        checked_supports: set[Support] = set()
        for obs in self.observations:
            if obs.owner not in owners:
                raise ValueError(f"unknown {side} chart occurrence")
            if not all(contained_in(s, owners[obs.owner]) for s in obs.support):
                raise ValueError(f"{side} chart support escapes its occurrence")
            for support in (*obs.support, *(a.support for a in obs.alignments)):
                if support not in checked_supports:
                    for span in support.spans:
                        span.slice(documents[support.document].text)
                    checked_supports.add(support)
        situations = {s.id: s for s in account._situations()}
        generated = [r for r in self.observations if r.producer in _GENERATED_PROJECTIONS]
        if generated:
            contexts = {c.id: c for c in account.contexts}
            entities = {e.id: e for e in account.entities}
            for record in generated:
                situation = situations.get(record.owner)
                if situation is None or record != _project(
                    situation, contexts, entities, self.account_sha256, recipe=record.producer
                ):
                    raise ValueError("generated chart differs from the accepted situation")
        for record in self.observations:
            # A unit-owned chart declares qualifiers before any event exists. One recorded on
            # an accepted situation must repeat that event's own declaration.
            # A chart that records no declaration, as a parser's does, must still carry the
            # declared polarity on its focus: chart comparison reads polarity from the chart,
            # so a silent or contrary chart would replace what the event declares.
            accepted = situations.get(record.owner)
            if accepted is None:
                continue
            declared = accepted.qualifiers if isinstance(accepted, Event) else None
            if record.event_qualifiers is not None:
                if record.event_qualifiers != declared:
                    raise ValueError("event-qualified chart differs from the accepted event")
            elif declared is not None:
                chart = record.chart
                if (
                    chart.focus is None
                    or chart.focus not in chart.concepts
                    or chart.concepts[chart.focus].kind != ConceptKind.PREDICATE
                    or chart.polarity_of(chart.focus) != Polarity(declared.polarity)
                ):
                    raise ValueError(
                        "recorded chart differs from the accepted event's declared polarity"
                    )
        return {r.owner: r for r in self.observations}


class ChartEvidence(Model):
    """A versioned scoring input that keeps source and recall origins independent."""

    schema_version: Literal["storymodel.chart-evidence/v1"] = "storymodel.chart-evidence/v1"
    source: AccountCharts
    recall: AccountCharts


class StructuralEstimate(Model):
    """An optional graph-kernel measurement and the reason for an unmeasurable pair or group."""

    distance: Probability | None
    missing_reason: (
        Literal[
            "no-recall-chart",
            "no-member-charts",
            "all-charted-members-contradict",
            "empty-recall-chart",
            "empty-source-chart",
            "all-compatible-member-charts-empty",
        ]
        | None
    )

    @model_validator(mode="after")
    def measured_or_missing(self) -> Self:
        if (self.distance is None) == (self.missing_reason is None):
            raise ValueError("a structural estimate requires either a distance or a missing reason")
        return self


class ComparedMember(Model):
    """Retain the chart readings even when a contradiction removes the member from pricing."""

    member: Name
    observation: Name
    comparison: CompatibilityReport
    excluded_by: tuple[Facet, ...]
    structural: StructuralEstimate | None = Field(default=None, exclude_if=lambda v: v is None)


class ChartReduction(Model):
    """The minimum over compatible charted leaves, with occurrence IDs and missing coverage."""

    recall_observation: Name | None
    source_members: tuple[Name, ...]
    charted_members: tuple[Name, ...]
    compared: tuple[ComparedMember, ...]
    distance: Probability | None
    missing_reason: (
        Literal["no-recall-chart", "no-member-charts", "all-charted-members-contradict"] | None
    )
    reducer: Literal["minimum"] = "minimum"
    structural: StructuralEstimate | None = Field(default=None, exclude_if=lambda v: v is None)

    @property
    def eligible(self) -> bool:
        return self.recall_observation is not None and bool(self.charted_members)


class AmbiguousChartGates(ValueError):
    """Strict pricing refuses to choose which conflicting facet an equally good reading raises."""

    def __init__(self, unit: str, member: str, comparison: CompatibilityReport):
        self.unit = unit
        self.member = member
        self.comparison = comparison
        super().__init__(
            f"ambiguous chart gates for {unit} against {member}: {comparison.gate_readings}"
        )


_LEGACY_PROJECTION = "storymodel.accepted-situation-chart/v1"
_PROJECTION = "storymodel.accepted-situation-chart/v2"
_ENTITY_ROLE_PROJECTION = "storymodel.accepted-situation-chart/v3"
_EVENT_QUALIFIER_PROJECTION = "storymodel.accepted-situation-chart/v4"
_GENERATED_PROJECTIONS = (
    _LEGACY_PROJECTION,
    _PROJECTION,
    _ENTITY_ROLE_PROJECTION,
    _EVENT_QUALIFIER_PROJECTION,
)
_LEGACY_PROJECTED_ROLES = frozenset(
    role.value for role in ParticipantRole if role.value in LEGACY_ENTITY_ROLES
)
_ENTITY_PROJECTED_ROLES = frozenset(
    role.value
    for role in ParticipantRole
    if role not in (ParticipantRole.TIME, ParticipantRole.MANNER)
)
_CONTEXT_KINDS = {
    "reported": EmbeddingKind.SPEECH,
    "believed": EmbeddingKind.BELIEF,
    "intended": EmbeddingKind.INTENTION,
    "desire": EmbeddingKind.DESIRE,
    "memory": EmbeddingKind.MEMORY,
    "imagination": EmbeddingKind.IMAGINATION,
    "hypothetical": EmbeddingKind.HYPOTHETICAL,
    "counterfactual": EmbeddingKind.COUNTERFACTUAL,
}


def _lexeme(text: str) -> str:
    # Escape spaces and literal percent signs reversibly; never manufacture a frame or sense.
    return quote(text.lower(), safe="")


def _project(
    situation: Event | State,
    contexts: dict[str, AnyContext],
    entities: dict[str, Entity],
    account_sha256: str,
    *,
    recipe: str = _PROJECTION,
) -> ChartObservation:
    head = "predicate"
    concepts = {head: Concept(kind=ConceptKind.PREDICATE, lemma=_lexeme(situation.predicate))}
    alignments: list[ChartAlignment] = []

    def ground(
        target: tuple[str, ...] | PropositionRelation, evidence: tuple[Support, ...]
    ) -> None:
        if recipe != _LEGACY_PROJECTION:
            for support in evidence:
                if contained_in(support, situation.evidence):
                    alignments.append(ChartAlignment(target=target, support=support))

    ground((head,), text_evidence(situation.evidence))
    relations = []
    for p in situation.participants:
        concepts[p.entity] = Concept(
            kind=ConceptKind.ENTITY, lemma=_lexeme(entities[p.entity].label)
        )
        ground((p.entity,), text_evidence(entities[p.entity].evidence))
        relations.append(
            PropositionRelation(
                from_id=head,
                role=RoleAssignment(
                    source=SourceRole.named(p.role),
                    normalized=(
                        ParticipantRole(p.role)
                        if p.role
                        in (
                            _ENTITY_PROJECTED_ROLES
                            if recipe in (_ENTITY_ROLE_PROJECTION, _EVENT_QUALIFIER_PROJECTION)
                            else _LEGACY_PROJECTED_ROLES
                        )
                        else None
                    ),
                ),
                to=NodeTarget(id=p.entity),
            )
        )
        ground(relations[-1], text_evidence(p.evidence))
    embedded = []
    current, content = contexts[situation.context], head
    while current.kind != "narrated":
        concepts[current.id] = Concept(kind=ConceptKind.SPECIAL, lemma=current.kind)
        ground((current.id,), text_evidence(current.evidence))
        embedded.append(
            EmbeddedProposition(
                container=current.id, kind=_CONTEXT_KINDS[current.kind], content=content
            )
        )
        assert current.parent is not None
        content, current = current.id, contexts[current.parent]
    if (
        isinstance(situation, Event)
        and situation.qualifiers is not None
        and recipe != _EVENT_QUALIFIER_PROJECTION
    ):
        raise ValueError("a qualified event requires chart projection v4")
    chart = PropositionChart(
        focus=head,
        concepts=concepts,
        relations=tuple(dict.fromkeys(relations)),
        embedded=tuple(embedded),
        polarity={
            head: Polarity(
                situation.polarity
                if isinstance(situation, State)
                else situation.qualifiers.polarity
                if situation.qualifiers is not None
                else "unknown"
            )
        }
        if isinstance(situation, State) or situation.qualifiers is not None
        else {},
    )
    return ChartObservation(
        owner=situation.id,
        support=text_evidence(situation.evidence),
        producer=recipe,
        receipt_sha256=digest(
            {"recipe": recipe, "account": account_sha256, "situation": situation.id}
        ),
        chart=chart,
        event_qualifiers=situation.qualifiers if isinstance(situation, Event) else None,
        alignments=tuple(dict.fromkeys(alignments)),
    )


def project_situation_charts(account: SupportedAccount) -> AccountCharts:
    """Project accepted text events and states into replayable charts on their own occurrences."""
    checked = require_text_account(account)
    if len({d.side for d in checked.documents}) != 1:
        raise ValueError("chart projection requires one independent account side")
    account_sha256 = digest(checked.model_dump(mode="json"))
    contexts = {c.id: c for c in checked.contexts}
    entities = {e.id: e for e in checked.entities}
    recipe = (
        _EVENT_QUALIFIER_PROJECTION
        if account_version_at_least(checked.schema_version, 10)
        else _ENTITY_ROLE_PROJECTION
        if checked.schema_version == "storymodel.account/v9"
        else _PROJECTION
    )
    return AccountCharts(
        account_sha256=account_sha256,
        observations=tuple(
            _project(s, contexts, entities, account_sha256, recipe=recipe)
            for s in checked._situations()
        ),
    )
