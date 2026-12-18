"""Tuning-side records in, one normalized table per cell out.

Ticket bd-01MA56ZDX1GZCMGZ3HFSGZCRDJ. Four cells:

- sherlock / human-fine: Musz and Chen (2022) coded every recall utterance with a start and an
  end segment of the 1000-segment annotation, and with a recall type.
- sherlock / mapper-fine: the saved preview mapper cites annotation rows for each unit.
- filmfestival / human-scene: the reference coding lists scenes per utterance (scene grain only).
- filmfestival / mapper-fine: the saved preview mapper cites annotation rows for each unit.

Participants come from the tuning side of the cohort files in tools/agentmapping/cohorts. A
record of any other participant is skipped: a line of the pooled table is dropped on its first
field before it is split, the spreadsheet reader in tools/agentmapping/musz_reading.py drops a
row after reading its subject cell, and a bundle is chosen by file name before it is opened.
No recall, utterance or annotation text is kept in anything this module returns.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "agentmapping"))

import accuracy  # noqa: E402
import musz_reading  # noqa: E402
from measures import Film, Unit  # noqa: E402

SHERLOCK_TICKS_PER_SECOND = 2500
FILMFESTIVAL_TICKS_PER_SECOND = 1
"""Declared, not read from the bundle. Sherlock's is checked against the annotation's seconds."""


class LoadError(Exception):
    """A record does not have the shape this pass relies on."""


@dataclass
class Cell:
    study: str
    source: str
    grain: str
    films: dict[str, Film]
    units: list[Unit]
    notes: dict = field(default_factory=dict)


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tuning_side(cohort_path: str) -> list[str]:
    """The cohort's tuning participants, scored or not. Refuses a reserved or checking id."""
    cohort = accuracy.load_cohort(cohort_path)
    side = sorted(cohort["split"]["tuning"])
    checking = set(cohort["split"]["checking"])
    for participant in side:
        if participant in accuracy.RESERVED_SHERLOCK or participant in checking:
            raise LoadError(f"{participant} is not a tuning participant")
    return side


# --------------------------------------------------------------------------------------------
# Films.
# --------------------------------------------------------------------------------------------


@dataclass
class Composition:
    """Films at fine and at scene grain, and where each annotation row and scene sits in them.

    ``row_at`` and ``scene_at`` map an annotation id to (film name, 0-based position), and hold
    no entry for a row or scene of a film that is not a target (the cartoon in FilmFestival).
    """

    fine: dict[str, Film]
    scene: dict[str, Film]
    row_at: dict[int, tuple[str, int]]
    scene_at: dict[int, tuple[str, int]]
    dropped_rows: frozenset[int]
    dropped_scenes: frozenset[int]


def composition_from_source(source: dict, ticks_per_second: int) -> Composition:
    """Read a bundle's own source table. A film is one collection inside one media part."""
    scenes = {s["scene"]: s for s in source["scenes"]}
    targets = {
        c["collection"]: bool(c["isTarget"]) for c in source.get("collections") or []
    }
    rows = sorted(source["rows"], key=lambda r: r["row"])
    if [r["row"] for r in rows] != list(
        range(rows[0]["row"], rows[0]["row"] + len(rows))
    ):
        raise LoadError("annotation rows are not numbered consecutively")

    runs: list[tuple[tuple, list[dict]]] = []
    for row in rows:
        if row["scene"] not in scenes:
            raise LoadError(f"row {row['row']} names an unknown scene")
        key = (row["part"], scenes[row["scene"]].get("collection"))
        if runs and runs[-1][0] == key:
            runs[-1][1].append(row)
        else:
            runs.append((key, [row]))
    if len({key for key, _ in runs}) != len(runs):
        raise LoadError("a film's rows are not consecutive within its part")

    out = Composition({}, {}, {}, {}, frozenset(), frozenset())
    dropped_rows, dropped_scenes = set(), set()
    for (part, collection), members in runs:
        if collection is not None and not targets.get(collection, False):
            dropped_rows.update(r["row"] for r in members)
            dropped_scenes.update(r["scene"] for r in members)
            continue
        name = part if collection is None else f"{part}/film-{collection:02d}"
        scene_ids = [r["scene"] for r in members]
        ordered = list(dict.fromkeys(scene_ids))
        scene_runs = 1 + sum(1 for a, b in zip(scene_ids, scene_ids[1:]) if a != b)
        if scene_runs != len(ordered):
            raise LoadError(f"a scene of {name} is split by another scene")
        first_tick = min(r["startTick"] for r in members)
        last_tick = max(r["endTick"] for r in members)
        seconds = (last_tick - first_tick) / ticks_per_second
        out.fine[name] = Film(name, len(members), tuple(scene_ids), seconds)
        out.scene[name] = Film(name, len(ordered), None, seconds)
        for position, row in enumerate(members):
            out.row_at[row["row"]] = (name, position)
        for position, scene in enumerate(ordered):
            if scene in out.scene_at:
                raise LoadError(f"scene {scene} belongs to two films")
            out.scene_at[scene] = (name, position)
    out.dropped_rows = frozenset(dropped_rows)
    out.dropped_scenes = frozenset(dropped_scenes)
    return out


