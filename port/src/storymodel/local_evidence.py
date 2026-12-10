"""Account content -> sparse nominations -> mode gates -> costs -> sequence inference.

Optional occurrence-bound charts refine the sketch gates and supply a separate measured
distance. A missing chart never becomes a perfect score.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal, localcontext
from functools import cache
from typing import Annotated, Literal, Protocol, Self

from pydantic import ConfigDict, Field, model_validator

from ._decimal_context import computation_context
from ._lexical import STOPWORDS, lower, stem_set, words
from .chart_evidence import (
    AmbiguousChartGates,
    ChartEvidence,
    ChartObservation,
    ChartReduction,
    ComparedMember,
    StructuralEstimate,
)
from .model import (
    Digest,
    Event,
    Model,
    Name,
    State,
    Support,
    _validate_instance,
    contained_in,
    situation_qualifiers,
    text_evidence,
    text_support,
)
from .proposition import chart_content_key, compare_charts
from .refinement import RefinementPolicy, RefinementResult, UnitRelation, refine_sequence
from .rich_account import RichAccount, SupportedAccount, require_text_account
from .segment_summaries import StatedSummary
from .sequence import (
    External,
    Facet,
    Probability,
    SequenceResult,
    SequenceRow,
    SequenceState,
    StateCost,
    infer_sequence,
)
from .serialization import digest
from .source_transitions import (
    SourceProjection,
    SourceProjectionPolicy,
    SourceSequenceResult,
    SourceSequenceSpec,
    TransitionWeights,
    _project_source_and_supports,
    build_source_sequence,
)
from .structural import StructuralProfile, StructuralProgram

Function = Literal[
    "episodic-assertion",
    "summary",
    "inference",
    "source-monitoring",
    "association",
    "evaluation",
    "task-commentary",
    "uninterpretable",
    "not-assessed",
]
CostTerm = Literal[
    "semantic",
    "propositional",
    "entity",
    "sensory",
    "granularity",
    "distortion",
    "chart",
    "structural",
]
Nonnegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
_TERMS: tuple[CostTerm, ...] = (
    "semantic",
    "propositional",
    "entity",
    "sensory",
    "granularity",
    "distortion",
    "chart",
    "structural",
)
_PRIOR: dict[Function, float] = {
    "episodic-assertion": 0.0,
    "summary": 0.0,
    "inference": 0.1,
    "source-monitoring": 0.3,
    "association": 0.5,
    "evaluation": 0.5,
    "task-commentary": 0.6,
    "uninterpretable": 0.6,
    "not-assessed": 0.0,
}
_NATURAL: dict[Function, External | None] = {
    "episodic-assertion": "intrusion",
    "summary": "intrusion",
    "inference": "source-consistent-inference",
    "source-monitoring": "commentary",
    "association": "association",
    "evaluation": "commentary",
    "task-commentary": "commentary",
    "uninterpretable": "uninterpretable",
    "not-assessed": None,
}
_EXTERNALS: tuple[External, ...] = (
    "association",
    "commentary",
    "source-consistent-inference",
    "intrusion",
    "uninterpretable",
)


def _weights() -> dict[CostTerm, float]:
    return {
        "semantic": 1.0,
        "propositional": 0.5,
        "entity": 0.4,
        "sensory": 0.15,
        "granularity": 0.3,
        "distortion": 1.0,
        "chart": 0.5,
        "structural": 0.5,
    }


class LocalCostPolicy(Model):
    """Finite nonnegative energy weights and explicitly declared missing-semantic imputation."""

    weights: dict[CostTerm, Nonnegative] = Field(default_factory=_weights)
    function_prior: dict[Function, Nonnegative] = Field(default_factory=lambda: dict(_PRIOR))
    external_floor: Nonnegative = 1.0
    external_mismatch: Nonnegative = 0.5
    missing_semantic: Probability = 0.5
    distortion_penalty: Nonnegative = 0.3

    @model_validator(mode="after")
    def finite_aggregate(self) -> Self:
        try:
            total = math.fsum(self.weights.values())
        except OverflowError as error:
            raise ValueError("aggregate cost weight exceeds finite range") from error
        if not math.isfinite(total) or not math.isfinite(
            self.external_floor + self.external_mismatch
        ):
            raise ValueError("aggregate cost weights or external cost exceeds finite range")
        return self


class SemanticEstimate(Model):
    """An observed distance, eligible missing measurement, or ineligible comparison."""

    status: Literal["observed", "missing", "ineligible"]
    value: Probability | None = None
    reason: Name | None = None

    @model_validator(mode="after")
    def shape(self) -> Self:
        if self.status == "observed":
            if self.value is None or self.reason is not None:
                raise ValueError("observed semantic estimate requires only a value")
        elif self.value is not None or self.reason is None:
            raise ValueError("unmeasured semantic estimate requires only a reason")
        return self


class SemanticCell(Model):
    """A supplied measurement binds a particular recall unit and source anchor."""

    unit: Name
    target: Name
    estimate: SemanticEstimate


class PropositionMeasurement(Model):
    """A semantic measurement of one recall situation against one source anchor."""

    situation: Name
    target: Name
    estimate: SemanticEstimate


class RecallSelection(Model):
    """Select an ambiguous unit's sketch explicitly; function remains a declared input."""

    unit: Name
    situation: Name | None = None
    content: Literal["auto", "text-only"] = "auto"
    function: Function = "not-assessed"
    # None invokes the sparse retriever. An explicit tuple is an audited nomination,
    # not a reference judgment. Empty supplied tuples still differ from abstention.
    targets: tuple[Name, ...] | None = None

    @model_validator(mode="after")
    def compatible_selection(self) -> Self:
        if self.situation is not None and self.content == "text-only":
            raise ValueError("text-only selection cannot also select a situation")
        if self.targets is not None and len(set(self.targets)) != len(self.targets):
            raise ValueError("duplicate nominated target")
        return self


