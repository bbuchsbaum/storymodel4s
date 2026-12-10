"""Construct evidenced situations from selected readings of a recorded unit chart."""

from functools import cache
from typing import Literal, Self

from pydantic import Field, model_validator

from ._base import Digest, Model, Name, Side, _validate_instance
from .attribution import HolderProposals
from .chart_evidence import _CONTEXT_KINDS, AccountCharts, ChartObservation
from .chart_participants import ChartParticipants, RoleReading, TextCoverage
from .chart_placement import (
    ChartPlacement,
    EmbeddedStep,
    PlacedConcept,
    PlacementRefusal,
    QuotedStep,
    _bound_placement,
)
from .model import (
    LEGACY_ENTITY_ROLES,
    Account,
    AnyContext,
    Context,
    Event,
    EventQualifiers,
    ExtendedContext,
    Participation,
    Recipe,
    State,
    Support,
    account_version_at_least,
    text_evidence,
)
from .proposition import ConceptKind, NodeTarget, Polarity
from .quotation import scan_quotations
from .rich_account import (
    SupportedAccount,
    require_text_account,
    upgrade_account,
    validate_rich_account,
)
from .serialization import digest


class SituationSelection(Model):
    """A declared interpretation of one chart node as an event or state."""

    observation: Name
    concept: Name
    kind: Literal["event", "state"]


class ChartConstructionPlan(Model):
    """One declared interpretation per selected occurrence."""

    selections: tuple[SituationSelection, ...] = Field(min_length=1)

    participants: Literal["aligned-mentions/v1", "aligned-mentions/v2"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )
    event_qualifiers: Literal["chart/v1"] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def unique_readings(self) -> Self:
        keys = {(s.observation, s.concept) for s in self.selections}
        if len(keys) != len(self.selections):
            raise ValueError("select at most one interpretation per chart concept")
        return self


class ConstructionRow(Model):
    """Exact placement, accepted graph IDs, or a reason the selection contributed no claims."""

    selection: SituationSelection
    placement: ChartPlacement
    contexts: tuple[Name, ...] = ()
    situation: Name | None = None
    refusal: Name | None = None
    role_readings: tuple[RoleReading, ...] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )


class ChartConstruction(Model):
    """A graph revision and the per-selection evidence needed to reproduce it."""

    schema_version: Literal[
        "storymodel.chart-construction/v1",
        "storymodel.chart-construction/v2",
        "storymodel.chart-construction/v3",
        "storymodel.chart-construction/v4",
    ] = "storymodel.chart-construction/v1"
    inventory_sha256: Digest
    plan_sha256: Digest
    rows: tuple[ConstructionRow, ...]
    account: SupportedAccount
    holder_proposals: HolderProposals | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def participant_profile(self) -> Self:
        extended = self.schema_version in (
            "storymodel.chart-construction/v2",
            "storymodel.chart-construction/v3",
        )
        participants = self.holder_proposals is not None
        if (
            self.schema_version != "storymodel.chart-construction/v4" and participants != extended
        ) or any(
            (row.role_readings is not None) != (participants and row.situation is not None)
            for row in self.rows
        ):
            raise ValueError(
                "participant outputs must match the construction profile and admitted rows"
            )
        if self.holder_proposals is not None and (
            self.holder_proposals.account_sha256 != digest(self.account.model_dump(mode="json"))
        ):
            raise ValueError("holder proposals belong to a different constructed graph")
        return self


_KINDS = {embedding: kind for kind, embedding in _CONTEXT_KINDS.items()}


def _frame(step: EmbeddedStep | QuotedStep, document: str, side: Side, parent: str) -> AnyContext:
    # The same marked speech may extend over several input units. Its canonical quotation
    # locates the frame; the receipt also retains any aligned speaking predicate and candidates.
    if isinstance(step, QuotedStep) or step.quotation is not None:
        assert step.quotation is not None
        return Context(
            kind="reported",
            side=side,
            parent=parent,
            evidence=(Support(document=document, spans=(step.quotation,)),),
        )
    kind = _KINDS[step.embedding.kind]
    data = dict(kind=kind, side=side, parent=parent, evidence=step.anchors)
    if kind in ("reported", "believed", "intended"):
        return Context.model_validate(data)
    return ExtendedContext.model_validate(data)