def source_signature(source: dict) -> str:
    """Digest of the structure a composition is built from, to check bundles share one table."""
    scenes = sorted(
        (s["scene"], s.get("collection"), bool(s["isTarget"])) for s in source["scenes"]
    )
    rows = sorted(
        (r["row"], r["scene"], r["part"], r["startTick"], r["endTick"])
        for r in source["rows"]
    )
    return hashlib.sha256(json.dumps([scenes, rows]).encode()).hexdigest()


def sherlock_composition(
    segment_rows: Sequence[tuple], ends: Sequence[float]
) -> Composition:
    """Sherlock's two parts from the 1000-segment annotation, without any bundle.

    ``segment_rows`` are musz_reading.read_segments rows (segment, leading scene or None, start
    seconds); the start time restarts at zero at the second part. ``ends`` are the end seconds
    of the same segments.
    """
    if len(ends) != len(segment_rows):
        raise LoadError("one end time is needed per segment")
    table, _ = musz_reading.scene_of_segment(list(segment_rows))
    parts: list[list[int]] = [[]]
    previous = None
    for segment, _, start in segment_rows:
        if previous is not None and start < previous:
            parts.append([])
        previous = start
        parts[-1].append(segment)
    out = Composition({}, {}, {}, {}, frozenset(), frozenset())
    for index, members in enumerate(parts):
        name = f"media-part-{chr(ord('a') + index)}"
        scene_ids = [table[s] for s in members]
        ordered = list(dict.fromkeys(scene_ids))
        seconds = max(ends[s - 1] for s in members)
        out.fine[name] = Film(name, len(members), tuple(scene_ids), seconds)
        out.scene[name] = Film(name, len(ordered), None, seconds)
        for position, segment in enumerate(members):
            out.row_at[segment] = (name, position)
        for position, scene in enumerate(ordered):
            if scene in out.scene_at:
                raise LoadError(f"scene {scene} belongs to two parts")
            out.scene_at[scene] = (name, position)
    return out


