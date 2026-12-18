"""The four measures of the recall granularity pass, on one normalized table.

Ticket bd-01MA56ZDX1GZCMGZ3HFSGZCRDJ. Standard library only, no file access: loaders.py builds
the table and run.py writes the results.

One call of `measure_all` covers one cell: a study, a reference source (human coding or the
saved mapper) and a story grain. Every result names what was counted, and a measure that the
cell cannot support comes back as ``{"measured": False, "reason": ...}``.
"""

from __future__ import annotations

import functools
import math
import random
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

import granularity as g

TREE_BRANCHING = 4
TREE_DEPTH = 4
"""The paper's values. They are a reference point here, not something this pass fits."""


@dataclass(frozen=True)
class Film:
    """One film (or movie part) at the cell's grain.

    ``scene_of_row`` gives the scene of every row when the grain is finer than the scene, and is
    ``None`` when the rows are the scenes themselves.
    """

    film: str
    rows: int
    scene_of_row: tuple[int, ...] | None
    duration_s: float | None

    def __post_init__(self):
        if self.rows < 1:
            raise ValueError(f"film {self.film} has no rows")
        if self.scene_of_row is not None and len(self.scene_of_row) != self.rows:
            raise ValueError(f"film {self.film}: scene_of_row does not cover every row")

    def scene_boundaries(self) -> frozenset[int]:
        if self.scene_of_row is None:
            raise ValueError("the rows of this film are its scenes")
        s = self.scene_of_row
        return frozenset(b for b in range(self.rows - 1) if s[b] != s[b + 1])


@dataclass(frozen=True)
class Unit:
    """One recall unit and the story rows it refers to.

    ``film`` is ``None`` and ``rows`` is empty for a unit with no story reference. ``rows`` are
    distinct and ascending. ``label`` is a human coder's category for the unit where the source
    has one; nothing here derives it.
    """

    participant: str
    session: str
    ordinal: int
    film: str | None
    rows: tuple[int, ...]
    label: str | None = None

    def __post_init__(self):
        if (self.film is None) != (len(self.rows) == 0):
            raise ValueError("a unit has a film exactly when it has rows")
        if any(b <= a for a, b in zip(self.rows, self.rows[1:])):
            raise ValueError("rows must be distinct and ascending")
        if self.rows and self.rows[0] < 0:
            raise ValueError("rows are numbered from 0")

    @property
    def span(self) -> g.Span | None:
        return (self.rows[0], self.rows[-1]) if self.rows else None

    @property
    def hull(self) -> int:
        return self.rows[-1] - self.rows[0] + 1 if self.rows else 0

    @property
    def support(self) -> int:
        return len(self.rows)


@functools.lru_cache(maxsize=None)
def tree_length(n: int) -> float:
    return g.tree_recall_length(TREE_BRANCHING, TREE_DEPTH, n)


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _check(films: dict[str, Film], units: Sequence[Unit]) -> None:
    for u in units:
        if u.film is None:
            continue
        if u.film not in films:
            raise ValueError(f"unit refers to unknown film {u.film}")
        if u.rows[-1] > films[u.film].rows - 1:
            raise ValueError(f"unit refers to a row outside film {u.film}")


def _mapped(units: Sequence[Unit]) -> list[Unit]:
    return [u for u in units if u.film is not None]


# --------------------------------------------------------------------------------------------
# Measure 1: how many units, against how much story.
# --------------------------------------------------------------------------------------------


def _length_slopes(
    films: dict[str, Film],
    count: dict[tuple[str, str], int],
    covered: dict[tuple[str, str], set[int]],
    participants: Sequence[str],
) -> tuple[float | None, float | None]:
    """Across films: slope of mean units on mean rows covered, observed and for the tree.

    ``participants`` may repeat an id; a repeat counts as often as it is drawn.
    """
    xs, ys, tree = [], [], []
    for name in sorted(films):
        keys = [(p, name) for p in participants if (p, name) in count]
        if not keys:
            continue
        ns = [len(covered[k]) for k in keys]
        xs.append(_mean(ns))
        ys.append(_mean([count[k] for k in keys]))
        tree.append(_mean([tree_length(n) for n in ns]))
    return g.loglog_slope(xs, ys), g.loglog_slope(xs, tree)


