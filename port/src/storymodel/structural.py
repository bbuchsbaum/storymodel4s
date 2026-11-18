"""Sparse, directed Weisfeiler--Lehman structural chart profiles.

This is the portable counterpart of ``embed-grakern``.  It reifies every
relation before refinement so labels, direction, and parallel relation
multiplicity remain observable without constructing a Gram matrix.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from pydantic import Field

from ._base import Model
from .proposition import (
    ConceptKind,
    LiteralTarget,
    NodeTarget,
    PropositionChart,
    RoleAssignment,
    UnknownTarget,
    _literal_key,
)
from .serialization import digest

_SCHEME = "storymodel.structural-wl/v1"
_HASH_VERSION = "typed-sha256/v1"


def _role_key(role: RoleAssignment) -> object:
    # Kept local and explicitly tagged: source role namespaces and normalized-role
    # namespaces are semantic structure, not display strings.
    source = role.source
    normalized = role.normalized
    if normalized is None:
        normal: object = ["none"]
    elif isinstance(normalized, str):
        normal = ["participant", normalized]
    else:
        normal = ["custom", normalized.namespace, normalized.label]
    return ["role", [source.tag, source.value, source.namespace], normal]


def _concept_key(chart: PropositionChart, concept_id: str) -> object:
    concept = chart.concepts[concept_id]
    head: object
    if concept.frame is None:
        head = ["lemma", concept.lemma]
    else:
        head = ["frame", concept.frame.namespace, concept.frame.id]
    polarity = chart.polarity_of(concept_id).value if concept.kind is ConceptKind.PREDICATE else "-"
    return ["concept", head, concept.kind.value, polarity]


def _reify(chart: PropositionChart) -> tuple[tuple[object, ...], tuple[tuple[int, int, str], ...]]:
    """Return typed vertex keys and directed labelled arcs, independent of chart IDs."""
    checked = PropositionChart.model_validate(chart)
    vertices: list[object] = []
    index: dict[str, int] = {}
    for concept_id in checked.concepts:
        index[concept_id] = len(vertices)
        vertices.append(_concept_key(checked, concept_id))

    arcs: list[tuple[int, int, str]] = []
    # Enumeration order has no semantic effect: WL consumes incidence multisets.
    for relation in checked.relations:
        relation_vertex = len(vertices)
        vertices.append(["relation", _role_key(relation.role)])
        arcs.append((index[relation.from_id], relation_vertex, "src"))
        target = relation.to
        if isinstance(target, NodeTarget):
            target_vertex = index[target.id]
        elif isinstance(target, LiteralTarget):
            target_vertex = len(vertices)
            literal_tag, literal_value = _literal_key(target.value)
            vertices.append(["literal", literal_tag, literal_value])
        else:
            assert isinstance(target, UnknownTarget)
            target_vertex = len(vertices)
            vertices.append(["unknown"])
        arcs.append((relation_vertex, target_vertex, "tgt"))
    for embedding in checked.embedded:
        embedding_vertex = len(vertices)
        vertices.append(["embedding", embedding.kind.value])
        arcs.append((index[embedding.container], embedding_vertex, "src"))
        arcs.append((embedding_vertex, index[embedding.content], "tgt"))
    return tuple(vertices), tuple(arcs)


@dataclass(frozen=True, slots=True)
class StructuralProfile:
    """Reusable immutable sparse WL features for one fully supplied chart."""

    rounds: int
    counts: Mapping[str, int]
    fingerprint: str = field(init=False)
    _diagonal: int = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if type(self.rounds) is not int or self.rounds < 0:
            raise ValueError("structural profiles require nonnegative integer rounds")
        counts = dict(self.counts)
        if any(
            not isinstance(colour, str)
            or len(colour) != 64
            or any(c not in "0123456789abcdef" for c in colour)
            or type(n) is not int
            or n <= 0
            for colour, n in counts.items()
        ):
            raise ValueError("structural profiles require positive counts of SHA-256 colours")
        object.__setattr__(self, "counts", MappingProxyType(counts))
        object.__setattr__(self, "_diagonal", sum(n * n + n for n in counts.values()))
        object.__setattr__(
            self,
            "fingerprint",
            digest([_SCHEME, _HASH_VERSION, self.rounds, sorted(counts.items())]),
        )

    @property
    def empty(self) -> bool:
        """Whether the original chart has zero reified vertices."""
        return not self.counts

    def distance(self, other: StructuralProfile) -> float | None:
        """Scala's normalized distance, or None for incompatible refinement depths."""
        if self.rounds != other.rounds:
            return None
        if not self._diagonal or not other._diagonal:
            return 1.0
        small, large = self.counts, other.counts
        if len(small) > len(large):
            small, large = large, small
        cross = 0
        for colour, left in small.items():
            right = large.get(colour, 0)
            cross += left * right + min(left, right)
        # The integer ratio is bounded even when the counts exceed binary64 range.
        similarity = math.sqrt((cross * cross) / (self._diagonal * other._diagonal))
        distance = 1.0 - similarity
        return 0.0 if abs(distance) < 1e-9 else distance


class StructuralProgram(Model):
    """The checked, versioned structural WL program; rounds are never negative."""

    scheme: Literal["storymodel.structural-wl/v1"] = "storymodel.structural-wl/v1"
    rounds: int = Field(default=2, ge=0)

    def features(self, chart: PropositionChart) -> StructuralProfile:
        """Reify and refine one chart using only sparse adjacency and color counts."""
        rounds = StructuralProgram.model_validate(self).rounds
        vertices, arcs = _reify(chart)
        if not vertices:
            return StructuralProfile(rounds, {})
        outgoing: dict[int, list[tuple[str, int]]] = defaultdict(list)
        incoming: dict[int, list[tuple[str, int]]] = defaultdict(list)
        for source, target, label in arcs:
            outgoing[source].append((label, target))
            incoming[target].append((label, source))

        colours = [digest([_HASH_VERSION, "initial", key]) for key in vertices]
        counts = Counter(colours)
        # OA expands every final color through its parent chain.  Counting every
        # vertex at every level is exactly the threshold-feature construction.
        for round_ in range(1, rounds + 1):
            next_colours: list[str] = []
            for vertex, previous in enumerate(colours):
                neighbourhood = [
                    ("out", label, colours[other]) for label, other in outgoing.get(vertex, ())
                ] + [("in", label, colours[other]) for label, other in incoming.get(vertex, ())]
                neighbourhood.sort()
                next_colours.append(
                    digest([_HASH_VERSION, "refined", round_, previous, neighbourhood])
                )
            colours = next_colours
            counts.update(colours)

        # Subtree uses a dot product of this histogram. Optimal assignment uses
        # its intersection, equivalent to counting shared threshold features.
        return StructuralProfile(rounds, counts)