def read_segment_ends(path: str) -> list[float]:
    """End seconds of the 1000 segments, in file order. No annotation text is kept."""
    out = []
    with open(path, encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t")
        header = [h.strip() for h in next(reader)]
        column = header.index("End Time (s)")
        for row in reader:
            out.append(float(row[column]))
    return out


def same_films(
    a: dict[str, Film], b: dict[str, Film], tolerance_s: float = 1.0
) -> bool:
    """Two readings of the same films agree on names, rows, scenes and (within a second) length."""
    if sorted(a) != sorted(b):
        return False
    for name in a:
        x, y = a[name], b[name]
        if x.rows != y.rows or x.scene_of_row != y.scene_of_row:
            return False
        if x.duration_s is None or y.duration_s is None:
            return False
        if abs(x.duration_s - y.duration_s) > tolerance_s:
            return False
    return True


# --------------------------------------------------------------------------------------------
# Units.
# --------------------------------------------------------------------------------------------


def _place(ids: Iterable[int], at: dict[int, tuple[str, int]], dropped: frozenset[int]):
    """(film, ascending positions), or a reason the references do not sit in one target film."""
    ids = sorted(set(ids))
    if any(i in dropped for i in ids):
        return None, "nonTargetFilm"
    missing = [i for i in ids if i not in at]
    if missing:
        raise LoadError(f"reference {missing[0]} is not in the annotation")
    films = {at[i][0] for i in ids}
    if len(films) != 1:
        return None, "acrossFilms"
    return (films.pop(), tuple(sorted(at[i][1] for i in ids))), None


MUSZ_TYPES = frozenset(
    ("summary", "precise", "commentary", "confabulation", "not recall", "missing")
)
"""The recall types this module passes on. Any other cell value is counted as ``other``, so
that nothing typed into the spreadsheet reaches a receipt."""


def musz_units(
    utterances_by_subject: dict[str, list[dict]],
    participant_of: dict[str, str],
    composition: Composition,
) -> tuple[list[Unit], dict]:
    """Musz utterances as units. An utterance's reference is every segment from start to end."""
    units: list[Unit] = []
    notes: Counter = Counter()
    types: Counter = Counter()
    placed_types: Counter = Counter()
    for subject in sorted(utterances_by_subject):
        participant = participant_of[subject]
        for utterance in utterances_by_subject[subject]:
            notes["utterances"] += 1
            kind = utterance["type"] if utterance["type"] in MUSZ_TYPES else "other"
            types[kind] += 1
            segments = utterance["segments"]
            if segments is None:
                notes["uncoded"] += 1
                units.append(
                    Unit(
                        participant,
                        "recall",
                        utterance["order"],
                        None,
                        (),
                        kind,
                    )
                )
                continue
            lo, hi = min(segments), max(segments)
            notes["reversedRanges"] += int(segments[0] > segments[1])
            placed, reason = _place(range(lo, hi + 1), composition.row_at, frozenset())
            if placed is None:
                notes[reason] += 1
                continue
            film, positions = placed
            placed_types[kind] += 1
            units.append(
                Unit(
                    participant,
                    "recall",
                    utterance["order"],
                    film,
                    positions,
                    kind,
                )
            )
    return units, {
        **dict(notes),
        "types": dict(types),
        "typesWithStoryReference": dict(placed_types),
        "codedAsStartAndEnd": True,
    }


def mapper_units(
    bundle: dict, participant: str, composition: Composition
) -> tuple[list[Unit], dict]:
    """A bundle's units, each with the annotation rows the mapper cited for it."""
    units: list[Unit] = []
    notes: Counter = Counter()
    session = bundle["provenance"]["session"]
    largest = 0
    for unit in bundle["units"]:
        notes["units"] += 1
        cited = sorted(set((unit.get("extras") or {}).get("rows") or []))
        largest = max(largest, len(cited))
        referent = unit["referent"]["judgement"]["kind"]
        notes[f"referent:{referent}"] += 1
        if not cited:
            notes["noCitedRows"] += 1
            units.append(Unit(participant, session, unit["row"], None, ()))
            continue
        placed, reason = _place(cited, composition.row_at, composition.dropped_rows)
        if placed is None:
            notes[reason] += 1
            continue
        film, positions = placed
        # A unit the mapper judged to refer to nothing, placed by the rows it still cited.
        notes["referentNoneWithStoryReference"] += int(referent == "none")
        units.append(Unit(participant, session, unit["row"], film, positions))
    return units, {**dict(notes), "mostRowsCitedByOneUnit": largest}


def gold_scene_units(
    lines: Iterable[str], participants: Sequence[str], composition: Composition
) -> tuple[list[Unit], dict]:
    """FilmFestival reference rows as units at scene grain.

    ``lines`` are the lines of gold-scenematched.tsv, header first. A line is split in full only
    after its first field names a tuning participant.
    """
    keep = set(participants)
    iterator = iter(lines)
    header = next(iterator).rstrip("\n").split("\t")
    try:
        columns = [
            header.index(name) for name in ("participant", "run", "gold_row", "scenes")
        ]
    except ValueError as error:
        raise LoadError(f"the reference table lacks a column: {error}") from None
    if columns[0] != 0:
        raise LoadError("the participant must be the first column")
    units: list[Unit] = []
    notes: Counter = Counter()
    for line in iterator:
        if line.split("\t", 1)[0] not in keep:
            continue
        fields = line.rstrip("\n").split("\t")
        participant, run, row, scenes = (fields[c] for c in columns)
        notes["rows"] += 1
        ids = [int(s) for s in scenes.split()]
        if not ids:
            notes["noScene"] += 1
            units.append(Unit(participant, run, int(row), None, ()))
            continue
        placed, reason = _place(ids, composition.scene_at, composition.dropped_scenes)
        if placed is None:
            notes[reason] += 1
            continue
        film, positions = placed
        units.append(Unit(participant, run, int(row), film, positions))
    return units, dict(notes)


# --------------------------------------------------------------------------------------------
# Files.
# --------------------------------------------------------------------------------------------


def bundle_paths(directory: str, participants: Sequence[str]) -> dict[str, list[str]]:
    """Bundle files of the given participants, chosen by name. No other file is opened."""
    keep = set(participants)
    out: dict[str, list[str]] = {}
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".bundle.json"):
            continue
        prefix = name.split("_", 1)[0]
        if prefix in keep:
            out.setdefault(prefix, []).append(os.path.join(directory, name))
    return out