def measure_length(
    films: dict[str, Film], units: Sequence[Unit], reps: int = 0, seed: int = 0
) -> dict:
    """Units per participant and film (C), story rows they cover (N), and the film's rows (L).

    With ``reps`` above zero the slopes also get a participant-bootstrap interval.
    """
    per_session: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    covered: dict[tuple[str, str], set[int]] = defaultdict(set)
    count: dict[tuple[str, str], int] = defaultdict(int)
    labelled: dict[tuple[str, str], dict[str, int]] = defaultdict(dict)
    for u in units:
        per_session[(u.participant, u.session)][0] += 1
        if u.film is not None:
            key = (u.participant, u.film)
            per_session[(u.participant, u.session)][1] += 1
            covered[key].update(u.rows)
            count[key] += 1
            if u.label is not None:
                labelled[key][u.label] = labelled[key].get(u.label, 0) + 1

    by_film = {}
    for name in sorted(films):
        film = films[name]
        keys = sorted(k for k in count if k[1] == name)
        cs = [count[k] for k in keys]
        ns = [len(covered[k]) for k in keys]
        by_film[name] = {
            "rows": film.rows,
            "durationSeconds": film.duration_s,
            "participants": len(keys),
            "meanUnits": _mean(cs),
            "maxUnits": max(cs) if cs else None,
            "meanRowsCovered": _mean(ns),
            "meanShareCovered": _mean([n / film.rows for n in ns]),
            "treeMeanUnits": _mean([tree_length(n) for n in ns]),
        }

    participants = sorted({p for p, _ in count})
    slope, tree_slope = _length_slopes(films, count, covered, participants)
    with_data = [f for f in by_film.values() if f["participants"] > 0]
    on_rows = g.loglog_slope(
        [f["rows"] for f in with_data], [f["meanUnits"] for f in with_data]
    )
    on_duration = (
        g.loglog_slope(
            [f["durationSeconds"] for f in with_data],
            [f["meanUnits"] for f in with_data],
        )
        if all(f["durationSeconds"] for f in with_data)
        else None
    )
    intervals = None
    if reps > 0 and slope is not None and tree_slope is not None:

        def observed(draw: Sequence[str]) -> float | None:
            return _length_slopes(films, count, covered, draw)[0]

        def excess(draw: Sequence[str]) -> float | None:
            a, b = _length_slopes(films, count, covered, draw)
            return None if a is None or b is None else a - b

        intervals = {
            "slope": g.participant_bootstrap(participants, observed, reps, seed),
            "slopeMinusTree": g.participant_bootstrap(participants, excess, reps, seed),
        }
    sessions = {
        f"{p}/{s}": {"units": v[0], "unitsWithStoryReference": v[1]}
        for (p, s), v in sorted(per_session.items())
    }
    ceiling = TREE_BRANCHING ** (TREE_DEPTH - 1)
    return {
        "measured": True,
        "treeCeiling": ceiling,
        "sessions": sessions,
        "participantFilms": len(count),
        "participantFilmsAboveTreeCeiling": sum(
            1 for c in count.values() if c > ceiling
        ),
        "unitsPerParticipantFilm": sorted(
            (
                {"units": count[key], "byLabel": dict(sorted(labelled[key].items()))}
                if key in labelled
                else {"units": count[key], "byLabel": None}
                for key in count
            ),
            key=lambda row: (-row["units"], sorted((row["byLabel"] or {}).items())),
        ),
        "films": by_film,
        "filmsWithData": len(with_data),
        "slopeUnitsOnRowsCovered": slope,
        "treeSlopeUnitsOnRowsCovered": tree_slope,
        "slopeUnitsOnFilmRows": on_rows,
        "slopeUnitsOnDuration": on_duration,
        "slopeReason": None
        if slope is not None
        else "fewer than three films with data, or no spread across them",
        "participantBootstrap": intervals,
        "slopeReading": "1 = constant grain (units grow with story covered); 0 = saturated",
        "conditioning": "a participant enters a film's means only with a unit placed in it",
    }


def above_ceiling(per_participant_film: Sequence[dict], labels: Sequence[str]) -> dict:
    """Participant-films above the tree's ceiling when only units with these labels count.

    ``per_participant_film`` is ``unitsPerParticipantFilm`` of `measure_length`.
    """
    if any(row["byLabel"] is None for row in per_participant_film):
        return {"measured": False, "reason": "a unit in this cell carries no label"}
    if not per_participant_film:
        return {"measured": False, "reason": "no unit has a story reference"}
    ceiling = TREE_BRANCHING ** (TREE_DEPTH - 1)
    counts = [
        sum(row["byLabel"].get(label, 0) for label in labels)
        for row in per_participant_film
    ]
    return {
        "measured": True,
        "labels": sorted(labels),
        "treeCeiling": ceiling,
        "participantFilms": len(counts),
        "aboveTreeCeiling": sum(1 for c in counts if c > ceiling),
        "fewestUnits": min(counts),
        "mostUnits": max(counts),
    }