class LocalEvidenceSpec(Model):
    """A versioned content recipe with ordered units, retrieval limits and transition policy."""

    model_config = ConfigDict(
        json_schema_extra={
            "allOf": [
                {
                    "if": {
                        "properties": {
                            "schema_version": {"const": "storymodel.local-evidence-spec/v1"}
                        }
                    },
                    "then": {"properties": {"charts": {"type": "null"}}},
                },
                {
                    "if": {
                        "required": ["schema_version"],
                        "properties": {
                            "schema_version": {
                                "enum": [
                                    "storymodel.local-evidence-spec/v2",
                                    "storymodel.local-evidence-spec/v3",
                                ]
                            }
                        },
                    },
                    "then": {"required": ["charts"], "properties": {"charts": {"type": "object"}}},
                },
                {
                    "if": {
                        "required": ["schema_version"],
                        "properties": {
                            "schema_version": {"const": "storymodel.local-evidence-spec/v3"}
                        },
                    },
                    "then": {
                        "required": ["structural"],
                        "properties": {"structural": {"type": "object"}},
                    },
                },
                {
                    "if": {
                        "required": ["structural"],
                        "properties": {"structural": {"type": "object"}},
                    },
                    "then": {
                        "required": ["schema_version", "charts"],
                        "properties": {
                            "schema_version": {
                                "enum": [
                                    "storymodel.local-evidence-spec/v3",
                                    "storymodel.local-evidence-spec/v4",
                                ]
                            },
                            "charts": {"type": "object"},
                        },
                    },
                },
            ]
        }
    )

    schema_version: Literal[
        "storymodel.local-evidence-spec/v1",
        "storymodel.local-evidence-spec/v2",
        "storymodel.local-evidence-spec/v3",
        "storymodel.local-evidence-spec/v4",
    ] = "storymodel.local-evidence-spec/v1"
    units: Annotated[tuple[RecallSelection, ...], Field(min_length=1)]
    projection: SourceProjectionPolicy = Field(default_factory=SourceProjectionPolicy)
    costs: LocalCostPolicy = Field(default_factory=LocalCostPolicy)
    transitions: TransitionWeights = Field(default_factory=TransitionWeights)
    temperature: Annotated[float, Field(gt=0, allow_inf_nan=False)] = 1.0
    max_candidates: Annotated[int, Field(gt=0)] = 32
    max_postings: Annotated[int, Field(gt=0)] = 4096
    semantic: Literal["lexical", "table"] = "lexical"
    semantic_cells: tuple[SemanticCell, ...] = ()

    charts: ChartEvidence | None = Field(default=None, exclude_if=lambda value: value is None)
    structural: StructuralProgram | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def unique_inputs(self) -> Self:
        if self.schema_version == "storymodel.local-evidence-spec/v4":
            if self.structural is not None and self.charts is None:
                raise ValueError("a structural program requires chart evidence")
        else:
            if (self.charts is not None) != (
                self.schema_version != "storymodel.local-evidence-spec/v1"
            ):
                raise ValueError(
                    "chart evidence requires a chart-enabled v2 or v3 local evidence spec"
                )
            if (self.structural is not None) != (
                self.schema_version == "storymodel.local-evidence-spec/v3"
            ):
                raise ValueError("a structural program requires a v3 local evidence spec")
        if len({u.unit for u in self.units}) != len(self.units):
            raise ValueError("duplicate recall selection")
        if self.semantic == "lexical" and self.semantic_cells:
            raise ValueError("semantic table requires table mode")
        pairs = [(c.unit, c.target) for c in self.semantic_cells]
        if len(set(pairs)) != len(pairs):
            raise ValueError("duplicate semantic table cell")
        return self


class Nomination(Model):
    """A retrieval score selects candidates without becoming a cost or probability."""

    target: Name
    score: Nonnegative | None


class RetrievalRow(Model):
    """Distinguish supplied, complete, search-limited and abstained candidate populations."""

    unit: Name
    situation: Name | None
    status: Literal["supplied", "ranked", "empty", "search-limited", "abstained"]
    nominations: tuple[Nomination, ...]
    postings_read: Annotated[int, Field(ge=0)]
    candidates_seen: Annotated[int, Field(ge=0)]


class RoleExchange(Model):
    """Whole labels observed exclusively in opposite roles for the same predicate."""

    status: Literal[
        "exchanged", "no-exchange", "incomplete-roles", "different-predicate", "missing-predicate"
    ]
    agent_to_patient: tuple[Name, ...] = ()
    patient_to_agent: tuple[Name, ...] = ()

    @model_validator(mode="after")
    def consistent_exchange(self) -> Self:
        forward, backward = self.agent_to_patient, self.patient_to_agent
        for labels in (forward, backward):
            if tuple(sorted(set(labels))) != labels:
                raise ValueError("role exchange labels must be unique and ordered")
        if set(forward).intersection(backward):
            raise ValueError("one label cannot establish both directions of exchange")
        if (self.status == "exchanged") != bool(forward and backward):
            raise ValueError("an exchange requires witnessed movement in both directions")
        if self.status in ("missing-predicate", "different-predicate") and (forward or backward):
            raise ValueError("role exchange witnesses require a common predicate")
        return self


class MemberGate(Model):
    """Retain which actual leaves engaged a segment and why they contradicted recall."""

    target: Name
    engaged: bool
    facets: tuple[Facet, ...]
    role_exchange: RoleExchange | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def consistent_role_gate(self) -> Self:
        if self.role_exchange is not None and (
            (self.role_exchange.status == "exchanged") != ("role-reversal" in self.facets)
        ):
            raise ValueError("role reversal must agree with the recorded exchange")
        return self


class LocalCell(Model):
    """A gated state with separate priced, measured, missing and eligible term populations."""

    unit: Name
    target: Name
    state: SequenceState
    gate_members: tuple[MemberGate, ...]
    chart: ChartReduction | None = Field(default=None, exclude_if=lambda value: value is None)
    terms: dict[CostTerm, Nonnegative]
    slot_defaults: dict[CostTerm, Name]
    missing: dict[CostTerm, Name]
    imputed: dict[CostTerm, Name]
    eligible: tuple[CostTerm, ...]
    measured: tuple[CostTerm, ...]
    support: Probability | None
    support_reason: Literal["assessed", "zero-eligible-weight"]
    excluded: bool
    total: Nonnegative | None


class LocalEvidenceResult(Model):
    """Recomputable account-bound evidence and the resulting numerical sequence inputs."""

    schema_version: Literal[
        "storymodel.local-evidence/v1",
        "storymodel.local-evidence/v2",
        "storymodel.local-evidence/v3",
        "storymodel.local-evidence/v4",
    ] = "storymodel.local-evidence/v1"
    source_sha256: Digest
    recall_sha256: Digest
    spec_sha256: Digest
    retrieval: tuple[RetrievalRow, ...]
    cells: tuple[LocalCell, ...]
    sequence: SourceSequenceResult


class AccountInferenceResult(Model):
    """Local evidence stays inspectable alongside model-conditional sequence posteriors."""

    schema_version: Literal["storymodel.account-inference/v1"] = "storymodel.account-inference/v1"
    evidence: LocalEvidenceResult
    inference: SequenceResult


class RefinedInferenceSpec(Model):
    """A second inference stage consumes the same local evidence and source transition policy."""

    schema_version: Literal["storymodel.refined-inference-spec/v1"] = (
        "storymodel.refined-inference-spec/v1"
    )
    local: LocalEvidenceSpec
    policy: RefinementPolicy


ClaimExclusion = Literal[
    "attributed-context",
    "not-stated",
    "unsupported-temporal-relation",
    "outside-selected-units",
    "ambiguous-unit-membership",
    "within-one-unit",
    "duplicate-unit-edge",
]


