"""Strict extraction of archived Scala text-model JSON; not a graph validator."""

from __future__ import annotations

import hashlib
import math
import re
import struct
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import Field

from ._base import Digest, Model
from .chronology import EpistemicStatus
from .claim_basis import CalibratedClaim, ClaimCredence, RawClaimScore
from .model import _utf16_offsets
from .recall_intake import story_source_canonicalize
from .segment_summaries import SummaryAlternative, SummaryGap
from .serialization import strict_json

_STATUSES: dict[str, EpistemicStatus] = {
    "SurfaceExplicit": "surface-explicit",
    "LinguisticallyEntailed": "linguistically-entailed",
    "WorldKnowledgeInferred": "world-knowledge-inferred",
    "StructurallyDerived": "structurally-derived",
    "Hypothesized": "hypothesized",
    "HumanAdjudicated": "human-adjudicated",
}


class ScalaTextModelError(ValueError):
    pass


def _object(v: Any, p: str) -> dict[str, Any]:
    if not isinstance(v, dict):
        raise ScalaTextModelError(f"{p} must be object")
    return v


def _array(v: Any, p: str) -> list[Any]:
    if not isinstance(v, list):
        raise ScalaTextModelError(f"{p} must be array")
    return v


def _string(v: Any, p: str) -> str:
    if not isinstance(v, str):
        raise ScalaTextModelError(f"{p} must be string")
    return v


def _id(value: Any, path: str) -> str:
    ident = _string(value, path)
    # Scala IdRules uses Java isWhitespace and ISO control characters.
    if (
        not ident
        or len(ident.encode("utf-16-le")) > 512
        or any(
            ord(c) < 32 or 127 <= ord(c) <= 159 or (c.isspace() and c not in "\u00a0\u2007\u202f")
            for c in ident
        )
    ):
        raise ScalaTextModelError(f"{path} invalid Scala identifier")
    return ident


def _field(o: dict[str, Any], n: str, p: str) -> Any:
    if n not in o:
        raise ScalaTextModelError(f"{p}.{n} required")
    return o[n]


def _sha(v: Any, p: str) -> str:
    checksum = _string(v, p)
    if re.fullmatch(r"[0-9a-f]{64}", checksum) is None:
        raise ScalaTextModelError(f"{p} must be SHA-256")
    return checksum


def _double(value: Any, path: str) -> float:
    """Decode CanonicalPrimitives' ``0x`` + 16 IEEE-754-bit wire spelling."""
    if isinstance(value, str):
        if re.fullmatch(r"0x[0-9a-f]{16}", value) is None:
            raise ScalaTextModelError(f"{path} must be a canonical Scala double")
        value = struct.unpack(">d", bytes.fromhex(value[2:]))[0]
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise ScalaTextModelError(f"{path} must be a number")
    try:
        number = float(value)
    except OverflowError as error:
        raise ScalaTextModelError(f"{path} exceeds the finite double range") from error
    if not math.isfinite(number):
        raise ScalaTextModelError(f"{path} must be finite")
    return number


@dataclass(frozen=True)
class ScalaTextInterval:
    start: int
    end: int
    unit: str | None


@dataclass(frozen=True)
class ScalaEvidence:
    id: str
    spans: tuple[ScalaTextInterval, ...] | None
    upstream: tuple[str, ...]
    extractor: str
    stage: str


class ScalaProviderCall(Model):
    """Fields carried by the historical Scala provenance codec, in wire spelling."""

    provider: str
    model: str
    version: str
    promptTemplateVersion: str | None = None
    inputChecksum: Digest
    outputChecksum: Digest
    params: dict[str, str]
    seed: Annotated[int, Field(ge=-(2**63), lt=2**63)] | None = None
    cached: bool


@dataclass(frozen=True)
class ScalaProvenance:
    calls: tuple[ScalaProviderCall, ...]
    software_version: str
    config_hash: str


@dataclass(frozen=True)
class ScalaClaimMeta:
    id: str
    status: EpistemicStatus
    credence: ClaimCredence
    evidence: tuple[ScalaEvidence, ...]
    provenance: ScalaProvenance


BasisGap = Literal[
    "status-not-surface-explicit",
    "missing-positive-text-evidence",
    "has-upstream-premises",
]


