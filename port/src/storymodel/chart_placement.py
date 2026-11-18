"""Place one chart concept using its embedding path and the canonical document's quotations."""

from collections import defaultdict
from collections.abc import Callable
from typing import Literal

from ._base import Digest, Model, Name, _validate_instance
from .chart_evidence import AccountCharts, ChartObservation
from .model import Document, Span, Support
from .proposition import EmbeddedProposition, EmbeddingKind, NodeTarget, ParticipantRole
from .quotation import QuotationDefect, enclosing_quotations, scan_quotations
from .rich_account import SupportedAccount, require_text_account


class HolderCandidates(Model):
    """Chart-local fillers for the holding predicate, pending entity resolution."""

    nodes: tuple[Name, ...]
    unresolved_fillers: int


class EmbeddedStep(Model):
    """A chart edge with its container's exact aligned evidence and any matching quotation."""

    basis: Literal["embedding"] = "embedding"
    embedding: EmbeddedProposition
    anchors: tuple[Support, ...]
    holders: HolderCandidates | None
    quotation: Span | None


class QuotedStep(Model):
    """Marks establish a speech context even when no speaker has been assessed."""

    basis: Literal["quotation"] = "quotation"
    quotation: Span
    holder_status: Literal["unassessed"] = "unassessed"


class PlacedConcept(Model):
    """Outermost-to-innermost steps; an empty path is the observed narrated placement."""

    status: Literal["placed"] = "placed"
    anchors: tuple[Support, ...]
    steps: tuple[EmbeddedStep | QuotedStep, ...]


class PlacementRefusal(Model):
    """A specific obstacle to placing this concept; no assignment follows from a refusal."""

    status: Literal["refused"] = "refused"
    reason: Literal[
        "ambiguous-embedding",
        "cyclic-embedding",
        "unknown-embedding-kind",
        "missing-alignment",
        "straddling-quotation",
        "incompatible-quotations",
        "ambiguous-quoted-speech",
        "unreadable-quotations",
        "multiple-documents",
    ]
    at: Name
    alternatives: tuple[EmbeddedProposition, ...] = ()
    quotation: Span | None = None
    defect: QuotationDefect | None = None


class ChartPlacement(Model):
    """Reproducible placement proposal bound to the original chart and account."""

    schema_version: Literal["storymodel.chart-placement/v1"] = "storymodel.chart-placement/v1"
    account_sha256: Digest
    observation: Name
    owner: Name
    concept: Name
    export_permission: Literal["allowed", "denied"]
    result: PlacedConcept | PlacementRefusal