class RefinedAccountInference(Model):
    """Keep base retrieval and costs inspectable alongside the relation-aware solution."""

    schema_version: Literal["storymodel.refined-account-inference/v1"] = (
        "storymodel.refined-account-inference/v1"
    )
    spec_sha256: Digest
    evidence: LocalEvidenceResult
    refinement: RefinementResult
    excluded_claims: dict[str, ClaimExclusion]

    @property
    def inference(self) -> SequenceResult:
        """The final distribution consumed by downstream readouts."""
        return self.refinement.inference


@dataclass(frozen=True)
class _RoleLabels:
    predicate: str
    agents: frozenset[str]
    patients: frozenset[str]


@dataclass(frozen=True)
class _Content:
    predicate: str | None
    participants: tuple[tuple[str, frozenset[str]], ...]
    context: str
    polarity: str
    modality: str
    lemmas: frozenset[str]
    sensory: frozenset[str] = frozenset()
    role_labels: _RoleLabels | None = None

    def role(self, name: str) -> frozenset[str]:
        # All same-role participants, not whichever happened to be serialized first.
        return frozenset(
            token for role, names in self.participants if role == name for token in names
        )


def _text(supports: tuple[Support, ...], documents: dict[str, str]) -> str:
    return " ".join(span.slice(documents[s.document]) for s in supports for span in s.spans)


def _situation_content(
    situation: Event | State,
    labels: dict[str, str],
    contexts: dict[str, str],
    documents: dict[str, str],
    distinct_roles: bool,
) -> _Content:
    participants = tuple(
        sorted(
            [
                (
                    p.role,
                    frozenset(
                        [
                            lower(labels[p.entity]),
                            *(w for w in words(labels[p.entity]) if w not in STOPWORDS),
                        ]
                    ),
                )
                for p in situation.participants
            ],
            key=lambda p: (p[0], tuple(sorted(p[1]))),
        )
    )
    full_predicate = lower(situation.predicate)
    predicate = full_predicate.split("-")[0] or None
    text = " ".join(
        (
            _text(text_evidence(situation.evidence), documents),
            full_predicate.replace("-", " "),
            *(labels[p.entity] for p in situation.participants),
        )
    )
    # An event that declares nothing stays unknown; it is never read as an assertion.
    polarity, modality, _ = situation_qualifiers(situation)
    modality = modality or "unknown"
    return _Content(
        predicate,
        participants,
        contexts[situation.context],
        polarity or "unknown",
        {"necessary": "asserted", "probable": "possible"}.get(modality, modality),
        stem_set(text),
        role_labels=_RoleLabels(
            predicate=full_predicate.strip(),
            agents=frozenset(
                lower(labels[p.entity]).strip() for p in situation.participants if p.role == "agent"
            )
            - {""},
            patients=frozenset(
                lower(labels[p.entity]).strip()
                for p in situation.participants
                if p.role == "patient"
            )
            - {""},
        )
        if distinct_roles
        else None,
    )


def _role_exchange(unit: _RoleLabels | None, target: _RoleLabels | None) -> RoleExchange:
    if unit is None or target is None or not unit.predicate or not target.predicate:
        return RoleExchange(status="missing-predicate")
    if unit.predicate != target.predicate:
        return RoleExchange(status="different-predicate")
    # A shared label in both roles cannot distinguish retention from exchange.
    forward = sorted((target.agents - target.patients) & (unit.patients - unit.agents))
    backward = sorted((target.patients - target.agents) & (unit.agents - unit.patients))
    if forward and backward:
        status: Literal["exchanged", "no-exchange", "incomplete-roles"] = "exchanged"
    elif not all((target.agents, target.patients, unit.agents, unit.patients)):
        status = "incomplete-roles"
    else:
        status = "no-exchange"
    return RoleExchange(
        status=status, agent_to_patient=tuple(forward), patient_to_agent=tuple(backward)
    )


def _historical_reversal(unit: _Content, target: _Content, same_predicate: bool) -> bool:
    ua, up, ta, tp = (
        unit.role("agent"),
        unit.role("patient"),
        target.role("agent"),
        target.role("patient"),
    )
    pa, aa, ap, pp = bool(up & ta), bool(ua & ta), bool(ua & tp), bool(up & tp)
    one_inverted = (pa and bool(ua) and not aa) or (ap and bool(up) and not pp)
    return (pa and ap) or (one_inverted and same_predicate)


def _contradictions(
    unit: _Content, target: _Content, same_predicate: bool, reversed_roles: bool
) -> tuple[Facet, ...]:
    facets: list[Facet] = []
    if reversed_roles:
        facets.append("role-reversal")
    if (
        same_predicate
        and "unknown" not in (unit.polarity, target.polarity)
        and unit.polarity != target.polarity
    ):
        facets.append("polarity")
    if same_predicate and unit.modality == "asserted" and target.context != "narrated":
        facets.append("context")
    unrealized = {"intended", "desired", "counterfactual"}
    if same_predicate and (
        (unit.modality == "asserted" and target.modality in unrealized)
        or (target.modality == "asserted" and unit.modality in unrealized)
    ):
        facets.append("modality")
    return tuple(facets)


def _query(content: _Content) -> set[tuple[int, str, str]]:
    result = {(2, "lemma", token) for token in content.lemmas}
    if content.predicate is not None:
        result.add((0, "predicate", content.predicate))
    for role, names in content.participants:
        result.update((1, role, name) for name in names)
    return result


def _lexical_distance(left: _Content, right: _Content) -> float:
    union = left.lemmas | right.lemmas
    return 1 - len(left.lemmas & right.lemmas) / len(union) if union else 1.0


def _nominate(
    unit: str,
    situation: str | None,
    content: _Content,
    selection: RecallSelection,
    targets: dict[str, _Content],
    postings: dict[tuple[int, str, str], tuple[str, ...]],
    spec: LocalEvidenceSpec,
) -> RetrievalRow:
    if selection.targets is not None:
        if any(target not in targets for target in selection.targets):
            raise ValueError("nominated anchor is outside the checked source")
        return RetrievalRow(
            unit=unit,
            situation=situation,
            status="supplied",
            nominations=tuple(Nomination(target=t, score=None) for t in selection.targets),
            postings_read=0,
            candidates_seen=len(selection.targets),
        )
    query = _query(content)
    if not query:
        return RetrievalRow(
            unit=unit,
            situation=situation,
            status="abstained",
            nominations=(),
            postings_read=0,
            candidates_seen=0,
        )
    candidates: set[str] = set()
    reads = 0
    limited = False
    for key in sorted(query):
        for target_id in postings.get(key, ()):
            if reads == spec.max_postings:
                limited = True
                break
            reads += 1
            candidates.add(target_id)
        if limited:
            break
    scores = []
    for anchor in candidates:
        target = targets[anchor]
        role_hits = sum(bool(names & target.role(role)) for role, names in content.participants)
        score = (
            1
            - _lexical_distance(content, target)
            + float(content.predicate is not None and content.predicate == target.predicate)
            + role_hits / max(1, len(content.participants))
        )
        scores.append(Nomination(target=anchor, score=score))
    scores.sort(key=lambda n: (-(n.score or 0.0), n.target))
    limited = limited or len(scores) > spec.max_candidates
    return RetrievalRow(
        unit=unit,
        situation=situation,
        status="search-limited" if limited else "ranked" if scores else "empty",
        nominations=tuple(scores[: spec.max_candidates]),
        postings_read=reads,
        candidates_seen=len(candidates),
    )