def _refusal(
    selection: SituationSelection,
    obs: ChartObservation,
    placement: ChartPlacement,
    *,
    occupied: bool,
    qualified_events: bool,
) -> str | None:
    if isinstance(placement.result, PlacementRefusal):
        return placement.result.reason
    if occupied:
        return "unit-already-modeled"
    chart = obs.chart
    kind = chart.concepts[selection.concept].kind
    if kind != ConceptKind.PREDICATE and not (
        selection.kind == "state" and kind == ConceptKind.PROPERTY
    ):
        return "unsupported-concept-kind"
    steps = [s.embedding for s in placement.result.steps if isinstance(s, EmbeddedStep)]
    path = [e.container for e in steps] + [selection.concept]
    if path[0] != chart.focus:
        # Unrecognized complements (e.g. purpose) have no embedding step. An empty
        # path for such a predicate is insufficient evidence of narrated assertion.
        return "unresolved-governing-context"
    governed = set(path)
    if any(
        c.kind == ConceptKind.SPECIAL and c.lemma in ("amr-unknown", "amr-choice")
        for c in chart.concepts.values()
    ):
        return "unresolved-question-or-choice"
    links = {(e.container, e.content) for e in steps}
    for rel in chart.relations:
        role = rel.role.source
        if rel.from_id in governed and role.tag == "named":
            if role.value == "mode":
                return "unrepresentable-clause-mode"
            if role.value == "condition":
                # The condition constrains its consequent too. A child-only frame
                # would still admit the consequent as a fact of its parent world.
                return "unrepresentable-conditional"
            if role.value == "polarity":
                return "unresolved-polarity-marker"
        if (
            isinstance(rel.to, NodeTarget)
            and rel.to.id in governed
            and chart.concepts[rel.from_id].kind == ConceptKind.PREDICATE
            and (rel.from_id, rel.to.id) not in links
        ):
            return "unresolved-governing-context"
    declared = obs.event_qualifiers
    if declared is not None and selection.concept == chart.focus:
        if selection.kind != "event":
            return "qualified-event-kind-mismatch"
        if not qualified_events:
            return "event-qualifiers-require-profile"
    elif declared is not None and declared.modality not in ("asserted", "unknown"):
        # Only a stated modality other than asserted withdraws the governed content. A
        # declared unknown modality reads as no declaration does. A focus that is not
        # affirmed is refused below as an unaffirmed embedding, whether declared or not.
        return "qualified-governing-event"
    if (
        not qualified_events
        and selection.kind == "event"
        and chart.polarity_of(selection.concept) != Polarity.POSITIVE
    ):
        return "unrepresentable-event-polarity"
    if any(chart.polarity_of(edge.container) != Polarity.POSITIVE for edge in steps):
        return "unaffirmed-embedding"
    return None