# --------------------------------------------------------------------------------------------
# Measure 2: the extent of each unit, and the stop rule.
# --------------------------------------------------------------------------------------------

_BINS = (
    ("1", 1, 1),
    ("2", 2, 2),
    ("3-5", 3, 5),
    ("6-10", 6, 10),
    ("over10", 11, math.inf),
)


def _binned(lengths: Sequence[int]) -> dict[str, float]:
    return {
        name: sum(1 for n in lengths if lo <= n <= hi) / len(lengths)
        for name, lo, hi in _BINS
    }


def stop_rule(units: Sequence[Unit]) -> dict:
    """The ticket's rule read for one cell, on hull length at the cell's grain."""
    hulls = [u.hull for u in _mapped(units)]
    return {
        "unitsWithStoryReference": len(hulls),
        "oneRow": sum(1 for h in hulls if h == 1),
        "shareOneRow": g.share_at_grain(hulls),
        "trips": g.stop_rule_trips(hulls),
    }


def _by_label(mapped: Sequence[Unit]) -> dict | None:
    """Extent by the coder's label, where the source carries one."""
    labels = sorted({u.label for u in mapped if u.label is not None})
    if not labels:
        return None
    out = {}
    for label in labels:
        hulls = [u.hull for u in mapped if u.label == label]
        out[label] = {
            "units": len(hulls),
            "meanHull": _mean(hulls),
            "medianHull": g.percentile(hulls, 50),
            "shareOneRow": g.share_at_grain(hulls),
        }
    return out


def measure_extent(films: dict[str, Film], units: Sequence[Unit]) -> dict:
    """Distribution of unit extent, contiguity, and how extent scales with story covered."""
    mapped = _mapped(units)
    if not mapped:
        return {"measured": False, "reason": "no unit has a story reference"}
    hulls = [u.hull for u in mapped]
    supports = [u.support for u in mapped]
    wide = [u for u in mapped if u.hull >= 2]
    gaps = sum(1 for u in wide if u.support < u.hull)

    by_film = {}
    for name in sorted(films):
        here = [u for u in mapped if u.film == name]
        if not here:
            continue
        per_participant: dict[str, set[int]] = defaultdict(set)
        for u in here:
            per_participant[u.participant].update(u.rows)
        n_mean = _mean([len(rows) for rows in per_participant.values()])
        tree_sizes = g.tree_size_counts(TREE_BRANCHING, TREE_DEPTH, round(n_mean))
        tree_total = sum(tree_sizes)
        by_film[name] = {
            "units": len(here),
            "meanRowsCovered": n_mean,
            "meanSupport": _mean([u.support for u in here]),
            "meanHull": _mean([u.hull for u in here]),
            "shareOneRow": g.share_at_grain([u.hull for u in here]),
            "treeShareOneRow": tree_sizes[1] / tree_total if tree_total else None,
            "treeMeanSize": round(n_mean) / tree_total if tree_total else None,
        }
    rows_covered = [f["meanRowsCovered"] for f in by_film.values()]
    return {
        "measured": True,
        "units": len(mapped),
        "hull": _binned(hulls),
        "support": _binned(supports),
        "meanHull": _mean(hulls),
        "meanSupport": _mean(supports),
        "maxHull": max(hulls),
        "unitsTwoRowsOrMore": len(wide),
        "withGapsAmongThose": gaps,
        "shareWithGaps": gaps / len(wide) if wide else None,
        "byLabel": _by_label(mapped),
        "films": by_film,
        "slopeSupportOnRowsCovered": g.loglog_slope(
            rows_covered, [f["meanSupport"] for f in by_film.values()]
        ),
        "treeSlopeSizeOnRowsCovered": g.loglog_slope(
            rows_covered, [f["treeMeanSize"] for f in by_film.values()]
        ),
        "slopeReading": "0 = constant grain; 1 = extent proportional to story covered",
    }


# --------------------------------------------------------------------------------------------
# Measure 3: do units respect scene boundaries more than a boundary-blind process would?
# --------------------------------------------------------------------------------------------


def _respect(films: dict[str, Film], units: Sequence[Unit]) -> dict[str, float]:
    total = {
        "spans": 0,
        "informative": 0,
        "observed": 0,
        "expected": 0.0,
        "variance": 0.0,
        "informativeObserved": 0,
        "informativeExpected": 0.0,
    }
    for name, film in films.items():
        spans = [u.span for u in units if u.film == name]
        part = g.boundary_respect(spans, film.rows, film.scene_boundaries())
        for key in total:
            total[key] += part[key]
    return total