def _price(
    unit: str,
    target_id: str,
    content: _Content,
    target: _Content,
    level: int,
    max_level: int,
    function: Function,
    state: SequenceState,
    gates: tuple[MemberGate, ...],
    semantic: SemanticEstimate,
    policy: LocalCostPolicy,
    chart: ChartReduction | None = None,
) -> LocalCell:
    distortion = policy.distortion_penalty * len(state.facets)
    if not math.isfinite(distortion):
        raise ValueError("raw distortion term exceeds finite numeric range")
    terms: dict[CostTerm, float] = {
        "propositional": float(content.predicate != target.predicate)
        if content.predicate is not None and target.predicate is not None
        else 0.5,
        "distortion": distortion,
    }
    names = frozenset(n for _, values in target.participants for n in values)
    credit = sum(
        1.0 if values & target.role(role) else 0.5 if values & names else 0.0
        for role, values in content.participants
    )
    terms["entity"] = 1 - credit / len(content.participants) if content.participants else 0.5
    preferred = (
        None
        if function == "not-assessed"
        else 1
        if function == "summary"
        else max_level
        if function in ("association", "evaluation")
        else 1
        if content.predicate is None and not content.participants
        else 0
    )
    terms["granularity"] = min(1.0, 0.5 * abs(level - preferred)) if preferred is not None else 0.0
    slot_defaults: dict[CostTerm, str] = {}
    if content.predicate is None or target.predicate is None:
        slot_defaults["propositional"] = "unspecified-predicate-half-cost"
    if not content.participants:
        slot_defaults["entity"] = "unspecified-participants-half-cost"
    if preferred is None:
        slot_defaults["granularity"] = "unassessed-function-no-level-preference"
    missing: dict[CostTerm, str] = {
        "chart": "no-chart-representation",
        "structural": "no-chart-representation",
    }
    if chart is not None:
        if chart.distance is not None:
            terms["chart"] = chart.distance
            del missing["chart"]
        else:
            assert chart.missing_reason is not None
            missing["chart"] = chart.missing_reason
        if chart.structural is None:
            missing["structural"] = "no-structural-provider"
        elif chart.structural.distance is not None:
            terms["structural"] = chart.structural.distance
            del missing["structural"]
        else:
            assert chart.structural.missing_reason is not None
            missing["structural"] = chart.structural.missing_reason
    imputed: dict[CostTerm, str] = {}
    if semantic.status != "ineligible":
        terms["semantic"] = (
            semantic.value if semantic.value is not None else policy.missing_semantic
        )
        if semantic.status == "missing":
            assert semantic.reason is not None
            imputed["semantic"] = semantic.reason
    else:
        assert semantic.reason is not None
        missing["semantic"] = semantic.reason
    eligible: set[CostTerm] = set(terms)
    if chart is not None and chart.eligible:
        eligible.add("chart")
        if chart.structural is not None:
            eligible.add("structural")
    eligible.add("sensory")
    if content.sensory:
        terms["sensory"] = 1 - len(content.sensory & target.lemmas) / len(content.sensory)
    else:
        missing["sensory"] = "all-missing"
    measured = set(terms) - set(imputed)
    w_eligible = math.fsum(policy.weights.get(k, 0.0) for k in eligible)
    w_measured = math.fsum(policy.weights.get(k, 0.0) for k in measured)
    support = w_measured / w_eligible if w_eligible > 0 else None
    if support == 0 and w_measured > 0:
        raise ValueError("positive support share cannot be represented in binary64")
    lost_semantic = semantic.status == "ineligible" and policy.weights.get("semantic", 0.0) > 0
    structural_unavailable = (
        chart is not None
        and chart.structural is not None
        and chart.structural.distance is None
        and policy.weights.get("structural", 0.0) > 0
    )
    excluded = (support is not None and w_measured == 0) or (
        support is None and (lost_semantic or structural_unavailable)
    )
    total = None
    if not excluded:
        # Wide intermediate arithmetic avoids overflow/underflow in the missing-term
        # scaling ratio. Absolute outputs must still fit a finite binary64 cost.
        with localcontext(computation_context(80)):
            weights = {k: Decimal.from_float(policy.weights.get(k, 0.0)) for k in _TERMS}
            priced = sum((weights[k] * Decimal.from_float(v) for k, v in terms.items()), Decimal(0))
            w_present = sum((weights[k] for k in terms), Decimal(0))
            denominator = sum((weights[k] for k in eligible), Decimal(0))
            scaled = (
                priced * denominator / w_present if w_present > 0 and denominator > 0 else priced
            )
            total = float(scaled + Decimal.from_float(policy.function_prior.get(function, 0.0)))
        if not math.isfinite(total):
            raise ValueError("local cost exceeds finite numeric range")
    return LocalCell(
        unit=unit,
        target=target_id,
        state=state,
        gate_members=gates,
        chart=chart,
        terms=terms,
        slot_defaults=slot_defaults,
        missing=missing,
        imputed=imputed,
        eligible=tuple(k for k in _TERMS if k in eligible),
        measured=tuple(k for k in _TERMS if k in measured),
        support=support,
        support_reason="assessed" if support is not None else "zero-eligible-weight",
        excluded=excluded,
        total=total,
    )


def derive_local_evidence(
    source: SupportedAccount, recall: SupportedAccount, spec: LocalEvidenceSpec
) -> LocalEvidenceResult:
    """Generate local evidence from independent accounts; never alter reference or fidelity."""
    return _derive_local_evidence(
        require_text_account(source),
        require_text_account(recall),
        _validate_instance(LocalEvidenceSpec, spec),
    )


class _ReferencePolicy(Protocol):
    """The independent reference producer chooses a complete source level before pricing."""

    @property
    def level(self) -> int: ...
    @property
    def pricing(self) -> str: ...
    def _nominate(
        self,
        unit: str,
        situation: str | None,
        content: _Content,
        targets: dict[str, _Content],
        table: dict[str, SemanticEstimate],
    ) -> RetrievalRow: ...