def direct_projection_gap(meta: ScalaClaimMeta) -> BasisGap | None:
    """Give the reason an unqualified live edge cannot represent this claim."""
    if meta.status != "surface-explicit":
        return "status-not-surface-explicit"
    spans = tuple(s for evidence in meta.evidence for s in evidence.spans or ())
    if not spans or any(span.start == span.end for span in spans):
        return "missing-positive-text-evidence"
    if any(evidence.upstream for evidence in meta.evidence):
        return "has-upstream-premises"
    return None


@dataclass(frozen=True)
class ScalaStated:
    text: str
    alternatives: tuple[SummaryAlternative, ...]
    meta: ScalaClaimMeta


@dataclass(frozen=True)
class ScalaSegment:
    id: str
    kind: str
    level: int
    support: tuple[ScalaTextInterval, ...]
    primary_parent: str | None
    summary: ScalaStated | SummaryGap
    meta: ScalaClaimMeta | None


@dataclass(frozen=True)
class ScalaTextModel:
    story_id: str
    canonical_text: str
    segments: dict[str, ScalaSegment]
    schema_version: str


@dataclass(frozen=True)
class _DecodedTextArchive:
    model: ScalaTextModel
    wire: dict[str, Any]
    units: dict[str, ScalaTextInterval]
    endpoints: frozenset[int]


def _credence(v: Any, p: str) -> ClaimCredence:
    o = _object(v, p)
    score = _field(o, "score", p)
    basis = _field(o, "basis", p)
    raw = None
    calibrated = None
    rule = None
    if score != "Unmeasured":
        x = _object(score, p + ".score")
        if _string(_field(x, "type", p), p) != "Raw":
            raise ScalaTextModelError(p + " unknown score")
        raw = RawClaimScore(
            value=_double(_field(x, "value", p), p), scorer=_id(_field(x, "scorer", p), p)
        )
    if basis != "Uncalibrated":
        x = _object(basis, p + ".basis")
        tag = _string(_field(x, "type", p), p)
        if tag == "Calibrated":
            calibrated = CalibratedClaim(
                probability=_double(_field(x, "probability", p), p),
                model=_id(_field(x, "model", p), p),
            )
        elif tag == "Determined":
            rule = _id(_field(x, "rule", p), p)
        else:
            raise ScalaTextModelError(p + " unknown credence basis")
    try:
        return ClaimCredence(raw=raw, calibrated=calibrated, determining_rule=rule)
    except ValueError as e:
        raise ScalaTextModelError(f"{p}: {e}") from e


def _interval(
    value: Any, endpoints: frozenset[int], path: str, unit: str | None = None
) -> ScalaTextInterval:
    span = _object(value, path)
    start, end = _field(span, "start", path), _field(span, "end", path)
    if (
        type(start) is not int
        or type(end) is not int
        or start > end
        or start not in endpoints
        or end not in endpoints
    ):
        raise ScalaTextModelError(f"{path} invalid UTF-16 span")
    return ScalaTextInterval(start, end, unit)


def _spans(
    v: Any,
    p: str,
    units: dict[str, ScalaTextInterval],
    endpoints: frozenset[int],
) -> tuple[ScalaTextInterval, ...]:
    out = []
    for i, r in enumerate(_array(v, p)):
        r = _object(r, f"{p}[{i}]")
        u = r.get("unit")
        if u is not None and (not isinstance(u, str) or u not in units):
            raise ScalaTextModelError(f"{p}[{i}] foreign unit")
        interval = _interval(_field(r, "span", p), endpoints, f"{p}[{i}].span", u)
        if u is not None:
            scope = units[u]
            if interval.start < scope.start or interval.end > scope.end:
                raise ScalaTextModelError(f"{p}[{i}] escapes its referenced unit")
        out.append(interval)
    if not out:
        raise ScalaTextModelError(p + " empty spans")
    return tuple(sorted(set(out), key=lambda x: (x.start, x.end, x.unit or "")))