def measure_boundaries(
    films: dict[str, Film], units: Sequence[Unit], reps: int, seed: int
) -> dict:
    """Crossings of scene boundaries by units two rows or longer, against uniform placement."""
    if any(f.scene_of_row is None for f in films.values()):
        return {
            "measured": False,
            "reason": "the reference grain is the scene, so no unit can sit inside one",
        }
    mapped = _mapped(units)
    total = _respect(films, mapped)
    if total["informative"] == 0 or total["expected"] == 0.0:
        return {
            "measured": False,
            "reason": "no unit of two rows or more could either cross or avoid a boundary",
            **total,
        }
    by_participant: dict[str, list[Unit]] = defaultdict(list)
    for u in mapped:
        by_participant[u.participant].append(u)

    def ratio(draw: Sequence[str]) -> float | None:
        t = _respect(films, [u for p in draw for u in by_participant[p]])
        return t["observed"] / t["expected"] if t["expected"] > 0 else None

    return {
        "measured": True,
        **total,
        "observedOverExpected": total["observed"] / total["expected"],
        "informativeObservedOverExpected": total["informativeObserved"]
        / total["informativeExpected"]
        if total["informativeExpected"] > 0.0
        else None,
        "z": (total["observed"] - total["expected"]) / math.sqrt(total["variance"])
        if total["variance"] > 0
        else None,
        "participantBootstrap": g.participant_bootstrap(
            sorted(by_participant), ratio, reps, seed
        ),
        "reading": "below 1 = units end at scene boundaries more often than chance placement",
    }


# --------------------------------------------------------------------------------------------
# Measure 4: is the family of spans tree-like, and can a tree's content be estimated?
# --------------------------------------------------------------------------------------------


def _film_spans(
    films: dict[str, Film], units: Sequence[Unit], skip: str | None = None
) -> dict:
    out = {}
    for name, film in films.items():
        groups: dict[str, list[g.Span]] = defaultdict(list)
        for u in units:
            if u.film == name and u.participant != skip:
                groups[u.participant].append(u.span)
        out[name] = (film.rows, dict(groups))
    return out


def _pairs(film_spans: dict) -> dict[str, float]:
    total = {"pairs": 0, "nested": 0, "crossing": 0, "expectedCrossing": 0.0}
    for _, groups in film_spans.values():
        part = g.pair_counts(groups)
        for key in total:
            total[key] += part[key]
    return total


def _crossing_null(spans: dict, reps: int, seed: int) -> dict | None:
    """The crossing ratio after every span is moved to a random place in its film.

    The expected count in the ratio ignores film ends, where a span has fewer places to sit.
    This gives the ratio's value under free placement with the ends kept.
    """
    rng = random.Random(seed)
    values = []
    for _ in range(reps):
        moved = _pairs(g.replaced(spans, rng))
        if moved["expectedCrossing"] > 0.0:
            values.append(moved["crossing"] / moved["expectedCrossing"])
    return _summary(values, reps)


def measure_tree(
    films: dict[str, Film], units: Sequence[Unit], reps: int, seed: int
) -> dict:
    """Nesting against crossing between participants, and split-half boundary agreement."""
    mapped = _mapped(units)
    participants = sorted({u.participant for u in mapped})
    if len(participants) < 2:
        return {"measured": False, "reason": "fewer than two participants"}
    spans = _film_spans(films, mapped)
    pairs = _pairs(spans)
    result: dict = {"measured": True, "participants": len(participants), **pairs}
    if pairs["pairs"] == 0 or pairs["expectedCrossing"] == 0.0:
        result["crossing"] = {
            "measured": False,
            "reason": "no overlapping pair of units two rows or longer between participants",
        }
    else:
        left_out = []
        for p in participants:
            t = _pairs(_film_spans(films, mapped, skip=p))
            if t["expectedCrossing"] > 0:
                left_out.append(t["crossing"] / t["expectedCrossing"])
        result["crossing"] = {
            "measured": True,
            "shareCrossing": pairs["crossing"] / pairs["pairs"],
            "observedOverExpected": pairs["crossing"] / pairs["expectedCrossing"],
            "leaveOneParticipantOut": {"min": min(left_out), "max": max(left_out)}
            if left_out
            else None,
            "placementNull": _crossing_null(spans, reps, seed),
            "reading": "0 = one tree fits every participant; 1 = spans placed without regard "
            "to one another",
        }
    agreement = g.split_half_agreement(spans, seed=seed)
    if agreement is None:
        result["boundaryProfile"] = {
            "measured": False,
            "reason": "no split of the participants gave a rank correlation",
        }
    else:
        result["boundaryProfile"] = {
            "measured": True,
            **agreement,
            "placementNull": g.split_half_null(spans, reps=reps, seed=seed),
            "reading": "rank agreement between two halves of the participants on which "
            "boundaries are bridged; the null moves every span to a random place in its film",
        }
    return result


