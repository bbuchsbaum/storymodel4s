"""Bind a supplied proposition chart to its evidenced occurrence in an independent account."""

from typing import Annotated, Literal, Self
from urllib.parse import quote

from pydantic import Field, model_validator

from ._base import Digest, Identified, Model, Name
from .model import AnyContext, Event, State, Support, contained_in, text_evidence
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


class ChartObservation(Identified):
    """A producer's chart, source spans, and receipt stay attached to the original occurrence."""

    namespace = "chart-observation"
    owner: Name
    support: Annotated[tuple[Support, ...], Field(min_length=1)]
    producer: Name
    receipt_sha256: Digest
    chart: PropositionChart


class AccountCharts(Model):
    """A sparse chart inventory can be reused only with the account revision it describes."""

    account_sha256: Digest
    observations: tuple[ChartObservation, ...]

    @model_validator(mode="after")
    def unique_owners(self) -> Self:
        if len({r.owner for r in self.observations}) != len(self.observations):
            raise ValueError("two chart observations claim the same occurrence")
        return self

    def _bind(
        self, account: SupportedAccount, side: Literal["source", "recall"]
    ) -> dict[str, ChartObservation]:
        if not account.documents or any(d.side != side for d in account.documents):
            raise ValueError(f"{side} charts require a separate {side} account")
        if digest(account.model_dump(mode="json")) != self.account_sha256:
            raise ValueError(f"{side} chart inventory belongs to a different account revision")
        owners = {s.id: s.evidence for s in account._situations()}
        if side == "recall":
            owners.update({u.id: (u.support,) for u in account.units if u.kind == "recall"})
        for obs in self.observations:
            if obs.owner not in owners:
                raise ValueError(f"unknown {side} chart occurrence")
            if not all(contained_in(s, owners[obs.owner]) for s in obs.support):
                raise ValueError(f"{side} chart support escapes its occurrence")
        generated = [r for r in self.observations if r.producer == _PROJECTION]
        if generated:
            situations = {s.id: s for s in account._situations()}
            contexts = {c.id: c for c in account.contexts}
            labels = {e.id: e.label for e in account.entities}
            for record in generated:
                situation = situations.get(record.owner)
                if situation is None or record != _project(
                    situation, contexts, labels, self.account_sha256
                ):
                    raise ValueError("generated chart differs from the accepted situation")
        return {r.owner: r for r in self.observations}


class ChartEvidence(Model):
    """A versioned scoring input that keeps source and recall origins independent."""

    schema_version: Literal["storymodel.chart-evidence/v1"] = "storymodel.chart-evidence/v1"
    source: AccountCharts
    recall: AccountCharts


class ComparedMember(Model):
    """Retain the chart readings even when a contradiction removes the member from pricing."""

    member: Name
    observation: Name
    comparison: CompatibilityReport
    excluded_by: tuple[Facet, ...]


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


_PROJECTION = "storymodel.accepted-situation-chart/v1"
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
    labels: dict[str, str],
    account_sha256: str,
) -> ChartObservation:
    head = "predicate"
    concepts = {head: Concept(kind=ConceptKind.PREDICATE, lemma=_lexeme(situation.predicate))}
    relations = []
    for p in situation.participants:
        concepts[p.entity] = Concept(kind=ConceptKind.ENTITY, lemma=_lexeme(labels[p.entity]))
        relations.append(
            PropositionRelation(
                from_id=head,
                role=RoleAssignment(
                    source=SourceRole.named(p.role),
                    normalized=ParticipantRole(p.role)
                    if p.role in {"agent", "patient", "location", "experiencer"}
                    else None,
                ),
                to=NodeTarget(id=p.entity),
            )
        )
    embedded = []
    current, content = contexts[situation.context], head
    while current.kind != "narrated":
        concepts[current.id] = Concept(kind=ConceptKind.SPECIAL, lemma=current.kind)
        embedded.append(
            EmbeddedProposition(
                container=current.id, kind=_CONTEXT_KINDS[current.kind], content=content
            )
        )
        assert current.parent is not None
        content, current = current.id, contexts[current.parent]
    chart = PropositionChart(
        focus=head,
        concepts=concepts,
        relations=tuple(dict.fromkeys(relations)),
        embedded=tuple(embedded),
        polarity={head: Polarity(situation.polarity)} if isinstance(situation, State) else {},
    )
    return ChartObservation(
        owner=situation.id,
        support=text_evidence(situation.evidence),
        producer=_PROJECTION,
        receipt_sha256=digest(
            {"recipe": _PROJECTION, "account": account_sha256, "situation": situation.id}
        ),
        chart=chart,
    )


def project_situation_charts(account: SupportedAccount) -> AccountCharts:
    """Project accepted text events and states into replayable charts on their own occurrences."""
    checked = require_text_account(account)
    if len({d.side for d in checked.documents}) != 1:
        raise ValueError("chart projection requires one independent account side")
    account_sha256 = digest(checked.model_dump(mode="json"))
    contexts = {c.id: c for c in checked.contexts}
    labels = {e.id: e.label for e in checked.entities}
    return AccountCharts(
        account_sha256=account_sha256,
        observations=tuple(
            _project(s, contexts, labels, account_sha256) for s in checked._situations()
        ),
    )