def _evidence(
    value: Any, p: str, units: dict[str, ScalaTextInterval], endpoints: frozenset[int]
) -> tuple[ScalaEvidence, ...]:
    """Read all historical citations, retaining unit selectors and producer attribution."""
    ev = []
    for i, x in enumerate(_array(value, p)):
        path = f"{p}[{i}]"
        x = _object(x, path)
        sv = x.get("spans")
        if "anchors" in x or isinstance(sv, dict):
            raise ScalaTextModelError(path + " anchored evidence is not text-model archive")
        upstream = tuple(
            sorted(_id(q, path) for q in _array(_field(x, "upstream", path), path + ".upstream"))
        )
        if len(upstream) != len(set(upstream)):
            raise ScalaTextModelError(path + " duplicate upstream claim")
        ev.append(
            ScalaEvidence(
                _id(_field(x, "id", path), path),
                None if sv is None else _spans(sv, path + ".spans", units, endpoints),
                upstream,
                _id(_field(x, "extractor", path), path),
                _id(_field(x, "stage", path), path),
            )
        )
    return tuple(ev)


def _claim(
    v: Any, p: str, units: dict[str, ScalaTextInterval], endpoints: frozenset[int]
) -> ScalaClaimMeta:
    o = _object(v, p)
    st = _string(_field(o, "status", p), p)
    if st not in _STATUSES:
        raise ScalaTextModelError(p + " unknown status")
    ev = _evidence(_field(o, "evidence", p), p + ".evidence", units, endpoints)
    if not ev or st == "SurfaceExplicit" and not any(x.spans for x in ev):
        raise ScalaTextModelError(p + " missing attributable direct evidence")
    q = _object(_field(o, "provenance", p), p + ".provenance")
    calls = tuple(
        ScalaProviderCall.model_validate(call) for call in _array(_field(q, "calls", p), p)
    )
    return ScalaClaimMeta(
        _id(_field(o, "id", p), p),
        _STATUSES[st],
        _credence(_field(o, "credence", p), p),
        ev,
        ScalaProvenance(
            calls, _string(_field(q, "softwareVersion", p), p), _sha(_field(q, "configHash", p), p)
        ),
    )


def _stated(
    v: Any, p: str, units: dict[str, ScalaTextInterval], endpoints: frozenset[int]
) -> ScalaStated:
    o = _object(v, p)
    meta = _claim(_field(o, "meta", p), p + ".meta", units, endpoints)
    alt = []
    for x in _array(_field(o, "alternatives", p), p + ".alternatives"):
        x = _object(x, p + ".alternatives")
        alt.append(
            SummaryAlternative(
                text=_string(_field(x, "value", p), p),
                credence=_credence(_field(x, "credence", p), p),
            )
        )
    selected = _string(_field(o, "value", p), p)
    rivals = [r.text for r in alt]
    if not selected.strip() or selected in rivals or len(set(rivals)) != len(rivals):
        raise ScalaTextModelError(f"{p} requires a stated description and distinct alternatives")
    return ScalaStated(selected, tuple(alt), meta)


def parse_scala_text_model(raw: bytes) -> ScalaTextModel:
    """Read source and segment records from the 0.5.0, 0.6.0 and 0.7.0 text codecs."""
    return _decode_text_archive(raw).model