# --------------------------------------------------------------------------------------------
# What the random tree itself predicts for measures 3 and 4.
# --------------------------------------------------------------------------------------------


def _summary(values: Sequence[float], sims: int) -> dict | None:
    if not values or len(values) * 2 < sims:
        return None
    return {
        "mean": sum(values) / len(values),
        "p025": g.percentile(values, 2.5),
        "p975": g.percentile(values, 97.5),
        "usable": len(values),
    }


def tree_reference(
    films: dict[str, Film], units: Sequence[Unit], sims: int, seed: int
) -> dict:
    """Measures 3 and 4 on units drawn from the random tree, over the same films.

    Every participant with a unit in a film gets one fresh tree over that film, and the nodes
    the tree emits stand in for that participant's units there. The model's trees ignore scene
    boundaries and are unrelated between participants, so this is its prediction for the
    statistics above, and a check that those statistics sit near 1 and 0 for such a process.
    The simulated units tile each film, which real recall does not.
    """
    if sims < 1:
        return {"measured": False, "reason": "no simulation was asked for"}
    mapped = _mapped(units)
    present = {
        name: sorted({u.participant for u in mapped if u.film == name})
        for name in films
    }
    scenes = all(f.scene_of_row is not None for f in films.values())
    rng = random.Random(seed)
    trees = sum(len(ps) for ps in present.values())
    boundary, crossing, rho, emitted = [], [], [], []
    for _ in range(sims):
        spans = {
            name: (
                films[name].rows,
                {
                    p: g.sample_tree_spans(
                        TREE_BRANCHING, TREE_DEPTH, films[name].rows, rng
                    )
                    for p in present[name]
                },
            )
            for name in sorted(films)
        }
        if trees:
            emitted.append(
                sum(len(s) for _, by in spans.values() for s in by.values()) / trees
            )
        pairs = _pairs(spans)
        if pairs["pairs"] > 0 and pairs["expectedCrossing"] > 0.0:
            crossing.append(pairs["crossing"] / pairs["expectedCrossing"])
        agreement = g.split_half_agreement(spans, seed=rng.randrange(2**31))
        if agreement is not None:
            rho.append(agreement["meanRho"])
        if scenes:
            observed = 0
            expected = 0.0
            for name, (rows, by_participant) in spans.items():
                part = g.boundary_respect(
                    [s for group in by_participant.values() for s in group],
                    rows,
                    films[name].scene_boundaries(),
                )
                observed += part["observed"]
                expected += part["expected"]
            if expected > 0.0:
                boundary.append(observed / expected)
    return {
        "measured": True,
        "sims": sims,
        "branching": TREE_BRANCHING,
        "depth": TREE_DEPTH,
        "unitsPerParticipantFilm": _summary(emitted, sims),
        "boundaryObservedOverExpected": _summary(boundary, sims),
        "crossingOverExpected": _summary(crossing, sims),
        "splitHalfRho": _summary(rho, sims),
        "reading": "the same statistics when each participant's units are the nodes of an "
        "independent random tree over the same film",
    }


def measure_all(
    films: dict[str, Film], units: Sequence[Unit], reps: int = 200, seed: int = 20261218
) -> dict:
    """All four measures for one cell. Measures 2 to 4 are skipped when the stop rule trips."""
    _check(films, units)
    rule = stop_rule(units)
    out = {"stopRule": rule, "length": measure_length(films, units, reps, seed)}
    if rule["trips"] is None:
        skipped = {"measured": False, "reason": "no unit has a story reference"}
    elif rule["trips"]:
        skipped = {
            "measured": False,
            "reason": "stop rule: more than half of the extents are one row at this grain",
        }
    else:
        skipped = None
    if skipped is not None:
        out.update(
            extent=skipped, boundaries=skipped, tree=skipped, treeReference=skipped
        )
        return out
    out["extent"] = measure_extent(films, units)
    out["boundaries"] = measure_boundaries(films, units, reps, seed)
    out["tree"] = measure_tree(films, units, reps, seed)
    out["treeReference"] = tree_reference(films, units, reps, seed)
    return out
