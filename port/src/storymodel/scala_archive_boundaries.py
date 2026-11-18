"""Compare the boundary candidates in a Scala text archive with its primary segment extents."""

from bisect import bisect_right
from collections import defaultdict
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat

from ._base import Digest, Model, Name, _validate_instance
from .scala_summary_import import _intervals
from .scala_text_model import (
    ScalaEvidence,
    ScalaTextInterval,
    ScalaTextModelError,
    _array,
    _decode_text_archive,
    _DecodedTextArchive,
    _double,
    _evidence,
    _field,
    _id,
    _object,
)

type UnitKind = Literal["Paragraph", "Sentence", "Clause", "Token"]
_COARSENESS: dict[UnitKind, int] = {"Paragraph": 0, "Sentence": 1, "Clause": 2, "Token": 3}


class ArchiveSurfaceUnit(Model):
    """Identify the original unit, including its kind-specific ordinal and UTF-16 extent."""

    id: Name
    kind: UnitKind
    ordinal: Annotated[int, Field(ge=-(2**31), lt=2**31)]
    span: ScalaTextInterval
    parent: Name | None


class ArchiveBoundary(Model):
    """A producer's candidate and the same-level segment occurrences at its after-unit offset."""

    after_unit: ArchiveSurfaceUnit
    level: Annotated[int, Field(ge=1, lt=2**31)]
    raw_score: FiniteFloat
    reported_calibrated: Annotated[float, Field(ge=0, le=1)] | None
    evidence: Annotated[tuple[ScalaEvidence, ...], Field(min_length=1)]
    ending_segments: tuple[Name, ...] = ()
    continuing_segments: tuple[Name, ...] = ()


class ArchiveBoundaryReport(Model):
    """Candidate readings in archive order, bound to the source bytes and canonical edition."""

    schema_version: Literal["storymodel.scala-boundaries/v1"] = "storymodel.scala-boundaries/v1"
    archive_version: Name
    archive_sha256: Digest
    story: Name
    canonical_sha256: Digest
    candidates: tuple[ArchiveBoundary, ...]


def _surface_units(decoded: _DecodedTextArchive) -> dict[str, ArchiveSurfaceUnit]:
    units = {}
    by_kind: dict[UnitKind, list[ArchiveSurfaceUnit]] = defaultdict(list)
    for row in decoded.wire["atlas"]["units"]:
        uid = row["id"]
        interval = decoded.units[uid]
        unit = ArchiveSurfaceUnit(
            id=uid,
            kind=_field(row, "kind", "$.atlas.units"),
            ordinal=_field(row, "ordinal", "$.atlas.units"),
            span=interval,
            parent=row.get("parent"),
        )
        units[uid] = unit
        by_kind[unit.kind].append(unit)
    for unit in units.values():
        if unit.parent is not None:
            parent = units.get(unit.parent)
            if (
                parent is None
                or _COARSENESS[parent.kind] >= _COARSENESS[unit.kind]
                or not (parent.span.start <= unit.span.start <= unit.span.end <= parent.span.end)
            ):
                raise ScalaTextModelError("invalid archived surface unit parent")
    for group in by_kind.values():
        ordered = sorted(group, key=lambda u: u.ordinal)
        for left, right in zip(ordered, ordered[1:]):
            if left.ordinal == right.ordinal or left.span.end > right.span.start:
                raise ScalaTextModelError("incoherent surface unit ordinals or overlapping spans")
    return units


def inspect_scala_boundaries(archive: bytes) -> ArchiveBoundaryReport:
    """Locate each candidate on the producer's surface axis and primary segment extents."""
    decoded = _decode_text_archive(archive)
    units = _surface_units(decoded)
    hierarchy = decoded.wire["hierarchy"]
    key = "$.hierarchy.boundaryBeliefs"
    beliefs = _array(_field(hierarchy, "boundaryBeliefs", "$.hierarchy"), key)
    rows = []
    positions: dict[int, set[int]] = defaultdict(set)
    for i, item in enumerate(beliefs):
        path = f"{key}[{i}]"
        belief = _object(item, path)
        unit_id = _id(_field(belief, "afterUnit", path), path + ".afterUnit")
        if unit_id not in units:
            raise ScalaTextModelError(f"{path}.afterUnit names a foreign surface unit")
        calibrated = belief.get("calibrated")
        row = ArchiveBoundary(
            after_unit=units[unit_id],
            level=_field(belief, "level", path),
            raw_score=_double(_field(belief, "rawScore", path), path + ".rawScore"),
            reported_calibrated=None
            if calibrated is None
            else _double(calibrated, path + ".calibrated"),
            evidence=_evidence(
                _field(belief, "evidence", path),
                path + ".evidence",
                decoded.units,
                decoded.endpoints,
            ),
        )
        rows.append(row)
        positions[row.level].add(row.after_unit.span.end)

    # Visit only candidate offsets covered on the left by actual segment support.
    # A disconnected extent can continue past the cut even if its next piece starts later.
    offsets = {level: sorted(points) for level, points in positions.items()}
    endings: dict[tuple[int, int], list[str]] = defaultdict(list)
    continuing: dict[tuple[int, int], list[str]] = defaultdict(list)
    for sid, segment in sorted(decoded.model.segments.items()):
        points = offsets.get(segment.level)
        if not points:
            continue
        pieces = _intervals((s.start, s.end) for s in segment.support if s.start < s.end)
        for start, stop in pieces:
            for i in range(bisect_right(points, start), bisect_right(points, stop)):
                cut = points[i]
                matches = endings if cut == pieces[-1][1] else continuing
                matches[segment.level, cut].append(sid)

    return ArchiveBoundaryReport(
        archive_version=decoded.model.schema_version,
        archive_sha256=sha256(archive).hexdigest(),
        story=decoded.model.story_id,
        canonical_sha256=sha256(decoded.model.canonical_text.encode()).hexdigest(),
        candidates=tuple(
            row.model_copy(
                update={
                    "ending_segments": tuple(endings.get((row.level, row.after_unit.span.end), ())),
                    "continuing_segments": tuple(
                        continuing.get((row.level, row.after_unit.span.end), ())
                    ),
                }
            )
            for row in rows
        ),
    )


def verify_scala_boundaries(archive: bytes, report: ArchiveBoundaryReport) -> None:
    """Replay the complete report from the original archive and reject a changed reading."""
    if _validate_instance(ArchiveBoundaryReport, report) != inspect_scala_boundaries(archive):
        raise ValueError("Scala boundary report differs from replay")