@dataclass(frozen=True)
class _PricedRows:
    projection: SourceProjection
    retrieval: tuple[RetrievalRow, ...]
    cell_groups: tuple[tuple[LocalCell, ...], ...]
    rows: tuple[SequenceRow, ...]

    @property
    def cells(self) -> tuple[LocalCell, ...]:
        return tuple(cell for group in self.cell_groups for cell in group)


def _measured_semantic_cell(
    unit: str,
    target: str,
    state: SequenceState,
    gates: tuple[MemberGate, ...],
    estimate: SemanticEstimate,
    chart: ChartReduction | None = None,
) -> LocalCell:
    observed = estimate.value is not None
    return LocalCell(
        unit=unit,
        target=target,
        state=state,
        gate_members=gates,
        chart=chart,
        terms={"semantic": estimate.value} if estimate.value is not None else {},
        slot_defaults={},
        missing={"semantic": estimate.reason} if estimate.reason else {},
        imputed={},
        eligible=("semantic",) if estimate.status != "ineligible" else (),
        measured=("semantic",) if observed else (),
        support=1.0 if observed else 0.0 if estimate.status == "missing" else None,
        support_reason="zero-eligible-weight" if estimate.status == "ineligible" else "assessed",
        excluded=not observed,
        total=estimate.value,
    )


type _ChartedContent = tuple[_Content, str | None]
type _TargetKey = tuple[_ChartedContent, str, frozenset[tuple[_ChartedContent, int]]]


@dataclass(frozen=True)
class _RecallQuery:
    selection: RecallSelection
    content: _Content
    situation: str | None


def _content_table(
    table: dict[str, dict[str, SemanticEstimate]],
    queries: dict[str, _RecallQuery],
    target_keys: dict[str, _TargetKey],
    recall_keys: dict[str, str],
) -> Callable[[str], dict[str, SemanticEstimate]]:
    keys = {
        key: (q.selection.function, q.content, recall_keys.get(key)) for key, q in queries.items()
    }
    anchors: dict[_TargetKey, list[str]] = defaultdict(list)
    for anchor, target_key in target_keys.items():
        anchors[target_key].append(anchor)
    by_content: dict[tuple[Function, _Content, str | None], dict[_TargetKey, SemanticEstimate]] = (
        defaultdict(dict)
    )
    for key, measurements in table.items():
        row = by_content[keys[key]]
        for anchor, estimate in measurements.items():
            if anchor in target_keys and row.setdefault(target_keys[anchor], estimate) != estimate:
                raise ValueError(
                    "equal content pairs carry conflicting local reference measurements"
                )

    def read_unit(unit: str) -> dict[str, SemanticEstimate]:
        return {a: v for key, v in by_content[keys[unit]].items() for a in anchors[key]}

    return read_unit


@dataclass(frozen=True)
class _AccountContent:
    projection: SourceProjection
    targets: dict[str, _Content]
    members: dict[str, tuple[str, ...]]
    queries: dict[str, _RecallQuery]
    table: dict[str, dict[str, SemanticEstimate]]


def _prepare_account_content(
    source: SupportedAccount,
    recall: SupportedAccount,
    spec: LocalEvidenceSpec,
    unit_memberships: dict[str, str | None] | None = None,
    propositions: dict[str, tuple[str, ...]] | None = None,
    measurements: tuple[PropositionMeasurement, ...] = (),
) -> _AccountContent:
    """Resolve actual account occurrences and their scoring content before selecting a method."""
    projection, anchor_supports = _project_source_and_supports(source, spec.projection)
    if not recall.documents or any(d.side != "recall" for d in recall.documents):
        raise ValueError("local evidence requires an independent recall-only account")
    source_situations = {s.id: s for s in source._situations()}
    source_docs = {d.id: d.text for d in source.documents}
    source_labels = {e.id: e.label for e in source.entities}
    source_contexts: dict[str, str] = {c.id: c.kind for c in source.contexts}
    distinct_roles = spec.schema_version == "storymodel.local-evidence-spec/v4"
    targets = {
        key: _situation_content(s, source_labels, source_contexts, source_docs, distinct_roles)
        for key, s in source_situations.items()
    }
    children: dict[str, list[str]] = defaultdict(list)
    for node in projection.nodes:
        if node.parent is not None:
            children[node.parent].append(node.anchor)
    leaves: dict[str, tuple[str, ...]] = {}

    def under(anchor: str) -> tuple[str, ...]:
        if anchor not in leaves:
            pending, found = [anchor], []
            while pending:
                child = pending.pop()
                if child in source_situations:
                    found.append(child)
                else:
                    pending.extend(children.get(child, ()))
            leaves[anchor] = tuple(sorted(found))
        return leaves[anchor]

    summaries = projection.policy.summaries
    for segment_id, segment_supports in anchor_supports.items():
        if segment_id in source_situations:
            continue
        members = under(segment_id)
        participants = tuple(
            sorted(
                set(p for member in members for p in targets[member].participants),
                key=lambda p: (p[0], tuple(sorted(p[1]))),
            )
        )
        lemmas = stem_set(_text(segment_supports, source_docs)) | frozenset(
            token for _, names in participants for name in names for token in stem_set(name)
        )
        summary = summaries.entries.get(segment_id) if summaries is not None else None
        if isinstance(summary, StatedSummary):
            lemmas |= stem_set(summary.text)
        targets[segment_id] = _Content(None, participants, "narrated", "unknown", "unknown", lemmas)
    recall_units = {u.id: u for u in recall.units if u.kind == "recall"}
    recall_situations = {s.id: s for s in recall._situations()}
    recall_docs = {d.id: d.text for d in recall.documents}
    recall_labels = {e.id: e.label for e in recall.entities}
    recall_contexts: dict[str, str] = {c.id: c.kind for c in recall.contexts}
    by_document: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for situation_id, item in recall_situations.items():
        evidence = text_evidence(item.evidence)
        documents = {s.document for s in evidence}
        if len(documents) == 1:
            by_document[next(iter(documents))].append(
                (min(p.start for s in evidence for p in s.spans), situation_id)
            )
    for entries in by_document.values():
        entries.sort()
    sensory: dict[tuple[str, str | None], set[str]] = defaultdict(set)
    for detail in recall.details:
        if detail.kind == "perceptual" and (propositions is None or detail.event is not None):
            sensory[(detail.unit, detail.event if propositions is not None else None)].update(
                stem_set(detail.content)
            )
    queries: dict[str, _RecallQuery] = {}
    for selected in spec.units:
        unit = recall_units.get(selected.unit)
        if unit is None:
            raise ValueError("selected unit is outside the recall account")
        explicit = propositions.get(unit.id) if propositions is not None else None
        available = []
        if selected.situation is not None:
            explicit = (selected.situation,)
        if unit_memberships is not None or (explicit is None and selected.content == "auto"):
            support = text_support(unit.support)
            entries = by_document.get(support.document, [])
            first = bisect_left(entries, (support.spans[0].start, ""))
            last = bisect_left(entries, (support.spans[-1].end, ""))
            available = [
                recall_situations[key]
                for _, key in entries[first:last]
                if all(contained_in(e, (unit.support,)) for e in recall_situations[key].evidence)
            ]
            if unit_memberships is not None:
                for member in available:
                    unit_memberships[member.id] = None if member.id in unit_memberships else unit.id
        if explicit is not None:
            available = []
            for key in explicit:
                situation = recall_situations.get(key)
                if situation is None or not all(
                    contained_in(e, (unit.support,)) for e in situation.evidence
                ):
                    raise ValueError(
                        "selected situation must have all evidence within its recall unit"
                    )
                available.append(situation)
        if propositions is not None:
            for situation in available:
                if situation.id in queries:
                    raise ValueError("one recall situation was selected in several units")
                content = _situation_content(
                    situation, recall_labels, recall_contexts, recall_docs, distinct_roles
                )
                content = replace(
                    content, sensory=frozenset(sensory.get((unit.id, situation.id), ()))
                )
                queries[situation.id] = _RecallQuery(selected, content, situation.id)
            continue
        if len(available) > 1 and selected.content == "auto":
            raise ValueError(
                "several situations fit recall unit; select one or use text-only content"
            )
        single = available[0] if available and selected.content == "auto" else None
        unit_text = stem_set(_text((text_support(unit.support),), recall_docs))
        content = (
            _situation_content(single, recall_labels, recall_contexts, recall_docs, distinct_roles)
            if single is not None
            else _Content(None, (), "narrated", "unknown", "unknown", unit_text)
        )
        content = replace(
            content,
            lemmas=content.lemmas | unit_text,
            sensory=frozenset(sensory.get((unit.id, None), ())),
        )
        queries[unit.id] = _RecallQuery(selected, content, single.id if single else None)

    table: dict[str, dict[str, SemanticEstimate]] = defaultdict(dict)
    coordinates = (
        ((m.situation, m.target, m.estimate) for m in measurements)
        if propositions is not None
        else ((c.unit, c.target, c.estimate) for c in spec.semantic_cells)
    )
    for query, target, estimate in coordinates:
        if query not in queries or target not in targets:
            if propositions is not None:
                raise ValueError("measurement is outside selected situations or source anchors")
            raise ValueError("semantic cell is outside selected units or source anchors")
        table[query][target] = estimate
    return _AccountContent(projection, targets, leaves, queries, table)