def _place(
    obs: ChartObservation, concept: str, quotes: tuple[Span, ...] | QuotationDefect
) -> PlacedConcept | PlacementRefusal:
    if isinstance(quotes, QuotationDefect):
        return PlacementRefusal(reason="unreadable-quotations", at=concept, defect=quotes)
    incoming: dict[str, list[EmbeddedProposition]] = defaultdict(list)
    for edge in obs.chart.embedded:
        incoming[edge.content].append(edge)
    chain = []
    seen = {concept}
    current = concept
    while parents := incoming.get(current):
        if len(parents) > 1:
            return PlacementRefusal(
                reason="ambiguous-embedding",
                at=current,
                alternatives=tuple(sorted(parents, key=lambda e: (e.container, e.kind.value))),
            )
        edge = parents[0]
        if edge.container in seen:
            return PlacementRefusal(reason="cyclic-embedding", at=current, alternatives=(edge,))
        chain.append(edge)
        current = edge.container
        seen.add(current)
    chain.reverse()

    # Prefer the concept's own markers, then joint concept markers. A whole observation
    # can cover several voices and cannot stand in for an absent concept alignment.
    single: dict[str, list[Support]] = defaultdict(list)
    joint: dict[str, list[Support]] = defaultdict(list)
    for a in obs.alignments:
        if isinstance(a.target, tuple):
            index = single if len(a.target) == 1 else joint
            for node in a.target:
                if node in seen:
                    index[node].append(a.support)

    def locate(node: str) -> tuple[tuple[Support, ...], tuple[Span, ...]] | PlacementRefusal:
        parts = tuple(dict.fromkeys(single.get(node) or joint.get(node) or ()))
        if not parts:
            return PlacementRefusal(reason="missing-alignment", at=node)
        spans = tuple(s for part in parts for s in part.spans)
        enclosed = enclosing_quotations(quotes, spans)
        if isinstance(enclosed, Span):
            return PlacementRefusal(reason="straddling-quotation", at=node, quotation=enclosed)
        return parts, enclosed

    candidates: dict[str, set[str]] = defaultdict(set)
    unresolved: dict[str, int] = defaultdict(int)
    for role in obs.chart.relations:
        if role.role.normalized in (ParticipantRole.AGENT, ParticipantRole.EXPERIENCER):
            if isinstance(role.to, NodeTarget):
                candidates[role.from_id].add(role.to.id)
            else:
                unresolved[role.from_id] += 1

    position = locate(current)
    if isinstance(position, PlacementRefusal):
        return position
    anchors, before = position
    steps: list[EmbeddedStep | QuotedStep] = [QuotedStep(quotation=q) for q in before]
    for edge in chain:
        if edge.kind == EmbeddingKind.UNKNOWN:
            return PlacementRefusal(
                reason="unknown-embedding-kind", at=edge.container, alternatives=(edge,)
            )
        child = locate(edge.content)
        if isinstance(child, PlacementRefusal):
            return child
        child_anchors, after = child
        if after[: len(before)] != before:
            return PlacementRefusal(reason="incompatible-quotations", at=edge.content)
        entered = after[len(before) :]
        matched = None
        if edge.kind == EmbeddingKind.SPEECH and entered:
            if len(entered) > 1:
                return PlacementRefusal(reason="ambiguous-quoted-speech", at=edge.container)
            (matched,) = entered
            entered = ()
        holders = None
        if edge.kind not in (EmbeddingKind.HYPOTHETICAL, EmbeddingKind.COUNTERFACTUAL):
            holders = HolderCandidates(
                nodes=tuple(sorted(candidates[edge.container])),
                unresolved_fillers=unresolved[edge.container],
            )
        steps.append(
            EmbeddedStep(embedding=edge, anchors=anchors, holders=holders, quotation=matched)
        )
        steps.extend(QuotedStep(quotation=q) for q in entered)
        anchors, before = child_anchors, after
    return PlacedConcept(anchors=anchors, steps=tuple(steps))


def place_chart_concept(
    account: SupportedAccount, inventory: AccountCharts, observation: str, concept: str
) -> ChartPlacement:
    """Propose a context path for one concept in an account-bound observation."""
    account = require_text_account(account)
    charts = _validate_instance(AccountCharts, inventory)
    obs = charts.lookup(account, observation)
    return _bound_placement(account, charts, obs, concept, {d.id: d for d in account.documents})


def _bound_placement(
    account: SupportedAccount,
    charts: AccountCharts,
    obs: ChartObservation,
    concept: str,
    documents: dict[str, Document],
    quotations: Callable[[str], tuple[Span, ...] | QuotationDefect] = scan_quotations,
) -> ChartPlacement:
    if concept not in obs.chart.concepts:
        raise ValueError("unknown concept in chart observation")
    docs = {s.document for s in obs.support}
    if len(docs) != 1:
        result: PlacedConcept | PlacementRefusal = PlacementRefusal(
            reason="multiple-documents", at=concept
        )
    else:
        document = documents[next(iter(docs))]
        result = _place(obs, concept, quotations(document.text))
    return ChartPlacement(
        account_sha256=charts.account_sha256,
        observation=obs.id,
        owner=obs.owner,
        concept=concept,
        export_permission=account.export_permission,
        result=result,
    )