def read_bundles(
    directory: str, participants: Sequence[str], inputs: dict[str, str]
) -> list:
    """[(participant, bundle)] for the tuning participants that have a bundle here."""
    out = []
    for participant, paths in bundle_paths(directory, participants).items():
        for path in paths:
            with open(path, encoding="utf-8") as handle:
                bundle = json.load(handle)
            if not str(bundle["provenance"]["participant"]).startswith(participant):
                raise LoadError(
                    f"{os.path.basename(path)} is not a bundle of {participant}"
                )
            inputs[path] = sha256_file(path)
            out.append((participant, bundle))
    return out


def _mapper_cell(study: str, bundles: list, ticks: int) -> tuple[Cell, Composition]:
    if not bundles:
        raise LoadError(f"no {study} bundle of a tuning participant was found")
    signatures = {source_signature(b["source"]) for _, b in bundles}
    if len(signatures) != 1:
        raise LoadError(f"the {study} bundles do not share one source table")
    composition = composition_from_source(bundles[0][1]["source"], ticks)
    units: list[Unit] = []
    notes: Counter = Counter()
    largest = 0
    models = set()
    for participant, bundle in bundles:
        mine, counted = mapper_units(bundle, participant, composition)
        units.extend(mine)
        largest = max(largest, counted.pop("mostRowsCitedByOneUnit"))
        notes.update(counted)
        provenance = bundle["provenance"]
        models.add(f"{provenance['model']} / {provenance['protocol']}")
    cell = Cell(
        study,
        "mapper-fine",
        "annotation row",
        composition.fine,
        units,
        {
            **dict(notes),
            "mostRowsCitedByOneUnit": largest,
            "bundles": len(bundles),
            "participants": sorted({p for p, _ in bundles}),
            "producers": sorted(models),
            "caution": "the mapper cites a few supporting rows per unit, not every row the "
            "unit covers, so the hull of the cited rows is the only extent available and "
            "support is not a compression measure",
        },
    )
    return cell, composition


def load_cells(data: str, cohorts: str) -> tuple[list[Cell], dict]:
    """The four cells, with the tuning ids and a digest of every file read."""
    inputs: dict[str, str] = {}
    sherlock = tuning_side(os.path.join(cohorts, "sherlock-development.json"))
    festival = tuning_side(os.path.join(cohorts, "filmfestival-development.json"))

    segments_path = os.path.join(data, "sherlock", "Sherlock_Segments_1000_NN_2017.tsv")
    musz_path = os.path.join(
        data,
        "sherlock",
        "musz-chen-2022",
        "raw",
        "sherlock_subject_utterance_labels.xlsx",
    )
    gold_path = os.path.join(data, "filmfestival", "derived", "gold-scenematched.tsv")
    for path in (segments_path, musz_path, gold_path):
        inputs[path] = sha256_file(path)

    annotation = sherlock_composition(
        musz_reading.read_segments(segments_path), read_segment_ends(segments_path)
    )
    subject_of = {musz_reading.musz_subject(p): p for p in sherlock}
    utterances = musz_reading.read_xlsx_rows(musz_path, set(subject_of))
    units, notes = musz_units(utterances, subject_of, annotation)
    human_sherlock = Cell(
        "sherlock",
        "human-fine",
        "annotation segment",
        annotation.fine,
        units,
        {
            **notes,
            "participants": sorted({u.participant for u in units}),
            "caution": "every reference is coded as a start and an end segment, so a "
            "reference with gaps cannot occur in this source",
        },
    )

    preview = os.path.join(data, "preview", "20261210", "out")
    mapper_sherlock, from_bundle = _mapper_cell(
        "sherlock",
        read_bundles(os.path.join(preview, "sherlock", "bundles"), sherlock, inputs),
        SHERLOCK_TICKS_PER_SECOND,
    )
    if not same_films(annotation.fine, from_bundle.fine):
        raise LoadError(
            "the Sherlock annotation and the bundles' source table disagree"
        )

    mapper_festival, festival_films = _mapper_cell(
        "filmfestival",
        read_bundles(
            os.path.join(preview, "filmfestival-annotation-opus", "bundles"),
            festival,
            inputs,
        ),
        FILMFESTIVAL_TICKS_PER_SECOND,
    )
    with open(gold_path, encoding="utf-8", newline="") as handle:
        units, notes = gold_scene_units(handle, festival, festival_films)
    human_festival = Cell(
        "filmfestival",
        "human-scene",
        "scene",
        festival_films.scene,
        units,
        {**notes, "participants": sorted({u.participant for u in units})},
    )
    cells = [human_sherlock, mapper_sherlock, human_festival, mapper_festival]
    return cells, {
        "tuning": {"sherlock": sherlock, "filmfestival": festival},
        "inputs": {os.path.relpath(p, data): d for p, d in sorted(inputs.items())},
    }
