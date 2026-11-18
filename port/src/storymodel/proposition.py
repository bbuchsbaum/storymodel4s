"""Checked, partial proposition charts and their structural comparison.

This module deliberately models only the portable proposition boundary.  It has
no account, provider, or occurrence-evidence dependency.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from functools import reduce
from itertools import permutations, product
from operator import add
from typing import Annotated, Final, Literal

from pydantic import Field, ValidationInfo, field_validator, model_validator

from ._base import Model, Name


class ConceptKind(StrEnum):
    PREDICATE = "predicate"
    ENTITY = "entity"
    PROPERTY = "property"
    QUANTITY = "quantity"
    NAME = "name"
    SPECIAL = "special"
    UNKNOWN = "unknown"


class Polarity(StrEnum):
    POSITIVE = "positive"
    NEGATIVE = "negative"
    UNKNOWN = "unknown"


class EmbeddingKind(StrEnum):
    SPEECH = "speech"
    BELIEF = "belief"
    DESIRE = "desire"
    INTENTION = "intention"
    HYPOTHETICAL = "hypothetical"
    COUNTERFACTUAL = "counterfactual"
    MEMORY = "memory"
    IMAGINATION = "imagination"
    UNKNOWN = "unknown"


class ParticipantRole(StrEnum):
    AGENT = "agent"
    PATIENT = "patient"
    THEME = "theme"
    EXPERIENCER = "experiencer"
    STIMULUS = "stimulus"
    INSTRUMENT = "instrument"
    BENEFICIARY = "beneficiary"
    SOURCE = "source"
    DESTINATION = "destination"
    LOCATION = "location"
    TIME = "time"
    MANNER = "manner"
    CAUSE = "cause"
    RESULT = "result"


class FrameRef(Model):
    namespace: str
    id: str

    @model_validator(mode="after")
    def check(self) -> FrameRef:
        if not self.namespace or not self.id:
            raise ValueError("frame namespace and id must be nonempty")
        return self


class Concept(Model):
    lemma: str
    kind: ConceptKind
    gloss: str | None = None
    frame: FrameRef | None = None

    @model_validator(mode="after")
    def check(self) -> Concept:
        if not self.lemma or any(char.isspace() for char in self.lemma):
            raise ValueError("concept lemma must be nonempty and whitespace-free")
        return self

    @property
    def is_unknown(self) -> bool:
        return self.kind is ConceptKind.UNKNOWN


class SourceRole(Model):
    """Source spelling; numbered, named, operand, and extension namespaces stay distinct."""

    tag: Literal["numbered", "named", "operand", "extension"]
    value: int | str
    namespace: str | None = None

    @model_validator(mode="after")
    def check(self) -> SourceRole:
        if self.tag not in {"numbered", "named", "operand", "extension"}:
            raise ValueError("unknown source-role form")
        if self.tag == "numbered" and (not isinstance(self.value, int) or not 0 <= self.value <= 9):
            raise ValueError("ARG index outside 0..9")
        if self.tag == "operand" and (not isinstance(self.value, int) or self.value < 1):
            raise ValueError("operand must be >= 1")
        if self.tag in {"named", "extension"} and not isinstance(self.value, str):
            raise ValueError("named role value must be text")
        if self.tag != "extension" and self.namespace is not None:
            raise ValueError("only extension roles may carry a namespace")
        if self.tag == "extension" and (
            not self.namespace or any(c.isspace() for c in self.namespace)
        ):
            raise ValueError("extension namespace must be nonempty and whitespace-free")
        if problem := _role_problem(self):
            raise ValueError(problem)
        return self

    @classmethod
    def numbered(cls, index: int) -> SourceRole:
        return cls(tag="numbered", value=index)

    @classmethod
    def named(cls, name: str) -> SourceRole:
        return cls(tag="named", value=name)

    @classmethod
    def operand(cls, index: int) -> SourceRole:
        return cls(tag="operand", value=index)

    @classmethod
    def extension(cls, namespace: str, name: str) -> SourceRole:
        return cls(tag="extension", value=name, namespace=namespace)


class CustomParticipantRole(Model):
    """A normalized role in an explicitly named ontology."""

    namespace: Name
    label: Name


class RoleAssignment(Model):
    source: SourceRole
    normalized: ParticipantRole | CustomParticipantRole | None = None

    @property
    def normalized_key(self) -> str | tuple[str, str] | None:
        if isinstance(self.normalized, CustomParticipantRole):
            return (self.normalized.namespace, self.normalized.label)
        return self.normalized.value if self.normalized else None


class LiteralValue(Model):
    tag: Literal["text", "symbol", "number"]
    value: str | Decimal

    @classmethod
    def text(cls, value: str) -> LiteralValue:
        return cls(tag="text", value=value)

    @classmethod
    def number(cls, value: Decimal) -> LiteralValue:
        if not isinstance(value, Decimal):
            raise TypeError("numeric literals require Decimal, never float or int")
        return cls(tag="number", value=value)

    @classmethod
    def symbol(cls, value: str) -> LiteralValue:
        return cls(tag="symbol", value=value)

    @field_validator("value", mode="before", json_schema_input_type=str)
    @classmethod
    def parse_json_decimal(cls, value: object, info: ValidationInfo) -> object:
        if info.data.get("tag") == "number" and info.mode == "json":
            if not isinstance(value, str):
                raise ValueError("numeric literals must use exact decimal strings in JSON")
            try:
                return Decimal(value)
            except InvalidOperation as error:
                raise ValueError("numeric literal JSON must be a finite decimal string") from error
        return value

    @model_validator(mode="after")
    def check(self) -> LiteralValue:
        if self.tag not in {"text", "number", "symbol"}:
            raise ValueError("literal tag must be text, number, or symbol")
        if self.tag == "number":
            if not isinstance(self.value, Decimal) or not self.value.is_finite():
                raise ValueError("numeric literals require finite Decimal")
        elif not isinstance(self.value, str):
            raise ValueError("text and symbol literals require str")
        return self


class NodeTarget(Model):
    id: str


class LiteralTarget(Model):
    value: LiteralValue


class UnknownTarget(Model):
    pass


UNKNOWN_TARGET: Final = UnknownTarget()
type RelationTarget = NodeTarget | LiteralTarget | UnknownTarget


def _id_order(value: str) -> bytes:
    return value.encode("utf-16-be", "surrogatepass")


class PropositionRelation(Model):
    from_id: str
    role: RoleAssignment
    to: RelationTarget


class EmbeddedProposition(Model):
    container: str
    kind: EmbeddingKind
    content: str


def _role_problem(role: SourceRole) -> str | None:
    if role.tag == "numbered":
        return (
            None
            if isinstance(role.value, int) and 0 <= role.value <= 9
            else "ARG index outside 0..9"
        )
    if role.tag == "operand":
        return None if isinstance(role.value, int) and role.value >= 1 else "operand must be >= 1"
    if role.tag not in {"named", "extension"} or not isinstance(role.value, str):
        return "unknown source-role form"
    name = role.value
    if not name:
        return "empty role name"
    if name.startswith(":") or any(char.isspace() or char in "|<>" for char in name):
        return "role name must be bare and contain no reserved separators"
    if name.lower().startswith("arg") and name[3:].isdigit():
        return "numbered roles must use SourceRole.numbered"
    if role.tag == "extension" and (not role.namespace or any(c.isspace() for c in role.namespace)):
        return "extension namespace must be nonempty and whitespace-free"
    return None


class PropositionChart(Model):
    """A validated, intentionally partial local proposition chart."""

    focus: str | None
    concepts: dict[str, Concept]
    relations: tuple[PropositionRelation, ...] = ()
    polarity: dict[str, Polarity] = {}
    embedded: tuple[EmbeddedProposition, ...] = ()

    @model_validator(mode="after")
    def check(self) -> PropositionChart:
        concepts = self.concepts
        polarity = self.polarity
        if any(not id_ or any(character.isspace() for character in id_) for id_ in concepts):
            raise ValueError("concept ids must be nonempty and whitespace-free")
        if self.focus is not None and self.focus not in concepts:
            raise ValueError("focus is not a concept")
        if len(set(self.relations)) != len(self.relations):
            raise ValueError("duplicate relation")
        if len(set(self.embedded)) != len(self.embedded):
            raise ValueError("duplicate embedding")
        for index, relation in enumerate(self.relations):
            if relation.from_id not in concepts:
                raise ValueError(f"relation {index} has dangling source")
            if isinstance(relation.to, NodeTarget) and relation.to.id not in concepts:
                raise ValueError(f"relation {index} has dangling target")
            if problem := _role_problem(relation.role.source):
                raise ValueError(f"relation {index}: {problem}")
            if (
                relation.role.source.tag == "numbered"
                and concepts[relation.from_id].frame is None
                and relation.role.normalized is not None
            ):
                raise ValueError(f"relation {index}: numbered role normalization needs a frame")
        if any(id_ not in concepts for id_ in polarity):
            raise ValueError("polarity references a non-concept")
        for index, embedding in enumerate(self.embedded):
            if embedding.container not in concepts or embedding.content not in concepts:
                raise ValueError(f"embedding {index} references a non-concept")
            if embedding.container == embedding.content:
                raise ValueError(f"embedding {index} embeds itself")
        return self

    def polarity_of(self, id_: str) -> Polarity:
        return self.polarity.get(id_, Polarity.UNKNOWN)

    def relations_from(self, id_: str) -> tuple[PropositionRelation, ...]:
        return tuple(relation for relation in self.relations if relation.from_id == id_)

    def embedding_kinds(self, id_: str) -> frozenset[EmbeddingKind]:
        return frozenset(item.kind for item in self.embedded if item.content == id_)

    def heads(self) -> tuple[str, ...]:
        predicates = tuple(
            id_ for id_, concept in self.concepts.items() if concept.kind is ConceptKind.PREDICATE
        )
        if predicates:
            return tuple(sorted(predicates, key=_id_order))
        known = tuple(
            sorted(
                (id_ for id_, concept in self.concepts.items() if not concept.is_unknown),
                key=_id_order,
            )
        )
        return known or tuple(sorted(self.concepts, key=_id_order))


type _UnitScore = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
type ChartGate = Literal["role-reversal", "polarity-conflict", "embedding-conflict"]


class CompatibilityReport(Model):
    """Graded structural agreement and the distinct gate combinations supported by best readings."""

    concept_match: _UnitScore
    argument_match: _UnitScore
    partiality_penalty: _UnitScore
    matched_predicates: tuple[tuple[str, str], ...]
    gate_readings: Annotated[tuple[tuple[ChartGate, ...], ...], Field(min_length=1)]

    @property
    def structural_score(self) -> float:
        return max(
            0.0,
            min(
                1.0,
                0.45 * self.concept_match
                + 0.4 * self.argument_match
                + 0.15 * (1.0 - self.partiality_penalty),
            ),
        )

    @property
    def role_reversal(self) -> bool:
        return all("role-reversal" in reading for reading in self.gate_readings)

    @property
    def polarity_conflict(self) -> bool:
        return all("polarity-conflict" in reading for reading in self.gate_readings)

    @property
    def embedding_conflict(self) -> bool:
        return all("embedding-conflict" in reading for reading in self.gate_readings)

    @property
    def gated(self) -> bool:
        return all(reading for reading in self.gate_readings)


type Gate = frozenset[ChartGate]


def _concept_score(left: Concept, right: Concept) -> float:
    if left.is_unknown and right.is_unknown:
        return 1.0
    if left.is_unknown or right.is_unknown:
        return 0.0
    if left.frame is not None and right.frame is not None:
        if left.frame == right.frame:
            return 1.0
        return 0.6 if left.lemma == right.lemma else 0.0
    if left.lemma == right.lemma:
        return 1.0
    return 0.8 if left.gloss is not None and left.gloss == right.gloss else 0.0


def _target_score(
    left: PropositionChart, a: RelationTarget, right: PropositionChart, b: RelationTarget
) -> float:
    if isinstance(a, NodeTarget) and isinstance(b, NodeTarget):
        return _concept_score(left.concepts[a.id], right.concepts[b.id])
    if isinstance(a, LiteralTarget) and isinstance(b, LiteralTarget):
        return float(a.value == b.value)
    return float(isinstance(a, UnknownTarget) and isinstance(b, UnknownTarget))


def _unknown_target(chart: PropositionChart, target: RelationTarget) -> bool:
    return isinstance(target, UnknownTarget) or (
        isinstance(target, NodeTarget) and chart.concepts[target.id].is_unknown
    )


def _max_assignment(weights: list[list[int]]) -> int:
    """Exact rectangular maximum assignment, orienting the smaller side as rows."""
    rows, cols = len(weights), len(weights[0]) if weights else 0
    if not rows or not cols:
        return 0
    if rows > cols:
        weights = [[weights[row][column] for row in range(rows)] for column in range(cols)]
        rows, cols = cols, rows

    def weight(i: int, j: int) -> int:
        return weights[i][j]

    u, v, matching, way = [0] * (rows + 1), [0] * (cols + 1), [0] * (cols + 1), [0] * (cols + 1)
    for i in range(1, rows + 1):
        matching[0], column = i, 0
        minimum, used = [10**18] * (cols + 1), [False] * (cols + 1)
        while matching[column] != 0:
            used[column] = True
            row, delta, next_column = matching[column], 10**18, 0
            for candidate in range(1, cols + 1):
                if not used[candidate]:
                    reduced = -weight(row - 1, candidate - 1) - u[row] - v[candidate]
                    if reduced < minimum[candidate]:
                        minimum[candidate], way[candidate] = reduced, column
                    if minimum[candidate] < delta:
                        delta, next_column = minimum[candidate], candidate
            for candidate in range(cols + 1):
                if used[candidate]:
                    u[matching[candidate]] += delta
                    v[candidate] -= delta
                else:
                    minimum[candidate] -= delta
            column = next_column
        while column:
            previous = way[column]
            matching[column] = matching[previous]
            column = previous
    return sum(
        weight(matching[column] - 1, column - 1)
        for column in range(1, cols + 1)
        if matching[column]
    )


def _equivalent(a: PropositionRelation, b: PropositionRelation) -> bool:
    return a.role.source == b.role.source or (
        a.role.normalized is not None and a.role.normalized == b.role.normalized
    )


class _Pair(Model):
    concept10: int
    argument10: int
    argument_sum: float
    argument_total: int
    unknown_mismatch: int
    gates: Gate

    @property
    def gate_count(self) -> int:
        return len(self.gates)


def _pair_eval(
    a: PropositionChart, left: str, b: PropositionChart, right: str, *, order_free: bool
) -> _Pair:
    relations_a = a.relations_from(left)
    relations_b = b.relations_from(right)

    def scores(x: PropositionRelation, y: PropositionRelation) -> int:
        return int(round(_target_score(a, x.to, b, y.to) * 10))

    if order_free:
        size = min(len(relations_a), len(relations_b))
        k1, k2 = size + 1, (size + 1) * (size + 1)
        weights = [
            [
                scores(x, y) * k2 + k1 - int(_unknown_target(a, x.to) != _unknown_target(b, y.to))
                if _equivalent(x, y)
                else 0
                for y in relations_b
            ]
            for x in relations_a
        ]
        total = _max_assignment(weights)
        argument10, coverage = divmod(total, k2)
        argument_sum = argument10 / 10.0
        matched_count = (coverage + k1 - 1) // k1
        mismatch = matched_count * k1 - coverage
    else:
        used: set[int] = set()
        argument10 = 0
        argument_sum = 0.0
        mismatch = 0
        for x in relations_a:
            choices = [
                (scores(x, y), -index, index, y)
                for index, y in enumerate(relations_b)
                if index not in used and _equivalent(x, y)
            ]
            if choices:
                _, _, index, y = max(choices)
                used.add(index)
                argument10 += scores(x, y)
                # Historical Scala adds binary64 target scores in relation storage order.
                argument_sum += _target_score(a, x.to, b, y.to)
                mismatch += int(_unknown_target(a, x.to) != _unknown_target(b, y.to))
    reversal = False
    for x1 in relations_a:
        for x2 in relations_a:
            if x1.role.source == x2.role.source:
                continue
            pairs = [
                (y1, y2)
                for y1 in relations_b
                if _equivalent(x1, y1)
                for y2 in relations_b
                if _equivalent(x2, y2) and y1 != y2
            ]
            if pairs:
                straight = max(scores(x1, y1) + scores(x2, y2) for y1, y2 in pairs)
                crossed = max(scores(x1, y2) + scores(x2, y1) for y1, y2 in pairs)
                distinct = _target_score(a, x1.to, a, x2.to) < 1.0
                reversal = reversal or (distinct and crossed >= 20 and straight < crossed)
    gates: set[ChartGate] = set()
    if reversal:
        gates.add("role-reversal")
    if {a.polarity_of(left), b.polarity_of(right)} == {Polarity.POSITIVE, Polarity.NEGATIVE}:
        gates.add("polarity-conflict")
    embeddings_a, embeddings_b = a.embedding_kinds(left), b.embedding_kinds(right)
    if bool(embeddings_a) != bool(embeddings_b) or (
        embeddings_a
        and embeddings_b
        and EmbeddingKind.UNKNOWN not in embeddings_a
        and EmbeddingKind.UNKNOWN not in embeddings_b
        and not embeddings_a.intersection(embeddings_b)
    ):
        gates.add("embedding-conflict")
    return _Pair(
        concept10=int(round(_concept_score(a.concepts[left], b.concepts[right]) * 10)),
        argument10=argument10,
        argument_sum=argument_sum,
        argument_total=len(relations_a),
        unknown_mismatch=mismatch,
        gates=frozenset(gates),
    )


class _Directional(Model):
    concept: float
    argument: float
    partiality: float
    readings: frozenset[Gate]
    matched: tuple[tuple[str, str], ...]


def _directional(a: PropositionChart, b: PropositionChart, *, order_free: bool) -> _Directional:
    heads_a, heads_b = a.heads(), b.heads()
    if not heads_a or not heads_b:
        return _Directional(
            concept=0.0, argument=0.0, partiality=0.0, readings=frozenset({frozenset()}), matched=()
        )
    chosen: list[tuple[str, list[tuple[str, _Pair]]]] = []
    for left in heads_a:
        candidates = [
            (right, _pair_eval(a, left, b, right, order_free=order_free)) for right in heads_b
        ]
        if order_free:

            def key(item: tuple[str, _Pair]) -> tuple[int, int, int, int]:
                return (
                    item[1].concept10,
                    item[1].argument10,
                    -item[1].gate_count,
                    -item[1].unknown_mismatch,
                )

            best_key = max(map(key, candidates))
            chosen.append((left, [item for item in candidates if key(item) == best_key]))
        else:
            chosen.append(
                (
                    left,
                    [
                        max(
                            candidates,
                            key=lambda item: (
                                item[1].concept10,
                                item[1].argument_sum / max(1, item[1].argument_total),
                                -item[1].gate_count,
                                _id_order(item[0]),
                            ),
                        )
                    ],
                )
            )
    concept = (
        sum(items[0][1].concept10 for _, items in chosen) / 10
        if order_free
        else reduce(add, (items[0][1].concept10 / 10 for _, items in chosen), 0.0)
    ) / len(heads_a)
    matched = [(left, items) for left, items in chosen if items[0][1].concept10 > 0]
    argument_total = sum(items[0][1].argument_total for _, items in matched)
    argument10 = sum(items[0][1].argument10 for _, items in matched)
    argument_sum = reduce(add, (items[0][1].argument_sum for _, items in matched), 0.0)
    mismatch = sum(items[0][1].unknown_mismatch for _, items in matched)
    readings: set[Gate] = {frozenset()}
    for _, items in matched:
        readings = {existing | item.gates for existing in readings for _, item in items}
    return _Directional(
        concept=concept,
        argument=concept
        if argument_total == 0
        else (argument10 / 10 if order_free else argument_sum) / argument_total,
        partiality=0.0 if argument_total == 0 else mismatch / argument_total,
        readings=frozenset(readings),
        matched=tuple(
            sorted(
                ((left, right) for left, items in matched for right, _ in items),
                key=lambda pair: (_id_order(pair[0]), _id_order(pair[1])),
            )
        ),
    )


def compare_charts(
    a: PropositionChart, b: PropositionChart, *, order_free: bool = False
) -> CompatibilityReport:
    """Compare checked charts; ``order_free`` keeps every equally optimal gate reading."""

    if type(order_free) is not bool:
        raise ValueError("order_free must be a boolean")
    a, b = PropositionChart.model_validate(a), PropositionChart.model_validate(b)
    ab, ba = _directional(a, b, order_free=order_free), _directional(b, a, order_free=order_free)
    readings = tuple(
        sorted({tuple(sorted(left | right)) for left, right in product(ab.readings, ba.readings)})
    )
    return CompatibilityReport(
        concept_match=(ab.concept + ba.concept) / 2,
        argument_match=(ab.argument + ba.argument) / 2,
        partiality_penalty=(ab.partiality + ba.partiality) / 2,
        matched_predicates=ab.matched,
        gate_readings=readings,
    )


def _role_key(role: SourceRole) -> tuple[str, int | str, str | None]:
    return (role.tag, role.value, role.namespace)


def _literal_key(value: LiteralValue) -> tuple[str, str]:
    if value.tag == "number":
        assert isinstance(value.value, Decimal)
        sign, digits, exponent = value.value.as_tuple()
        assert isinstance(exponent, int)
        while len(digits) > 1 and digits[-1] == 0:
            digits = digits[:-1]
            exponent += 1
        if not any(digits):
            return ("number", "0")
        return ("number", f"{sign}:{''.join(map(str, digits))}:{exponent}")
    assert isinstance(value.value, str)
    return (value.tag, value.value)


def chart_content_key(chart: PropositionChart) -> str:
    """Return an exact coordinate-free key, refusing excessive unresolved symmetry.

    Focus and storage order are deliberately excluded.  The bounded final
    individualization is an identity key, never comparison tie-breaking.
    """

    chart = PropositionChart.model_validate(chart)
    ids = tuple(chart.concepts)
    initial: dict[str, tuple[object, ...]] = {
        id_: (
            chart.concepts[id_].kind.value,
            chart.concepts[id_].lemma,
            chart.concepts[id_].gloss,
            None
            if chart.concepts[id_].frame is None
            else (
                chart.concepts[id_].frame.namespace,  # type: ignore[union-attr]
                chart.concepts[id_].frame.id,  # type: ignore[union-attr]
            ),
            chart.polarity_of(id_).value,
            tuple(sorted(kind.value for kind in chart.embedding_kinds(id_))),
        )
        for id_ in ids
    }

    def ranks(values: Mapping[str, object]) -> dict[str, int]:
        unique = {repr(value) for value in values.values()}
        ordered = {value: index for index, value in enumerate(sorted(unique))}
        return {id_: ordered[repr(value)] for id_, value in values.items()}

    labels = ranks(initial)
    for _ in ids:
        refined: dict[str, object] = {}
        for id_ in ids:
            outgoing = []
            incoming = []
            for relation in chart.relations:
                target = relation.to
                if relation.from_id == id_:
                    target_key: object = (
                        labels[target.id]
                        if isinstance(target, NodeTarget)
                        else (
                            ("literal", _literal_key(target.value))
                            if isinstance(target, LiteralTarget)
                            else ("unknown",)
                        )
                    )
                    outgoing.append(
                        (
                            _role_key(relation.role.source),
                            relation.role.normalized_key,
                            target_key,
                        )
                    )
                if isinstance(target, NodeTarget) and target.id == id_:
                    incoming.append(
                        (
                            labels[relation.from_id],
                            _role_key(relation.role.source),
                            relation.role.normalized_key,
                        )
                    )
            refined[id_] = (
                labels[id_],
                tuple(sorted(outgoing, key=repr)),
                tuple(sorted(incoming, key=repr)),
            )
        next_labels = ranks(refined)
        if len(set(next_labels.values())) == len(set(labels.values())):
            break
        labels = next_labels
    groups: dict[int, list[str]] = {}
    for id_, label in labels.items():
        groups.setdefault(label, []).append(id_)
    group_options: list[tuple[tuple[str, ...], ...]] = []
    for _, group in sorted(groups.items()):
        # Identical leaves have no observable permutation, including many same-named fillers
        # attached to identical external roles: their sorted parent relation lists are unchanged.
        incident = [
            relation
            for relation in chart.relations
            if relation.from_id in group
            or (isinstance(relation.to, NodeTarget) and relation.to.id in group)
        ]
        star = (
            len(group) > 1
            and incident
            and all(
                isinstance(relation.to, NodeTarget) and relation.to.id in group
                for relation in incident
            )
            and len(
                {
                    (relation.from_id, _role_key(relation.role.source), relation.role.normalized)
                    for relation in incident
                }
            )
            == 1
        )
        if star or not incident:
            group_options.append((tuple(sorted(group)),))
        else:
            if len(group) >= 7:  # 7! exceeds the search budget.
                raise ValueError("chart content key refuses unresolved symmetry beyond 4096 leaves")
            group_options.append(tuple(permutations(group)))
    leaves = 1
    for alternatives in group_options:
        leaves *= len(alternatives)
    if leaves > 4096:
        raise ValueError("chart content key refuses unresolved symmetry beyond 4096 leaves")

    def rendered(order: tuple[str, ...]) -> str:
        index = {id_: position for position, id_ in enumerate(order)}
        nodes = []
        for id_ in order:
            concept = chart.concepts[id_]
            frame = None
            if concept.frame is not None:
                frame = [concept.frame.namespace, concept.frame.id]
            relations = []
            for relation in chart.relations_from(id_):
                target = relation.to
                target_value: object
                if isinstance(target, NodeTarget):
                    target_value = ["node", index[target.id]]
                elif isinstance(target, LiteralTarget):
                    target_value = ["literal", *_literal_key(target.value)]
                else:
                    target_value = ["unknown"]
                relations.append(
                    [
                        list(_role_key(relation.role.source)),
                        relation.role.normalized_key,
                        target_value,
                    ]
                )
            nodes.append(
                [
                    concept.kind.value,
                    concept.lemma,
                    concept.gloss,
                    frame,
                    chart.polarity_of(id_).value,
                    sorted(kind.value for kind in chart.embedding_kinds(id_)),
                    sorted(relations, key=repr),
                ]
            )
        return json.dumps(nodes, separators=(",", ":"), ensure_ascii=False)

    return min(
        rendered(tuple(id_ for group in choices for id_ in group))
        for choices in product(*group_options)
    )
