"""A deliberately small, checked PENMAN-to-chart acquisition boundary.

Only the PENMAN profile used by the Scala AMR interop is accepted here.  In
particular, this is not a permissive general-purpose AMR reader: unsupported
syntax and graph laws raise ``ValueError`` rather than being repaired or
silently discarded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from unicodedata import category

from .proposition import (
    Concept,
    ConceptKind,
    CustomParticipantRole,
    EmbeddedProposition,
    EmbeddingKind,
    FrameRef,
    LiteralTarget,
    LiteralValue,
    NodeTarget,
    ParticipantRole,
    Polarity,
    PropositionChart,
    PropositionRelation,
    RoleAssignment,
    SourceRole,
    _literal_key,
)


@dataclass(frozen=True)
class AmrMarker:
    """A source-order PENMAN alignment marker, keyed to checked chart content."""

    target: tuple[str, ...] | PropositionRelation
    prefix: str | None
    indices: tuple[int, ...]


_VARIABLE = re.compile(r"[a-z]{1,3}[0-9]*\Z")
_FRAME = re.compile(r"[a-z]{2,}(?:-[a-z]+)*-[0-9]{2}\Z")
_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\Z")
_ROLE = re.compile(r"[A-Za-z][A-Za-z0-9-]*\Z")
_EXTENSION = re.compile(r"([A-Za-z][A-Za-z0-9_-]*)\.([A-Za-z][A-Za-z0-9_-]*)\Z")
_ARG = re.compile(r"ARG([0-9])\Z")
_OP = re.compile(r"op([1-9][0-9]*)\Z")
_SNT = re.compile(r"snt([1-9][0-9]*)\Z")
_PRIMARY_OF = frozenset({"consist-of", "prep-on-behalf-of", "prep-out-of"})
_SPECIAL = frozenset(
    {"amr-unknown", "amr-choice", "amr-empty", "multi-sentence", "truth-value", "name"}
)
_STANDARD: dict[str, ParticipantRole | tuple[str, str]] = {
    "location": ParticipantRole.LOCATION,
    "time": ParticipantRole.TIME,
    "manner": ParticipantRole.MANNER,
    "cause": ParticipantRole.CAUSE,
    "purpose": ("amr", "purpose"),
    "instrument": ParticipantRole.INSTRUMENT,
    "beneficiary": ParticipantRole.BENEFICIARY,
    "source": ParticipantRole.SOURCE,
    "destination": ParticipantRole.DESTINATION,
}
_EMBEDDINGS: dict[tuple[str, str], EmbeddingKind] = {
    ("say-01", "ARG1"): EmbeddingKind.SPEECH,
    ("tell-01", "ARG1"): EmbeddingKind.SPEECH,
    ("think-01", "ARG1"): EmbeddingKind.BELIEF,
    ("believe-01", "ARG1"): EmbeddingKind.BELIEF,
    ("know-01", "ARG1"): EmbeddingKind.BELIEF,
    ("want-01", "ARG1"): EmbeddingKind.DESIRE,
    ("wish-01", "ARG1"): EmbeddingKind.DESIRE,
    ("hope-01", "ARG1"): EmbeddingKind.DESIRE,
    ("intend-01", "ARG1"): EmbeddingKind.INTENTION,
    ("plan-01", "ARG1"): EmbeddingKind.INTENTION,
    ("try-01", "ARG1"): EmbeddingKind.INTENTION,
    ("possible-01", "ARG1"): EmbeddingKind.HYPOTHETICAL,
    ("likely-01", "ARG1"): EmbeddingKind.HYPOTHETICAL,
    ("remember-01", "ARG1"): EmbeddingKind.MEMORY,
    ("recall-02", "ARG1"): EmbeddingKind.MEMORY,
    ("imagine-01", "ARG1"): EmbeddingKind.IMAGINATION,
    ("dream-01", "ARG1"): EmbeddingKind.IMAGINATION,
}
# Tagged arguments in Scala's StarterLexicon. Untagged and unknown-frame ARGs stay unnormalised.
_STARTER_TAGS: dict[tuple[str, int], ParticipantRole] = {
    ("go-02", 0): ParticipantRole.AGENT,
    ("hear-01", 0): ParticipantRole.AGENT,
    ("hear-01", 1): ParticipantRole.PATIENT,
    ("hide-01", 0): ParticipantRole.AGENT,
    ("hide-01", 1): ParticipantRole.PATIENT,
    ("want-01", 0): ParticipantRole.AGENT,
    ("want-01", 1): ParticipantRole.PATIENT,
    ("sing-01", 0): ParticipantRole.AGENT,
    ("sing-01", 1): ParticipantRole.PATIENT,
    ("see-01", 0): ParticipantRole.AGENT,
    ("see-01", 1): ParticipantRole.PATIENT,
    ("say-01", 0): ParticipantRole.AGENT,
    ("say-01", 1): ParticipantRole.PATIENT,
    ("say-01", 2): ParticipantRole.BENEFICIARY,
    ("think-01", 0): ParticipantRole.AGENT,
    ("think-01", 1): ParticipantRole.PATIENT,
    ("tell-01", 0): ParticipantRole.AGENT,
    ("tell-01", 1): ParticipantRole.PATIENT,
    ("tell-01", 2): ParticipantRole.BENEFICIARY,
    ("fight-01", 0): ParticipantRole.AGENT,
    ("fight-01", 1): ParticipantRole.PATIENT,
    ("shoot-02", 0): ParticipantRole.AGENT,
    ("shoot-02", 1): ParticipantRole.PATIENT,
    ("feel-01", 0): ParticipantRole.AGENT,
    ("feel-01", 1): ParticipantRole.PATIENT,
    ("hit-01", 0): ParticipantRole.AGENT,
    ("hit-01", 1): ParticipantRole.PATIENT,
    ("strike-01", 0): ParticipantRole.AGENT,
    ("strike-01", 1): ParticipantRole.PATIENT,
    ("give-01", 0): ParticipantRole.AGENT,
    ("give-01", 1): ParticipantRole.PATIENT,
    ("give-01", 2): ParticipantRole.BENEFICIARY,
    ("make-02", 0): ParticipantRole.AGENT,
    ("make-02", 1): ParticipantRole.RESULT,
    ("search-01", 0): ParticipantRole.AGENT,
    ("search-01", 1): ParticipantRole.LOCATION,
    ("come-01", 1): ParticipantRole.PATIENT,
    ("return-01", 1): ParticipantRole.PATIENT,
    ("arrive-01", 1): ParticipantRole.PATIENT,
    ("die-01", 1): ParticipantRole.PATIENT,
    ("sick-05", 1): ParticipantRole.PATIENT,
    ("war-01", 0): ParticipantRole.AGENT,
    ("war-01", 1): ParticipantRole.PATIENT,
    ("come-out-06", 1): ParticipantRole.PATIENT,
    ("fall-01", 1): ParticipantRole.PATIENT,
    ("cry-02", 0): ParticipantRole.AGENT,
    ("hunt-01", 0): ParticipantRole.AGENT,
    ("hunt-01", 1): ParticipantRole.PATIENT,
    ("call-01", 0): ParticipantRole.AGENT,
    ("call-01", 1): ParticipantRole.PATIENT,
    ("accompany-01", 0): ParticipantRole.AGENT,
    ("accompany-01", 1): ParticipantRole.PATIENT,
    ("paddle-01", 0): ParticipantRole.AGENT,
    ("paddle-01", 1): ParticipantRole.PATIENT,
    ("kill-01", 0): ParticipantRole.AGENT,
    ("kill-01", 1): ParticipantRole.PATIENT,
    ("know-01", 0): ParticipantRole.AGENT,
    ("know-01", 1): ParticipantRole.PATIENT,
    ("live-01", 0): ParticipantRole.AGENT,
    ("find-01", 0): ParticipantRole.AGENT,
    ("find-01", 1): ParticipantRole.PATIENT,
    ("enter-01", 0): ParticipantRole.AGENT,
    ("enter-01", 1): ParticipantRole.PATIENT,
    ("scream-01", 0): ParticipantRole.AGENT,
    ("injure-01", 0): ParticipantRole.AGENT,
    ("injure-01", 1): ParticipantRole.PATIENT,
    ("cause-01", 0): ParticipantRole.AGENT,
    ("cause-01", 1): ParticipantRole.PATIENT,
    ("own-01", 0): ParticipantRole.AGENT,
    ("own-01", 1): ParticipantRole.PATIENT,
}


@dataclass(frozen=True)
class _Mark:
    prefix: str | None
    indices: tuple[int, ...]


@dataclass(frozen=True)
class _Atom:
    text: str
    quoted: bool
    marker: _Mark | None


@dataclass(frozen=True)
class _Edge:
    source: str
    role: str
    target: _Atom | str


class _Parser:
    def __init__(self, text: str) -> None:
        self.text, self.i = text, 0

    def _error(self, detail: str) -> ValueError:
        return ValueError(f"PENMAN syntax error at {self.i}: {detail}")

    def _space(self) -> None:
        while self.i < len(self.text) and self.text[self.i].isspace():
            self.i += 1

    def _symbol(self) -> str:
        start = self.i
        while (
            self.i < len(self.text)
            and not self.text[self.i].isspace()
            and self.text[self.i] not in '()/:~"'
        ):
            self.i += 1
        if start == self.i:
            raise self._error("expected bare symbol")
        return self.text[start : self.i]

    def _marker(self) -> _Mark | None:
        if self.i == len(self.text) or self.text[self.i] != "~":
            return None
        self.i += 1
        start = self.i
        while self.i < len(self.text) and self.text[self.i].isalpha():
            self.i += 1
        prefix = self.text[start : self.i] or None
        if prefix is not None:
            if self.i == len(self.text) or self.text[self.i] != ".":
                raise self._error("alignment prefix needs a period")
            self.i += 1
        indices: list[int] = []
        while True:
            start = self.i
            while self.i < len(self.text) and self.text[self.i].isdigit():
                self.i += 1
            digits = self.text[start : self.i]
            if not digits or len(digits) > 9:
                raise self._error("invalid alignment index")
            indices.append(int(digits))
            if self.i == len(self.text) or self.text[self.i] != ",":
                break
            self.i += 1
        return _Mark(prefix, tuple(indices))

    def _string(self) -> str:
        assert self.text[self.i] == '"'
        self.i += 1
        out: list[str] = []
        while self.i < len(self.text):
            char = self.text[self.i]
            self.i += 1
            if char == '"':
                return "".join(out)
            if char == "\\":
                if self.i == len(self.text):
                    raise self._error("unfinished string escape")
                escaped = self.text[self.i]
                self.i += 1
                out.append({"n": "\n", "t": "\t"}.get(escaped, escaped))
            else:
                out.append(char)
        raise self._error("unterminated string")

    def parse(self) -> tuple[str, dict[str, str], list[_Edge], list[tuple[_Mark, str, str | int]]]:
        self._space()
        # Headers are only legal before the graph. Do not pre-filter lines: a '#' in a quoted,
        # multiline literal is data, not a comment.
        while self.i < len(self.text) and self.text[self.i] == "#":
            newline = self.text.find("\n", self.i)
            self.i = len(self.text) if newline < 0 else newline + 1
            self._space()
        if self.i == len(self.text):
            raise ValueError("empty PENMAN input")
        concepts: dict[str, str] = {}
        edges: list[_Edge] = []
        markers: list[tuple[_Mark, str, str | int]] = []

        def start_node() -> str:
            if self.i == len(self.text) or self.text[self.i] != "(":
                raise self._error("expected '('")
            self.i += 1
            self._space()
            ident = self._symbol()
            if ident in concepts:
                raise self._error("duplicate variable definition")
            if len(ident.encode("utf-16-le")) > 512 or any(category(c) == "Cc" for c in ident):
                raise self._error("invalid node identifier")
            self._space()
            if self.i == len(self.text) or self.text[self.i] != "/":
                raise self._error("node has no concept")
            self.i += 1
            self._space()
            concepts[ident] = self._symbol()
            if mark := self._marker():
                markers.append((mark, "concept", ident))
            return ident

        root = start_node()
        stack = [root]
        while stack:
            self._space()
            if self.i == len(self.text):
                raise self._error("unterminated node")
            if self.text[self.i] == ")":
                self.i += 1
                stack.pop()
                continue
            if self.text[self.i] != ":":
                raise self._error("expected role or ')'")
            self.i += 1
            role = self._symbol()
            edge_index = len(edges)
            if mark := self._marker():
                markers.append((mark, "role", edge_index))
            self._space()
            if self.i == len(self.text):
                raise self._error("missing target")
            if self.text[self.i] == "(":
                if len(stack) >= 512:
                    raise self._error("nesting deeper than 512")
                child = start_node()
                edges.append(_Edge(stack[-1], role, child))
                stack.append(child)
            else:
                quoted = self.text[self.i] == '"'
                value = self._string() if quoted else self._symbol()
                mark = self._marker()
                edges.append(_Edge(stack[-1], role, _Atom(value, quoted, mark)))
                if mark is not None:
                    markers.append((mark, "target", edge_index))
        self._space()
        if self.i != len(self.text):
            raise self._error("trailing content")
        return root, concepts, edges, markers


def _role(role: str) -> tuple[str, bool, RoleAssignment]:
    inverse = False
    base = role
    if role not in _PRIMARY_OF and role.endswith("-of") and len(role) > 3:
        inverse, base = True, role[:-3]
    if match := _ARG.fullmatch(base):
        assignment = RoleAssignment(source=SourceRole.numbered(int(match.group(1))))
    elif match := _OP.fullmatch(base):
        assignment = RoleAssignment(source=SourceRole.operand(int(match.group(1))))
    elif match := _SNT.fullmatch(base):
        assignment = RoleAssignment(source=SourceRole.named(f"snt{match.group(1)}"))
    elif match := _EXTENSION.fullmatch(base):
        assignment = RoleAssignment(source=SourceRole.extension(match.group(1), match.group(2)))
    elif _ROLE.fullmatch(base):
        normalized_value: ParticipantRole | CustomParticipantRole | None
        standard = _STANDARD.get(base)
        if isinstance(standard, tuple):
            normalized_value = CustomParticipantRole(namespace=standard[0], label=standard[1])
        else:
            normalized_value = standard
        assignment = RoleAssignment(source=SourceRole.named(base), normalized=normalized_value)
    else:
        raise ValueError(f"unsupported PENMAN role '{role}'")
    return base, inverse, assignment


def _numbered_normalization(frame: str, index: int) -> ParticipantRole | None:
    return _STARTER_TAGS.get((frame, index))


def _literal(atom: _Atom) -> LiteralTarget:
    if atom.quoted:
        return LiteralTarget(value=LiteralValue.text(atom.text))
    if _NUMBER.fullmatch(atom.text):
        try:
            value = Decimal(atom.text)
        except InvalidOperation as error:  # defensive: the lexical profile should exclude this
            raise ValueError(f"invalid numeric literal '{atom.text}'") from error
        if not value.is_finite():
            raise ValueError(f"non-finite numeric literal '{atom.text}'")
        return LiteralTarget(value=LiteralValue.number(value))
    return LiteralTarget(value=LiteralValue.symbol(atom.text))


def _kind(concept: str, *, heads_domain: bool, fills_mod: bool) -> tuple[str, Concept]:
    if _FRAME.fullmatch(concept):
        lemma = concept.rsplit("-", 1)[0]
        kind = ConceptKind.SPECIAL if concept.endswith("-91") else ConceptKind.PREDICATE
        return concept, Concept(
            lemma=lemma, kind=kind, frame=FrameRef(namespace="propbank", id=concept)
        )
    if concept in _SPECIAL or concept.endswith("-entity") or concept.endswith("-quantity"):
        kind = (
            ConceptKind.NAME
            if concept == "name"
            else ConceptKind.QUANTITY
            if concept.endswith("-quantity")
            else ConceptKind.SPECIAL
        )
    else:
        kind = ConceptKind.PROPERTY if heads_domain or fills_mod else ConceptKind.ENTITY
    return concept, Concept(lemma=concept, kind=kind)


def decode_penman(text: str) -> tuple[PropositionChart, tuple[AmrMarker, ...]]:
    """Decode supported PENMAN into a validated chart and ordered marker sidecar.

    Markers remain source trivia.  Their targets follow Scala's ``Codec``/``ToChart`` seam:
    concept and reentrancy targets are one-element concept tuples; role and literal targets are
    chart relations; polarity markers fall back to their source concept because polarity is stored
    separately from chart relations.
    """

    root, definitions, edges, raw_markers = _Parser(text).parse()
    canonical: list[tuple[str, str, RoleAssignment, str | LiteralTarget]] = []
    marker_targets: dict[int, tuple[str, PropositionRelation | tuple[str, ...]]] = {}
    for index, edge in enumerate(edges):
        base, inverse, assignment = _role(edge.role)
        target: str | LiteralTarget
        if isinstance(edge.target, str):
            target = edge.target  # Nested node definitions are introduced by that edge.
        elif not edge.target.quoted and edge.target.text in definitions:
            target = edge.target.text
        elif not edge.target.quoted and _VARIABLE.fullmatch(edge.target.text):
            raise ValueError(f"undefined variable '{edge.target.text}'")
        else:
            target = _literal(edge.target)
        if inverse:
            if not isinstance(target, str):
                raise ValueError(f"inverse role with literal target ': {edge.role}'")
            source, target = target, edge.source
        else:
            source = edge.source
        canonical.append((source, base, assignment, target))

    seen_edges: set[tuple[str, ...]] = set()
    relations: list[PropositionRelation] = []
    polarity: dict[str, Polarity] = {}
    for index, (source, base, assignment, target) in enumerate(canonical):
        if isinstance(target, str):
            key = (source, base, "node", target)
        else:
            key = (source, base, *_literal_key(target.value))
        duplicate = key in seen_edges
        seen_edges.add(key)
        if (
            base == "polarity"
            and isinstance(target, LiteralTarget)
            and target.value.tag == "symbol"
            and target.value.value == "-"
        ):
            polarity[source] = Polarity.NEGATIVE
            marker_targets[index] = ("polarity", (source,))
            continue
        normalized: ParticipantRole | CustomParticipantRole | None
        if assignment.source.tag == "numbered":
            assert isinstance(assignment.source.value, int)
            normalized = _numbered_normalization(definitions[source], assignment.source.value)
        else:
            normalized = assignment.normalized
        relation = PropositionRelation(
            from_id=source,
            role=RoleAssignment(source=assignment.source, normalized=normalized),
            to=NodeTarget(id=target) if isinstance(target, str) else target,
        )
        if duplicate:
            relation = next(existing for existing in relations if existing == relation)
        else:
            relations.append(relation)
        marker_targets[index] = ("relation", relation)

    # Every nested definition is attached to its parent edge at parse time.
    domain_heads = {
        src for src, role, _, dst in canonical if role == "domain" and isinstance(dst, str)
    }
    mod_fillers = {dst for _, role, _, dst in canonical if role == "mod" and isinstance(dst, str)}
    concepts: dict[str, Concept] = {}
    for ident, raw in definitions.items():
        heads_domain, fills_mod = ident in domain_heads, ident in mod_fillers
        _, concepts[ident] = _kind(raw, heads_domain=heads_domain, fills_mod=fills_mod)
        if concepts[ident].kind is ConceptKind.PREDICATE and ident not in polarity:
            polarity[ident] = Polarity.POSITIVE

    embedded: list[EmbeddedProposition] = []
    for source, base, _, target in canonical:
        if not isinstance(target, str) or source == target:
            continue
        if concepts[target].frame is None:
            continue
        kind = _EMBEDDINGS.get((definitions[source], base))
        if kind is None and base == "condition":
            kind = EmbeddingKind.HYPOTHETICAL
        if kind is not None:
            embedded.append(EmbeddedProposition(container=source, kind=kind, content=target))

    chart = PropositionChart(
        focus=root,
        concepts=concepts,
        relations=tuple(relations),
        polarity=polarity,
        embedded=tuple(dict.fromkeys(embedded)),
    )
    markers: list[AmrMarker] = []
    for marker, site, ref in raw_markers:
        if site == "concept":
            marker_target: tuple[str, ...] | PropositionRelation = (str(ref),)
        else:
            assert isinstance(ref, int)
            edge = edges[ref]
            marker_kind, converted = marker_targets[ref]
            if (
                site == "target"
                and isinstance(edge.target, _Atom)
                and not edge.target.quoted
                and edge.target.text in definitions
            ):
                # Codec records a VarRef as OnTarget; AmrCandidates turns that into a
                # ReentrancyAlignment and ToChart exposes the referenced concept.
                marker_target = (edge.target.text,)
            elif marker_kind == "polarity":
                assert isinstance(converted, tuple)
                marker_target = converted  # source concept fallback
            else:
                assert isinstance(converted, PropositionRelation)
                marker_target = converted
        markers.append(
            AmrMarker(target=marker_target, prefix=marker.prefix, indices=marker.indices)
        )
    return chart, tuple(markers)
