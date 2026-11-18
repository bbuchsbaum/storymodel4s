"""Situation-level interview profiles from supplied, detail-bound structural readings."""

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from ._base import Digest, Model, Name, _validate_instance
from .chronology import TemporalClaim
from .interview import Boundary
from .interview_profile import _HALF, _address_shares
from .interview_protocol import InterviewProtocol
from .interview_scores import Coverage, _as_float, _sum
from .interview_scoring import InterviewAssessments, _bind_units
from .model import Detail, Event, Relation, State, contained_in
from .rich_account import RichAccount, SupportedAccount, require_text_account
from .serialization import canonical, digest, strict_json

type Modality = Literal[
    "visual", "auditory", "tactile", "motor", "spatial", "olfactory", "gustatory", "interoceptive"
]
type MentalKind = Literal["thought", "emotion", "intention", "belief", "uncertainty", "desire"]


class SituationFact(Model):
    """A supplied interpretation of a detail about one evidenced recall situation."""

    kind: Literal["situation", "time-anchor", "place-anchor", "movement"]
    situation: Name


class RelationFact(Model):
    """A directly supported causal or temporal relation already admitted to the account."""

    kind: Literal["relation"] = "relation"
    claim: Name


class ElaborationFact(Model):
    """An annotation of a detail explicitly elaborating one situation with another."""

    kind: Literal["elaboration"] = "elaboration"
    parent: Name
    child: Name


class PerceptualFact(Model):
    """An observed modality counted at the situation, or the response for nonsituational content."""

    kind: Literal["perceptual"] = "perceptual"
    modality: Modality
    situation: Name | None


class MentalFact(Model):
    """One supplied mental-state kind attributed at the response grain."""

    kind: Literal["mental"] = "mental"
    state: MentalKind


class NoSituation(Model):
    """The supplied reading identifies nonsituational content."""

    kind: Literal["no-situation"] = "no-situation"


class Unassessed(Model):
    """Structural interpretation is unavailable for this detail."""

    kind: Literal["unassessed"] = "unassessed"
    reason: Name


type Reading = Annotated[
    SituationFact
    | RelationFact
    | ElaborationFact
    | PerceptualFact
    | MentalFact
    | NoSituation
    | Unassessed,
    Field(discriminator="kind"),
]


class StructuralReadings(Model):
    """One structural reading or explicit missing reason for each admitted detail."""

    schema_version: Literal[
        "storymodel.interview-structural-readings/v1", "storymodel.interview-structural-readings/v2"
    ] = "storymodel.interview-structural-readings/v1"
    detail_account_sha256: Digest
    origin: Name
    readings: dict[Name, Reading]

    @model_validator(mode="after")
    def check_vocabulary(self) -> Self:
        if self.schema_version.endswith("/v1") and any(
            isinstance(r, MentalFact) and r.state == "desire" for r in self.readings.values()
        ):
            raise ValueError("a desire reading requires structural readings v2")
        return self

    @classmethod
    def bind(
        cls, account: SupportedAccount, *, origin: str, readings: dict[str, Reading]
    ) -> "StructuralReadings":
        account = require_text_account(account)
        if readings.keys() != {d.id for d in account.details}:
            raise ValueError("supply one structural reading per admitted detail")
        return cls(
            schema_version="storymodel.interview-structural-readings/v2"
            if any(isinstance(r, MentalFact) and r.state == "desire" for r in readings.values())
            else "storymodel.interview-structural-readings/v1",
            detail_account_sha256=digest(account.model_dump(mode="json")),
            origin=origin,
            readings=readings,
        )


class StructuralEdge(Model):
    """A directed link witnessed by a target detail, retained when measuring weak connectivity."""

    detail: Name
    kind: Literal["temporal", "causal", "elaboration"]
    source: Name
    target: Name
    claim: Name | None


class PerceptualGrains(Model):
    """Distinct perceptual occurrences keyed separately by situation and unit."""

    count: int
    situations: tuple[Name, ...]
    units: tuple[Name, ...]


class MentalUnits(Model):
    """Number and identity of distinct target responses supplying this state kind."""

    count: int
    units: tuple[Name, ...]