def _candidate_postings(
    targets: dict[str, _Content],
) -> dict[tuple[int, str, str], tuple[str, ...]]:
    inverted: dict[tuple[int, str, str], list[str]] = defaultdict(list)
    for anchor, content in targets.items():
        for key in _query(content):
            inverted[key].append(anchor)
    return {key: tuple(sorted(values)) for key, values in inverted.items()}


def _member_comparison(
    unit_id: str,
    member: str,
    unit: _Content,
    target: _Content,
    recall_chart: ChartObservation | None,
    source_chart: ChartObservation | None,
    order_free: bool,
    distinct_roles: bool,
    measure_structure: Callable[[str, str], StructuralEstimate] | None,
) -> tuple[MemberGate, ComparedMember | None]:
    use_graph = recall_chart is None or source_chart is None
    exchange = None
    if distinct_roles:
        ur, tr = unit.role_labels, target.role_labels
        same_predicate = (
            ur is not None
            and tr is not None
            and bool(ur.predicate)
            and ur.predicate == tr.predicate
        )
        if use_graph:
            exchange = _role_exchange(ur, tr)
        reversed_roles = exchange is not None and exchange.status == "exchanged"
    else:
        same_predicate = unit.predicate is not None and unit.predicate == target.predicate
        reversed_roles = use_graph and _historical_reversal(unit, target, same_predicate)
    facets = _contradictions(unit, target, same_predicate, reversed_roles)
    if recall_chart is None or source_chart is None:
        engaged = bool(facets) or same_predicate
        return MemberGate(
            target=member, engaged=engaged, facets=facets, role_exchange=exchange
        ), None
    report = compare_charts(recall_chart.chart, source_chart.chart, order_free=order_free)
    if len(report.gate_readings) != 1:
        raise AmbiguousChartGates(unit_id, member, report)
    facet_names: dict[str, Facet] = {
        "role-reversal": "role-reversal",
        "polarity-conflict": "polarity",
        "embedding-conflict": "context",
    }
    chart_facets = tuple(facet_names[f] for f in report.gate_readings[0])
    retained = tuple(f for f in facets if f not in ("role-reversal", "polarity", "context"))
    facets = (*chart_facets, *retained)
    gate = MemberGate(
        target=member, engaged=bool(report.matched_predicates or facets), facets=facets
    )
    return gate, ComparedMember(
        member=member,
        observation=source_chart.id,
        comparison=report,
        excluded_by=facets,
        structural=measure_structure(recall_chart.id, source_chart.id)
        if measure_structure and not facets
        else None,
    )


def _chart_reduction(
    members: tuple[str, ...],
    source: dict[str, ChartObservation],
    recall: ChartObservation | None,
    compared: tuple[ComparedMember, ...],
    structural: bool,
) -> ChartReduction:
    charted = tuple(m for m in members if m in source)
    distance = min(
        (1 - m.comparison.structural_score for m in compared if not m.excluded_by), default=None
    )
    chart_reason: (
        Literal["no-recall-chart", "no-member-charts", "all-charted-members-contradict"] | None
    ) = None
    if distance is None:
        if recall is None:
            chart_reason = "no-recall-chart"
        elif not charted:
            chart_reason = "no-member-charts"
        else:
            chart_reason = "all-charted-members-contradict"
    estimate = None
    if structural:
        measured = [m.structural for m in compared if m.structural is not None]
        minimum = min((e.distance for e in measured if e.distance is not None), default=None)
        if minimum is not None or chart_reason is not None:
            estimate = StructuralEstimate(distance=minimum, missing_reason=chart_reason)
        else:
            # Every compatible comparison shares the same recall chart.
            reason: Literal[
                "empty-recall-chart", "empty-source-chart", "all-compatible-member-charts-empty"
            ]
            if recall is not None and not recall.chart.concepts:
                reason = "empty-recall-chart"
            elif len(members) == 1:
                reason = "empty-source-chart"
            else:
                reason = "all-compatible-member-charts-empty"
            estimate = StructuralEstimate(distance=None, missing_reason=reason)
    return ChartReduction(
        source_members=members,
        charted_members=charted,
        recall_observation=recall.id if recall else None,
        compared=compared,
        distance=distance,
        missing_reason=chart_reason,
        structural=estimate,
    )


