"""Construct evidenced situations from selected readings of a recorded unit chart."""

from bisect import bisect_left
from collections import defaultdict
from functools import cache
from typing import Literal, Self

from pydantic import Field, model_validator

from ._base import Digest, Model, Name, Side, _validate_instance
from .chart_evidence import _CONTEXT_KINDS, AccountCharts, ChartObservation
from .chart_placement import (
    ChartPlacement,
    EmbeddedStep,
    PlacementRefusal,
    QuotedStep,
    _bound_placement,
)
from .model import (
    Account,
    AnyContext,
    Context,
    Event,
    ExtendedContext,
    Recipe,
    State,
    Support,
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


class ChartConstruction(Model):
    """A graph revision and the per-selection evidence needed to reproduce it."""

    schema_version: Literal["storymodel.chart-construction/v1"] = "storymodel.chart-construction/v1"
    inventory_sha256: Digest
    plan_sha256: Digest
    rows: tuple[ConstructionRow, ...]
    account: SupportedAccount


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
    if selection.kind == "event" and chart.polarity_of(selection.concept) != Polarity.POSITIVE:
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
    # Prefix maxima let overlapping/nested existing evidence be queried per unit span.
    intervals: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for situation in account._situations():
        for support in text_evidence(situation.evidence):
            intervals[support.document].extend((s.start, s.end) for s in support.spans)
    occupied_axes: dict[str, tuple[list[int], list[int]]] = {}
    for doc, spans in intervals.items():
        starts: list[int] = []
        ends: list[int] = []
        for lo, hi in sorted(spans):
            starts.append(lo)
            ends.append(max(ends[-1], hi) if ends else hi)
        occupied_axes[doc] = (starts, ends)

    contexts: dict[str, AnyContext] = {}
    frame_sources: dict[str, tuple[str, str]] = {}
    events: dict[str, Event] = {}
    states: dict[str, State] = {}
    rows = []
    selections = sorted(plan.selections, key=lambda s: (s.observation, s.concept))
    quotations = cache(scan_quotations)
    for selected in selections:
        obs = observations.get(selected.observation)
        if obs is None or obs.owner not in units:
            raise ValueError("construction requires a source row or recall unit chart observation")
        placement = _bound_placement(account, charts, obs, selected.concept, docs, quotations)
        unit_support = units[obs.owner].support
        assert isinstance(unit_support, Support)
        starts, ends = occupied_axes.get(unit_support.document, ([], []))
        occupied = any(
            (i := bisect_left(starts, span.end)) > 0 and ends[i - 1] > span.start
            for span in unit_support.spans
        )
        refusal = _refusal(selected, obs, placement, occupied=occupied)
        if refusal is not None:
            rows.append(ConstructionRow(selection=selected, placement=placement, refusal=refusal))
            continue
        result = placement.result
        assert not isinstance(result, PlacementRefusal)
        parent = root
        path = []
        for step in result.steps:
            frame = _frame(step, unit_support.document, side, parent)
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
        situation_id: str
        if selected.kind == "state":
            polarity = obs.chart.polarity_of(selected.concept)
            state = State(
                side=side,
                context=parent,
                predicate=predicate,
                evidence=result.anchors,
                polarity=polarity.value,
            )
            situation_id = state.id
            fresh = situation_id not in states
            states[situation_id] = state
        else:
            event = Event(side=side, context=parent, predicate=predicate, evidence=result.anchors)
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
            )
        )

    inventory_sha = digest(charts.model_dump(mode="json"))
    plan_sha = digest(ChartConstructionPlan(selections=tuple(selections)).model_dump(mode="json"))
    if events or states:
        graph = upgrade_account(account) if isinstance(account, Account) else account
        existing_contexts = {c.id for c in graph.contexts}
        version = graph.schema_version
        if version == "storymodel.account/v4" and any(
            isinstance(c, ExtendedContext) for c in contexts.values()
        ):
            version = "storymodel.account/v5"
        account = validate_rich_account(
            graph.model_copy(
                update={
                    "schema_version": version,
                    "contexts": (
                        *graph.contexts,
                        *(c for k, c in contexts.items() if k not in existing_contexts),
                    ),
                    "events": (*graph.events, *events.values()),
                    "states": (*graph.states, *states.values()),
                    "recipe": Recipe(
                        name="construct-chart-situations/v1",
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
        inventory_sha256=inventory_sha, plan_sha256=plan_sha, rows=tuple(rows), account=account
    )