def _decode_text_archive(raw: bytes) -> _DecodedTextArchive:
    try:
        root = _object(strict_json(raw.decode("utf-8")), "$")
    except ValueError as e:
        raise ScalaTextModelError(f"invalid UTF-8 JSON: {e}") from e
    version = _string(_field(root, "schemaVersion", "$"), "$")
    if version not in {"0.5.0", "0.6.0", "0.7.0"}:
        raise ScalaTextModelError(f"unsupported schema {version!r}")
    src = _object(_field(root, "source", "$"), "$.source")
    raw_text = _string(_field(src, "rawText", "$.source"), "$")
    canonical = _string(_field(src, "canonicalText", "$.source"), "$")
    rsum = _sha(_field(src, "rawChecksum", "$.source"), "$")
    csum = _sha(_field(src, "canonicalChecksum", "$.source"), "$")
    if (
        story_source_canonicalize(raw_text) != canonical
        or hashlib.sha256(raw_text.encode()).hexdigest() != rsum
        or hashlib.sha256(canonical.encode()).hexdigest() != csum
    ):
        raise ScalaTextModelError("source text/checksum mismatch")
    endpoints = frozenset(_utf16_offsets(canonical))
    units: dict[str, ScalaTextInterval] = {}
    atlas = _object(_field(root, "atlas", "$"), "$.atlas")
    for i, u in enumerate(_array(_field(atlas, "units", "$.atlas"), "$.atlas.units")):
        u = _object(u, f"$.atlas.units[{i}]")
        uid = _id(_field(u, "id", "$"), "$")
        if uid in units:
            raise ScalaTextModelError("duplicate atlas unit")
        units[uid] = _interval(
            _field(u, "span", "$.atlas.units"), endpoints, f"$.atlas.units[{i}].span"
        )
    graph = _object(_field(root, "graph", "$"), "$.graph")
    wire = _object(_field(graph, "segments", "$.graph"), "$.graph.segments")
    h = _object(_field(root, "hierarchy", "$"), "$.hierarchy")
    parents: dict[str, str] = {}
    for edge in _array(_field(h, "containment", "$.hierarchy"), "$.hierarchy.containment"):
        edge = _object(edge, "$.hierarchy.containment")
        kind = _field(edge, "kind", "$.hierarchy.containment")
        if kind in ("GoalArc", "EntityThread", "LocationThread", "Theme"):
            continue
        if kind != "PrimarySegmentation":
            raise ScalaTextModelError("unknown containment kind")
        m = _object(
            _field(edge, "member", "$.hierarchy.containment"), "$.hierarchy.containment.member"
        )
        if m.get("type") == "Situation":
            continue
        if m.get("type") != "Segment":
            raise ScalaTextModelError("unknown primary containment member type")
        child = _id(_field(m, "id", "$"), "$")
        parent = _string(_field(edge, "parent", "$"), "$")
        if child not in wire or parent not in wire or child in parents:
            raise ScalaTextModelError("invalid primary containment")
        parents[child] = parent
    segments = {}
    claim_ids = set()
    for key, node in wire.items():
        node = _object(node, f"$.graph.segments.{key}")
        ident = _id(_field(node, "id", "$"), "$")
        if key != ident:
            raise ScalaTextModelError("segment key/ID mismatch")
        support = _spans(
            _field(node, "support", "$"), f"$.graph.segments.{key}.support", units, endpoints
        )
        meta = (
            None
            if version == "0.5.0"
            else _claim(_field(node, "meta", "$"), "$.segment.meta", units, endpoints)
        )
        summary = _field(node, "summary", "$")
        if version == "0.5.0":
            stated: ScalaStated | SummaryGap = _stated(
                summary, "$.segment.summary", units, endpoints
            )
        else:
            q = _object(summary, "$.segment.summary")
            tag = _string(_field(q, "summary", "$"), "$")
            if tag == "stated":
                stated = _stated(
                    _field(q, "value", "$"), "$.segment.summary.value", units, endpoints
                )
            elif tag == "unsummarized":
                why = _string(_field(q, "gap", "$"), "$")
                stated = SummaryGap.model_validate({"reason": why})
            else:
                raise ScalaTextModelError("unknown summary tag")
        for claim in (meta, stated.meta if isinstance(stated, ScalaStated) else None):
            if claim is not None:
                if claim.id in claim_ids:
                    raise ScalaTextModelError(f"duplicate segment claim ID {claim.id!r}")
                claim_ids.add(claim.id)
        level = _field(node, "level", "$")
        if type(level) is not int or level < 1:
            raise ScalaTextModelError("segment level must be a positive integer")
        kind = _string(_field(node, "kind", "$"), "$")
        if kind not in ("Scene", "Episode", "Story", "Arc"):
            raise ScalaTextModelError("unknown segment kind")
        segments[ident] = ScalaSegment(
            ident, kind, level, support, parents.get(ident), stated, meta
        )
    # Strictly increasing level on each primary edge also proves absence of cycles.
    if any(segments[child].level >= segments[parent].level for child, parent in parents.items()):
        raise ScalaTextModelError("primary segment parent must have higher level than its child")
    if segments and len(segments) - len(parents) != 1:
        raise ScalaTextModelError("archive requires one primary segment root")
    model = ScalaTextModel(
        _id(_field(src, "id", "$.source"), "$"),
        canonical,
        segments,
        version,
    )
    return _DecodedTextArchive(model, root, units, endpoints)