def _price_account_rows(
    source: SupportedAccount,
    recall: SupportedAccount,
    spec: LocalEvidenceSpec,
    unit_memberships: dict[str, str | None] | None = None,
    reference: _ReferencePolicy | None = None,
    *,
    propositions: dict[str, tuple[str, ...]] | None = None,
    measurements: tuple[PropositionMeasurement, ...] = (),
) -> _PricedRows:
    """Construct unit content and all admitted state prices before any sequence operations."""
    prepared = _prepare_account_content(
        source, recall, spec, unit_memberships, propositions, measurements
    )
    projection, targets = prepared.projection, prepared.targets
    queries, semantic_table = prepared.queries, prepared.table
    nodes = {n.anchor: n for n in projection.nodes}
    max_level = max((n.level for n in projection.nodes), default=0)
    source_charts = spec.charts.source._bind(source, "source") if spec.charts else {}
    recall_charts = spec.charts.recall._bind(recall, "recall") if spec.charts else {}
    selected_charts: dict[str, ChartObservation] = {}
    for key, query in queries.items():
        situation = query.situation
        record = recall_charts.get(query.selection.unit) if propositions is None else None
        if situation is not None and situation in recall_charts:
            if record is not None:
                raise ValueError("both recall unit and selected situation supply a chart")
            record = recall_charts[situation]
        if record is not None:
            selected_charts[key] = record
    program = spec.structural
    observations = (
        {
            obs.id: obs
            for inventory in (source_charts, selected_charts)
            for obs in inventory.values()
        }
        if program
        else {}
    )

    @cache
    def profile(observation: str) -> StructuralProfile:
        assert program is not None
        return program.features(observations[observation].chart)

    def structural_measure(query_id: str, member_id: str) -> StructuralEstimate:
        query = profile(query_id)
        if query.empty:
            return StructuralEstimate(distance=None, missing_reason="empty-recall-chart")
        member_profile = profile(member_id)
        if member_profile.empty:
            return StructuralEstimate(distance=None, missing_reason="empty-source-chart")
        return StructuralEstimate(distance=query.distance(member_profile), missing_reason=None)

    cut: dict[str, _Content] = {}
    postings = {}
    if reference is not None:
        cut = {n.anchor: targets[n.anchor] for n in projection.nodes if n.level == reference.level}
        if not cut:
            raise ValueError("local reference requires a nonempty source level cut")
    elif any(u.targets is None for u in spec.units):
        postings = _candidate_postings(targets)
    retrieval, cell_groups, rows = [], [], []
    content_table = None
    if reference is not None and spec.semantic == "table":
        # Scores must depend only on content available to this scorer. Repeated
        # observations keep separate identities and share their measured evidence.
        def content_key(obs: ChartObservation) -> str:
            key = chart_content_key(obs.chart)
            # The WL scorer can see embedding connectivity that the historical content projection
            # omits. A semantic-only reference retains its original measurement population.
            if (
                program is not None
                and reference is not None
                and reference.pricing != "measured-semantic"
                and spec.costs.weights.get("structural", 0) > 0
            ):
                return digest((key, profile(obs.id).fingerprint))
            return key

        @cache
        def target_key(anchor: str) -> _ChartedContent:
            observation = source_charts.get(anchor)
            return targets[anchor], content_key(observation) if observation else None

        target_keys: dict[str, _TargetKey] = {
            anchor: (
                target_key(anchor),
                nodes[anchor].kind,
                frozenset(Counter(target_key(m) for m in prepared.members[anchor]).items())
                if nodes[anchor].kind == "segment"
                else frozenset(),
            )
            for anchor in cut
        }
        recall_keys = {u: content_key(obs) for u, obs in selected_charts.items()}
        content_table = _content_table(semantic_table, queries, target_keys, recall_keys)
    for key, query in queries.items():
        selected, content, selected_situation = query.selection, query.content, query.situation
        unit_id = selected.unit
        unit_table = content_table(key) if content_table else semantic_table.get(key, {})
        nominated = (
            reference._nominate(unit_id, selected_situation, content, cut, unit_table)
            if reference is not None
            else _nominate(unit_id, selected_situation, content, selected, targets, postings, spec)
        )
        retrieval.append(nominated)
        recall_chart = selected_charts.get(key)

        @cache
        def compare_member(member: str) -> tuple[MemberGate, ComparedMember | None]:
            return _member_comparison(
                unit_id,
                member,
                content,
                targets[member],
                recall_chart,
                source_charts.get(member),
                reference is not None,
                spec.schema_version == "storymodel.local-evidence-spec/v4",
                structural_measure if program is not None else None,
            )

        cells = []
        costs = []
        for nomination in nominated.nominations:
            anchor = nomination.target
            target, node = targets[anchor], nodes[anchor]
            members = (anchor,) if node.kind == "situation" else prepared.members[anchor]
            comparisons = tuple(compare_member(m) for m in members)
            gates = tuple(gate for gate, _ in comparisons)
            engaged = [gate for gate in gates if gate.engaged]
            facets = (
                tuple(sorted({facet for gate in engaged for facet in gate.facets}))
                if engaged and all(gate.facets for gate in engaged)
                else ()
            )
            chart = (
                _chart_reduction(
                    members,
                    source_charts,
                    recall_chart,
                    tuple(report for _, report in comparisons if report is not None),
                    program is not None,
                )
                if spec.charts is not None
                else None
            )
            state = SequenceState(
                kind="distorted" if facets else "source",
                anchor_kind=node.kind,
                anchor=anchor,
                facets=facets,
            )
            semantic = (
                SemanticEstimate(status="observed", value=_lexical_distance(content, target))
                if spec.semantic == "lexical"
                else unit_table.get(
                    anchor,
                    SemanticEstimate(status="missing", reason="provider-abstained"),
                )
            )
            cell = (
                _measured_semantic_cell(unit_id, anchor, state, gates, semantic, chart)
                if reference is not None and reference.pricing == "measured-semantic"
                else _price(
                    unit_id,
                    anchor,
                    content,
                    target,
                    node.level,
                    max_level,
                    selected.function,
                    state,
                    gates,
                    semantic,
                    spec.costs,
                    chart,
                )
            )
            cells.append(cell)
            if not cell.excluded:
                assert cell.total is not None
                costs.append(StateCost(state=state, cost=cell.total))
        external = ("unranked",) if nominated.status == "abstained" else _EXTERNALS
        natural = _NATURAL[selected.function]
        for destination in external:
            external_cost = spec.costs.external_floor + (
                0
                if destination == "unranked" or natural is None or destination == natural
                else spec.costs.external_mismatch
            )
            costs.append(
                StateCost(
                    state=SequenceState(kind="external", external=destination), cost=external_cost
                )
            )
        cell_groups.append(tuple(cells))
        rows.append(SequenceRow(unit=unit_id, costs=tuple(costs)))
    return _PricedRows(projection, tuple(retrieval), tuple(cell_groups), tuple(rows))


