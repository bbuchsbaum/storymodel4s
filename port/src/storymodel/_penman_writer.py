"""Deterministic PENMAN emission for the chart round-trip audit."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from decimal import Decimal

from .amr import _FRAME, _VARIABLE
from .amr import _role as _decode_role
from .proposition import (
    Concept,
    ConceptKind,
    LiteralTarget,
    LiteralValue,
    NodeTarget,
    Polarity,
    PropositionChart,
    SourceRole,
    UnknownTarget,
    _id_order,
)


def _bare(value: str, what: str) -> str:
    unsafe = any(char.isspace() or char in '()/:~"' for char in value)
    if not value or unsafe:
        raise ValueError(f"{what} is not a safe PENMAN bare atom")
    return value


def _concept(concept: Concept) -> str:
    # A malformed frame must not be smuggled into the grammar.  Scala's FromChart
    # similarly falls back to lexical material when a frame id is not usable.
    frame = concept.frame
    raw = frame.id if frame is not None and _FRAME.fullmatch(frame.id) else concept.lemma
    return _bare(raw, "concept")


def _role(source: SourceRole) -> str:
    if source.tag == "numbered":
        assert isinstance(source.value, int)
        return f"ARG{source.value}"
    if source.tag == "operand":
        assert isinstance(source.value, int)
        return f"op{source.value}"
    if source.tag == "extension":
        assert isinstance(source.value, str) and source.namespace is not None
        return f"{source.namespace}.{source.value}"
    assert source.tag == "named" and isinstance(source.value, str)
    return source.value


def _surface_role(raw: str, inverse: bool) -> str | None:
    """Check that the reader recovers the requested edge direction and role spelling."""
    rendered = f"{raw}-of" if inverse else raw
    try:
        base, decoded_inverse, _ = _decode_role(rendered)
    except ValueError:
        return None
    return rendered if decoded_inverse == inverse and base == raw else None


def _literal(value: LiteralValue) -> str:
    if value.tag == "text":
        assert isinstance(value.value, str)
        escaped = value.value.replace("\\", "\\\\").replace('"', '\\"')
        return '"' + escaped.replace("\n", "\\n").replace("\t", "\\t") + '"'
    if value.tag == "number":
        assert isinstance(value.value, Decimal)
        return str(value.value)  # LiteralValue checks finiteness.
    assert value.tag == "symbol" and isinstance(value.value, str)
    symbol = _bare(value.value, "symbol literal")
    # A variable-shaped atom can become an edge to a defined node (or an
    # undefined-variable error).  Numeric symbols are intentionally allowed:
    # the higher-level strict/lossy comparison owns that documented coercion.
    if _VARIABLE.fullmatch(symbol):
        raise ValueError("symbol literal would be reinterpreted by the PENMAN reader")
    return symbol


def _target_order(target: str | LiteralValue) -> tuple[int, bytes]:
    if isinstance(target, str):
        return 0, _id_order(target)
    assert isinstance(target.value, (str, Decimal))
    if target.tag == "text":
        return 1, str(target.value).encode("utf-16-be", "surrogatepass")
    if target.tag == "number":
        return 2, str(target.value).encode()
    return 3, str(target.value).encode("utf-16-be", "surrogatepass")


@dataclass(frozen=True)
class _Edge:
    source: str
    role: str
    target: str | LiteralValue


def _variables(chart: PropositionChart) -> dict[str, str]:
    assigned: dict[str, str] = {}
    used: set[str] = set()
    ids = sorted(chart.concepts, key=_id_order)
    for ident in ids:
        if len(ident) <= 256 and _VARIABLE.fullmatch(ident):
            assigned[ident] = ident
            used.add(ident)
    candidate = 0
    for ident in ids:
        if ident in assigned:
            continue
        while True:
            rendered = "x" if candidate == 0 else f"x{candidate}"
            candidate += 1
            if rendered not in used:
                assigned[ident] = rendered
                used.add(rendered)
                break
    return assigned


def format_chart(chart: PropositionChart) -> tuple[str, dict[str, str]]:
    """Render one connected chart and return its original-id to variable mapping.

    Unknown relation fillers are intentionally omitted, mirroring the lossy AMR
    boundary.  All remaining concepts must still be reachable from the selected
    top, so this never silently emits only one component.
    """

    if not chart.concepts:
        raise ValueError("cannot emit an empty chart")
    variables = _variables(chart)
    concepts = {
        ident: "amr-unknown" if concept.is_unknown else _concept(concept)
        for ident, concept in chart.concepts.items()
    }
    edges: list[_Edge] = []
    for relation in chart.relations:
        if isinstance(relation.to, UnknownTarget):
            continue
        target: str | LiteralValue
        if isinstance(relation.to, NodeTarget):
            target = relation.to.id
        else:
            assert isinstance(relation.to, LiteralTarget)
            target = relation.to.value
        edges.append(_Edge(relation.from_id, _role(relation.role.source), target))
    for ident, polarity in chart.polarity.items():
        if polarity is Polarity.NEGATIVE:
            edges.append(_Edge(ident, "polarity", LiteralValue.symbol("-")))

    top = chart.focus or min(
        concepts, key=lambda k: (chart.concepts[k].kind is not ConceptKind.PREDICATE, _id_order(k))
    )
    # Pick a deterministic spelling before coalescing equivalent numeric values.
    edges.sort(key=lambda e: (_id_order(e.source), e.role, _target_order(e.target)))
    outgoing: dict[str, list[tuple[int, str, str | LiteralValue]]] = {k: [] for k in concepts}
    incoming: dict[str, list[tuple[int, str, str | LiteralValue]]] = {k: [] for k in concepts}
    distinct = list(dict.fromkeys(edges))
    for index, edge in enumerate(distinct):
        if direct := _surface_role(edge.role, inverse=False):
            outgoing[edge.source].append((index, direct, edge.target))
        if isinstance(edge.target, str) and (inverse := _surface_role(edge.role, inverse=True)):
            incoming[edge.target].append((index, inverse, edge.source))

    # Choose a shallow spanning tree first. Depth-first discovery could turn
    # a flat chart with reentrancies into a chain exceeding the reader's nesting limit.
    branches: dict[str, list[tuple[str, str | LiteralValue, bool]]] = {top: []}
    pending = deque([top])
    used_edges: set[int] = set()
    while pending:
        node = pending.popleft()
        for index, role, dest in (*outgoing[node], *incoming[node]):
            if index in used_edges:
                continue
            used_edges.add(index)
            define = isinstance(dest, str) and dest not in branches
            if define:
                assert isinstance(dest, str)
                branches[dest] = []
                pending.append(dest)
            branches[node].append((role, dest, define))

    if missing := concepts.keys() - branches.keys():
        raise ValueError(f"chart is disconnected from its top by writable roles: {sorted(missing)}")
    if len(used_edges) != len(distinct):
        skipped = sorted({e.role for i, e in enumerate(distinct) if i not in used_edges})
        raise ValueError(f"no writable PENMAN orientation for roles {skipped}")

    emitted = [f"({variables[top]} / {concepts[top]}"]
    stack = [iter(branches[top])]
    while stack:
        branch = next(stack[-1], None)
        if branch is None:
            emitted.append(")")
            stack.pop()
            continue
        role, dest, define = branch
        emitted.append(f" :{role} ")
        if isinstance(dest, LiteralValue):
            emitted.append(_literal(dest))
        elif define:
            emitted.append(f"({variables[dest]} / {concepts[dest]}")
            stack.append(iter(branches[dest]))
        else:
            emitted.append(variables[dest])
    return "".join(emitted), variables