def construct_chart_situations(
    account: SupportedAccount, inventory: AccountCharts, plan: ChartConstructionPlan
) -> ChartConstruction:
    """Admit selected situations. An entirely refused batch preserves the original graph."""
    account = require_text_account(account)
    if (
        not account.documents
        or isinstance(account, Account)
        and (account.schema_version != "storymodel.account/v3")
    ):
        raise ValueError("chart construction requires a v3 or rich independent text account")
    charts = _validate_instance(AccountCharts, inventory)
    plan = _validate_instance(ChartConstructionPlan, plan)
    side = account.documents[0].side
    observations = {o.id: o for o in charts._bind(account, side).values()}
    docs = {d.id: d for d in account.documents}
    units = {u.id: u for u in account.units if u.kind in ("row", "recall")}
    root = next(c.id for c in account.contexts if c.kind == "narrated")
    occupied_units = TextCoverage(
        s for situation in account._situations() for s in text_evidence(situation.evidence)
    )
    participant_builder = (
        ChartParticipants(
            account.entities,
            docs,
            entity_roles=plan.participants == "aligned-mentions/v2",
        )
        if plan.participants
        else None
    )
    accepted_placements: list[tuple[ChartObservation, PlacedConcept, tuple[str, ...]]] = []

    contexts: dict[str, AnyContext] = {}
    frame_sources: dict[str, tuple[str, str]] = {}
    events: dict[str, Event] = {}
    states: dict[str, State] = {}
    rows = []
    selections = sorted(plan.selections, key=lambda s: (s.observation, s.concept))
    quotations = cache(scan_quotations)
    bound = []
    for selected in selections:
        obs = observations.get(selected.observation)
        if obs is None or obs.owner not in units:
            raise ValueError("construction requires a source row or recall unit chart observation")
        placement = _bound_placement(account, charts, obs, selected.concept, docs, quotations)
        unit_support = units[obs.owner].support
        assert isinstance(unit_support, Support)
        refusal = _refusal(
            selected,
            obs,
            placement,
            occupied=occupied_units.overlaps(unit_support),
            qualified_events=plan.event_qualifiers is not None,
        )
        bound.append((selected, obs, placement, refusal))

    if participant_builder:
        participant_builder.prepare(
            (obs, selection.concept, placement.result)
            for selection, obs, placement, refusal in bound
            if refusal is None and isinstance(placement.result, PlacedConcept)
        )
    for selected, obs, placement, refusal in bound:
        if refusal is not None:
            rows.append(ConstructionRow(selection=selected, placement=placement, refusal=refusal))
            continue
        result = placement.result
        assert not isinstance(result, PlacementRefusal)
        parent = root
        path = []
        for step in result.steps:
            frame = _frame(step, result.anchors[0].document, side, parent)
            if isinstance(step, EmbeddedStep) and step.quotation is None:
                origin = (obs.id, step.embedding.container)
                if frame_sources.setdefault(frame.id, origin) != origin:
                    raise ValueError(
                        "distinct embedding predicates would create indistinguishable contexts"
                    )
            contexts[frame.id] = frame
            path.append(frame.id)
            parent = frame.id
        predicate = obs.chart.concepts[selected.concept].lemma
        readings = None
        participants: tuple[Participation, ...] = ()
        evidence = result.anchors
        if participant_builder is not None:
            readings, participants, evidence = participant_builder.bind(
                obs, selected.concept, result.anchors
            )
            accepted_placements.append((obs, result, tuple(path)))
        situation_id: str
        if selected.kind == "state":
            polarity = obs.chart.polarity_of(selected.concept)
            state = State(
                side=side,
                context=parent,
                predicate=predicate,
                evidence=evidence,
                participants=participants,
                polarity=polarity.value,
            )
            situation_id = state.id
            fresh = situation_id not in states
            states[situation_id] = state
        else:
            qualifiers = None
            if plan.event_qualifiers is not None:
                qualifiers = obs.event_qualifiers if selected.concept == obs.chart.focus else None
                if qualifiers is None:
                    qualifiers = EventQualifiers(
                        polarity=obs.chart.polarity_of(selected.concept).value, modality="unknown"
                    )
            event = Event(
                side=side,
                context=parent,
                predicate=predicate,
                evidence=evidence,
                participants=participants,
                qualifiers=qualifiers,
            )
            situation_id = event.id
            fresh = situation_id not in events
            events[situation_id] = event
        if not fresh:
            raise ValueError("distinct selections would have indistinguishable graph occurrences")
        rows.append(
            ConstructionRow(
                selection=selected,
                placement=placement,
                contexts=tuple(path),
                situation=situation_id,
                role_readings=readings,
            )
        )

    inventory_sha = digest(charts.model_dump(mode="json"))
    plan_sha = digest(
        plan.model_copy(update={"selections": tuple(selections)}).model_dump(mode="json")
    )
    holders = (
        participant_builder.holder_proposals(contexts, accepted_placements)
        if participant_builder
        else ()
    )
    if events or states:
        graph = upgrade_account(account) if isinstance(account, Account) else account
        existing_contexts = {c.id for c in graph.contexts}
        version = graph.schema_version
        if version == "storymodel.account/v4" and any(
            isinstance(c, ExtendedContext) for c in contexts.values()
        ):
            version = "storymodel.account/v5"
        if (
            not account_version_at_least(version, 9)
            and plan.participants == "aligned-mentions/v2"
            and (
                any(
                    participant.role not in LEGACY_ENTITY_ROLES
                    for situation in events.values()
                    for participant in situation.participants
                )
                or any(
                    participant.role not in LEGACY_ENTITY_ROLES
                    for situation in states.values()
                    for participant in situation.participants
                )
            )
        ):
            version = "storymodel.account/v9"
        if plan.event_qualifiers is not None and events:
            version = "storymodel.account/v10"
        account = validate_rich_account(
            graph.model_copy(
                update={
                    "schema_version": version,
                    "contexts": (
                        *graph.contexts,
                        *(c for k, c in contexts.items() if k not in existing_contexts),
                    ),
                    "entities": tuple(participant_builder.entities.values())
                    if participant_builder
                    else graph.entities,
                    "events": (*graph.events, *events.values()),
                    "states": (*graph.states, *states.values()),
                    "recipe": Recipe(
                        name=(
                            "construct-chart-situations/v4"
                            if plan.event_qualifiers is not None
                            else "construct-chart-situations/v3"
                            if plan.participants == "aligned-mentions/v2"
                            else "construct-chart-situations/v2"
                            if participant_builder
                            else "construct-chart-situations/v1"
                        ),
                        input_sha256=(
                            *(d.sha256 for d in graph.documents),
                            charts.account_sha256,
                            inventory_sha,
                            plan_sha,
                        ),
                    ),
                }
            )
        )
    return ChartConstruction(
        schema_version=(
            "storymodel.chart-construction/v4"
            if plan.event_qualifiers is not None
            else "storymodel.chart-construction/v3"
            if plan.participants == "aligned-mentions/v2"
            else "storymodel.chart-construction/v2"
            if participant_builder
            else "storymodel.chart-construction/v1"
        ),
        inventory_sha256=inventory_sha,
        plan_sha256=plan_sha,
        rows=tuple(rows),
        account=account,
        holder_proposals=HolderProposals(
            account_sha256=digest(account.model_dump(mode="json")),
            origin="constructed-chart-participants/v1",
            contexts=holders,
        )
        if participant_builder
        else None,
    )