def _derive_local_evidence(
    source: SupportedAccount,
    recall: SupportedAccount,
    spec: LocalEvidenceSpec,
    unit_memberships: dict[str, str | None] | None = None,
) -> LocalEvidenceResult:
    """Price checked inputs; optionally retain the unique covering unit for each situation."""
    priced = _price_account_rows(source, recall, spec, unit_memberships)
    sequence = build_source_sequence(
        source,
        recall,
        SourceSequenceSpec(
            rows=priced.rows,
            projection=spec.projection,
            weights=spec.transitions,
            temperature=spec.temperature,
        ),
    )
    return LocalEvidenceResult(
        schema_version="storymodel.local-evidence/v4"
        if spec.schema_version == "storymodel.local-evidence-spec/v4"
        else "storymodel.local-evidence/v3"
        if spec.structural is not None
        else "storymodel.local-evidence/v2"
        if spec.charts
        else "storymodel.local-evidence/v1",
        source_sha256=sequence.source_sha256,
        recall_sha256=sequence.recall_sha256,
        spec_sha256=digest(spec.model_dump(mode="json")),
        retrieval=priced.retrieval,
        cells=priced.cells,
        sequence=sequence,
    )


def verify_local_evidence(
    source: SupportedAccount,
    recall: SupportedAccount,
    spec: LocalEvidenceSpec,
    result: LocalEvidenceResult,
) -> LocalEvidenceResult:
    """Recompute nominations, gates, support, costs and transitions against original snapshots."""
    checked = _validate_instance(LocalEvidenceResult, result)
    expected = derive_local_evidence(source, recall, spec)
    if checked != expected:
        raise ValueError("local evidence differs from original account inputs or specification")
    return expected


def infer_accounts(
    source: SupportedAccount, recall: SupportedAccount, spec: LocalEvidenceSpec
) -> AccountInferenceResult:
    """Run the account-to-inference path without supplied state costs or transition matrices."""
    evidence = derive_local_evidence(source, recall, spec)
    return AccountInferenceResult(
        evidence=evidence, inference=infer_sequence(evidence.sequence.request)
    )


def verify_account_inference(
    source: SupportedAccount,
    recall: SupportedAccount,
    spec: LocalEvidenceSpec,
    result: AccountInferenceResult,
) -> AccountInferenceResult:
    """Bind posterior output and every preceding evidence stage to the actual independent inputs."""
    checked = _validate_instance(AccountInferenceResult, result)
    expected = infer_accounts(source, recall, spec)
    if checked != expected:
        raise ValueError("account inference differs from original inputs")
    return expected


def infer_refined_accounts(
    source: SupportedAccount, recall: SupportedAccount, spec: RefinedInferenceSpec
) -> RefinedAccountInference:
    """Project stated recall relations to distinct units, then refine the existing sequence."""
    spec = _validate_instance(RefinedInferenceSpec, spec)
    source, recall = require_text_account(source), require_text_account(recall)
    units = {u.id: text_support(u.support) for u in recall.units if u.kind == "recall"}
    documents = {units[s.unit].document for s in spec.local.units if s.unit in units}
    if len(documents) > 1:
        raise ValueError("refinement requires one recall document per sequence")
    owners: dict[str, str | None] = {}
    evidence = _derive_local_evidence(source, recall, spec.local, owners)
    root = {c.id for c in recall.contexts if c.kind == "narrated"}
    excluded: dict[str, ClaimExclusion] = {}
    claims: list[tuple[str, str, str, Literal["before", "causes", "simultaneous"]]] = []
    for r in recall.relations:
        if r.kind in ("before", "causes"):
            if r.context not in root:
                excluded[r.id] = "attributed-context"
            else:
                claims.append((r.id, r.source, r.target, r.kind))
    if isinstance(recall, RichAccount):
        for c in recall.temporal_relations:
            if c.context not in root:
                excluded[c.id] = "attributed-context"
            elif c.status != "surface-explicit":
                excluded[c.id] = "not-stated"
            elif c.relation in ("before", "equal"):
                kind: Literal["before", "simultaneous"] = (
                    "before" if c.relation == "before" else "simultaneous"
                )
                claims.append((c.id, c.source, c.target, kind))
            else:
                excluded[c.id] = "unsupported-temporal-relation"

    relations = []
    seen = set()
    for claim, left, right, relation in sorted(claims):
        a, b = owners.get(left), owners.get(right)
        if left not in owners or right not in owners:
            excluded[claim] = "outside-selected-units"
        elif a is None or b is None:
            excluded[claim] = "ambiguous-unit-membership"
        elif a == b:
            excluded[claim] = "within-one-unit"
        else:
            if relation == "simultaneous" and b < a:
                a, b = b, a
            key = (a, b, relation)
            if key in seen:
                excluded[claim] = "duplicate-unit-edge"
            else:
                seen.add(key)
                relations.append(
                    UnitRelation(claim=claim, from_unit=a, to_unit=b, relation=relation)
                )
    refinement = refine_sequence(
        evidence.sequence.request, evidence.sequence.projection, tuple(relations), spec.policy
    )
    return RefinedAccountInference(
        spec_sha256=digest(spec.model_dump(mode="json")),
        evidence=evidence,
        refinement=refinement,
        excluded_claims=excluded,
    )


def verify_refined_accounts(
    source: SupportedAccount,
    recall: SupportedAccount,
    spec: RefinedInferenceSpec,
    result: RefinedAccountInference,
) -> RefinedAccountInference:
    """Replay the original accounts and compare the full claim selection, costs and inference."""
    checked = _validate_instance(RefinedAccountInference, result)
    expected = infer_refined_accounts(source, recall, spec)
    if checked != expected:
        raise ValueError("refined inference differs from original inputs")
    return expected


def _resolve_account_inference(
    source: SupportedAccount,
    recall: SupportedAccount,
    spec: LocalEvidenceSpec | RefinedInferenceSpec,
    saved: AccountInferenceResult | RefinedAccountInference | None,
) -> AccountInferenceResult | RefinedAccountInference:
    """Recompute the declared model and bind any supplied result to both accounts."""
    if isinstance(spec, RefinedInferenceSpec):
        if saved is None:
            return infer_refined_accounts(source, recall, spec)
        if isinstance(saved, RefinedAccountInference):
            return verify_refined_accounts(source, recall, spec, saved)
    else:
        if saved is None:
            return infer_accounts(source, recall, spec)
        if isinstance(saved, AccountInferenceResult):
            return verify_account_inference(source, recall, spec, saved)
    raise ValueError("saved inference family differs from the inference specification")