class InterviewStructureProfile(Model):
    """The observed target graph and its coverage, with contributor IDs for replay."""

    schema_version: Literal[
        "storymodel.interview-structure-profile/v1", "storymodel.interview-structure-profile/v2"
    ] = "storymodel.interview-structure-profile/v1"
    participant: Name
    interview_sha256: Digest
    detail_account_sha256: Digest
    assessments_sha256: Digest
    readings_sha256: Digest
    origin: Name
    target_mass: float | None
    mass_coverage: Coverage
    target_details: tuple[Name, ...]
    unassessed: dict[Name, Name]
    situation_details: dict[Name, tuple[Name, ...]]
    anchor_details: dict[Name, tuple[Name, ...]]
    edges: tuple[StructuralEdge, ...]
    components: tuple[tuple[Name, ...], ...]
    spatiotemporal_anchoring: int | None
    relational_integration: float | None
    fragmentation: float | None
    perceptual_eligible_grains: int
    perceptual: dict[Modality, PerceptualGrains]
    mental_eligible_units: int
    mental: dict[MentalKind, MentalUnits]

    @model_validator(mode="after")
    def check_vocabulary(self) -> Self:
        if self.schema_version.endswith("/v1") and "desire" in self.mental:
            raise ValueError("a desire measure requires structure profile v2")
        return self


@dataclass
class _References:
    situations: dict[str, Event | State]
    claims: dict[str, Relation | TemporalClaim]

    def subject(self, key: str, detail: Detail) -> Event | State:
        situation = self.situations.get(key)
        if situation is None or situation.side != "recall":
            raise ValueError("structural reading names a foreign recall situation")
        if not contained_in(detail.support, situation.evidence):
            raise ValueError("detail lies outside the cited situation evidence")
        return situation

    def resolve(
        self, detail: Detail, reading: Reading
    ) -> tuple[tuple[str, ...], StructuralEdge | None]:
        if isinstance(reading, RelationFact):
            claim = self.claims.get(reading.claim)
            if claim is None or not contained_in(detail.support, claim.evidence):
                raise ValueError("relation must cite an admitted claim covering this detail")
            if isinstance(claim, TemporalClaim):
                if (
                    claim.status not in ("surface-explicit", "human-adjudicated")
                    or claim.relation == "unclear"
                ):
                    raise ValueError(
                        "temporal link requires a directly stated determinate relation"
                    )
                kind: Literal["temporal", "causal"] = "temporal"
            elif claim.kind == "before":
                kind = "temporal"
            elif claim.kind == "causes":
                kind = "causal"
            else:
                raise ValueError("only causal and temporal graph claims establish profile links")
            if detail.kind != "relation" and not (kind == "temporal" and detail.kind == "temporal"):
                raise ValueError("link requires a matching relational or temporal detail")
            edge = StructuralEdge(
                detail=detail.id,
                kind=kind,
                source=claim.source,
                target=claim.target,
                claim=claim.id,
            )
            return (edge.source, edge.target), edge

        if isinstance(reading, ElaborationFact):
            if detail.kind != "relation" or reading.parent == reading.child:
                raise ValueError("elaboration requires a relational detail and distinct situations")
            parent = self.subject(reading.parent, detail)
            child = self.subject(reading.child, detail)
            if parent.context != child.context:
                raise ValueError("elaboration cannot cross attributed contexts")
            return (parent.id, child.id), StructuralEdge(
                detail=detail.id, kind="elaboration", source=parent.id, target=child.id, claim=None
            )

        if isinstance(reading, SituationFact):
            if reading.kind == "time-anchor" and detail.kind != "temporal":
                raise ValueError("time anchor requires a temporal detail")
            if reading.kind in ("place-anchor", "movement") and detail.kind != "spatial":
                raise ValueError("place or movement anchor requires a spatial detail")
            if detail.kind == "mental":
                raise ValueError("mental-state facts have unit grain")
            return (self.subject(reading.situation, detail).id,), None

        if isinstance(reading, PerceptualFact):
            if detail.kind != "perceptual":
                raise ValueError("modality requires a perceptual detail")
            if reading.situation is not None:
                return (self.subject(reading.situation, detail).id,), None
        elif isinstance(reading, MentalFact) and detail.kind != "mental":
            raise ValueError("mental-state reading requires a mental detail")
        return (), None


def _components(nodes: set[str], edges: list[StructuralEdge]) -> tuple[tuple[str, ...], ...]:
    adjacent: dict[str, set[str]] = defaultdict(set)
    for edge in edges:
        adjacent[edge.source].add(edge.target)
        adjacent[edge.target].add(edge.source)
    seen: set[str] = set()
    components = []
    for root in sorted(nodes):
        if root in seen:
            continue
        stack = [root]
        seen.add(root)
        group = []
        while stack:
            member = stack.pop()
            group.append(member)
            for neighbor in adjacent[member]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)
        components.append(tuple(sorted(group)))
    return tuple(components)


def profile_interview_structure(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    detail_account: SupportedAccount,
    assessments: InterviewAssessments,
    structure: StructuralReadings,
    *,
    boundary: Boundary = "turn",
) -> InterviewStructureProfile:
    """Measure the graph induced by individual details meeting target membership."""
    prepared, account, data, _ = _bind_units(
        protocol, raw, participant, detail_account, assessments, boundary
    )
    coded = _validate_instance(StructuralReadings, structure)
    if coded.detail_account_sha256 != data.detail_account_sha256:
        raise ValueError("structural readings refer to a different detail account")
    placements = {a.detail: a for a in data.assessments}
    if coded.readings.keys() != placements.keys():
        raise ValueError("supply one structural reading per admitted detail")
    refs = _References(
        {s.id: s for s in account._situations()}, {r.id: r for r in account.relations}
    )
    if isinstance(account, RichAccount):
        refs.claims.update({c.id: c for c in account.temporal_relations})
    mass_parts = []
    missing_counts: dict[str, int] = defaultdict(int)
    target_units = set()
    targets = []
    missing = {}
    nodes: dict[str, list[str]] = defaultdict(list)
    anchors: dict[str, list[str]] = defaultdict(list)
    edges = []
    senses: dict[Modality, tuple[set[str], set[str]]] = {}
    mental: dict[MentalKind, set[str]] = defaultdict(set)
    for detail in account.details:
        reading = coded.readings[detail.id]
        situations, edge = refs.resolve(detail, reading)
        if situations and detail.event is not None and detail.event not in situations:
            raise ValueError("structural situation disagrees with the detail's bound event")
        placement = placements[detail.id]
        share = _address_shares(placement, data.episodes).get("target", Fraction(0))
        if placement.count_mass is not None:
            mass_parts.append(_as_float(Fraction(placement.count_mass) * share))
        elif placement.count_missing_reason is not None:
            missing_counts[placement.count_missing_reason] += 1
        if share < _HALF:
            continue
        target_units.add(detail.unit)
        targets.append(detail.id)
        if isinstance(reading, Unassessed):
            missing[detail.id] = reading.reason
        for key in situations:
            nodes[key].append(detail.id)
        if edge is not None:
            edges.append(edge)
        if isinstance(reading, SituationFact) and reading.kind != "situation":
            anchors[reading.situation].append(detail.id)
        if isinstance(reading, PerceptualFact):
            sense_nodes, sense_units = senses.setdefault(reading.modality, (set(), set()))
            if reading.situation is None:
                sense_units.add(detail.unit)
            else:
                sense_nodes.add(reading.situation)
        if isinstance(reading, MentalFact):
            mental[reading.state].add(detail.unit)
    components = _components(set(nodes), edges)
    related = {n for e in edges for n in (e.source, e.target)}
    return InterviewStructureProfile(
        schema_version="storymodel.interview-structure-profile/v2"
        if coded.schema_version.endswith("/v2")
        else "storymodel.interview-structure-profile/v1",
        participant=prepared.participant,
        interview_sha256=data.interview_sha256,
        detail_account_sha256=data.detail_account_sha256,
        assessments_sha256=digest(data.model_dump(mode="json")),
        readings_sha256=digest(coded.model_dump(mode="json")),
        origin=coded.origin,
        target_mass=_sum(mass_parts, label="target mass") if mass_parts else None,
        mass_coverage=Coverage(
            eligible=len(placements),
            observed=len(mass_parts),
            missing_by_reason=dict(missing_counts),
        ),
        target_details=tuple(targets),
        unassessed=missing,
        situation_details={s: tuple(ds) for s, ds in nodes.items()},
        anchor_details={s: tuple(ds) for s, ds in anchors.items()},
        edges=tuple(edges),
        components=components,
        spatiotemporal_anchoring=len(anchors) or None,
        relational_integration=len(related) / len(nodes) if nodes else None,
        fragmentation=(len(nodes) - max(map(len, components))) / len(nodes) if nodes else None,
        perceptual_eligible_grains=len({s for ns, _ in senses.values() for s in ns})
        + len({u for _, us in senses.values() for u in us}),
        perceptual={
            m: PerceptualGrains(
                count=len(ns) + len(us), situations=tuple(sorted(ns)), units=tuple(sorted(us))
            )
            for m, (ns, us) in senses.items()
        },
        mental_eligible_units=len(target_units),
        mental={m: MentalUnits(count=len(us), units=tuple(sorted(us))) for m, us in mental.items()},
    )


def verify_interview_structure(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    detail_account: SupportedAccount,
    assessments: InterviewAssessments,
    structure: StructuralReadings,
    result: InterviewStructureProfile | bytes | str,
    *,
    boundary: Boundary = "turn",
) -> InterviewStructureProfile:
    """Recompute all graph memberships and measurements against the original evidence."""
    saved = (
        _validate_instance(InterviewStructureProfile, result).model_dump(mode="json")
        if isinstance(result, InterviewStructureProfile)
        else strict_json(result)
    )
    expected = profile_interview_structure(
        protocol, raw, participant, detail_account, assessments, structure, boundary=boundary
    )
    if canonical(saved) != canonical(expected.model_dump(mode="json")):
        raise ValueError("saved interview structure differs from replay")
    return expected
