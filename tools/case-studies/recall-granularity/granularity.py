"""Story extent of recall units: reference model, null models and tree-content estimates.

Ticket bd-01MA56ZDX1GZCMGZ3HFSGZCRDJ. Standard library only, no file access.

Vocabulary used throughout:

- A *row* is one story unit at a declared grain (a fine annotation row, or a scene). Rows of
  one film are numbered from 0 in presentation order.
- A *span* is an inclusive pair ``(lo, hi)`` of row indices inside one film. Its *length* is
  ``hi - lo + 1``. It is the hull of what a recall unit refers to, not a claim that every row
  inside it was recalled.
- A *boundary* ``b`` lies between row ``b`` and row ``b + 1``.

Every function that cannot measure its quantity returns ``None``; none returns a stand-in number.
Every test in test_granularity.py states its expected value from first principles.
"""

from __future__ import annotations

import functools
import itertools
import math
import random
from collections.abc import Callable, Iterable, Mapping, Sequence

Span = tuple[int, int]


# --------------------------------------------------------------------------------------------
# The random tree of Zhong et al. (arXiv 2412.01806v3), exact process of their SI Eq. S.1-S.2.
# --------------------------------------------------------------------------------------------


def weak_compositions(parts: int, n: int) -> int:
    """Number of ways to cut ``n`` rows in a line into ``parts`` consecutive, possibly empty pieces."""
    if parts < 1 or n < 0:
        raise ValueError("parts must be >= 1 and n >= 0")
    return math.comb(n + parts - 1, parts - 1)


@functools.lru_cache(maxsize=None)
def _child_weights(branching: int, n: int) -> tuple[float, ...]:
    """P(a given child holds m rows | its parent holds n), for m = 0..n (their Eq. 2)."""
    total = weak_compositions(branching, n)
    return tuple(weak_compositions(branching - 1, n - m) / total for m in range(n + 1))


def tree_size_counts(branching: int, depth: int, n: int) -> list[float]:
    """Expected number of emitted nodes of each size 0..n for a story of ``n`` rows.

    A node is emitted when it sits at level ``depth``, holds one row, or fails to split (all of
    its rows fall in one child). ``sum`` of the result is the expected recall length.
    """
    if branching < 2 or depth < 1 or n < 0:
        raise ValueError("branching must be >= 2, depth >= 1 and n >= 0")
    # table[m][s]: expected emitted nodes of size s below a node of size m at the current level.
    table = [[0.0] * (n + 1) for _ in range(n + 1)]
    for m in range(1, n + 1):
        table[m][m] = 1.0
    for _ in range(depth - 1):
        upper = [[0.0] * (n + 1) for _ in range(n + 1)]
        if n >= 1:
            upper[1][1] = 1.0
        for m in range(2, n + 1):
            weights = _child_weights(branching, m)
            row = upper[m]
            for child in range(1, m):
                w = branching * weights[child]
                below = table[child]
                for s in range(1, child + 1):
                    if below[s]:
                        row[s] += w * below[s]
            row[m] += branching * weights[m]
        table = upper
    return table[n]


def tree_recall_length(branching: int, depth: int, n: int) -> float:
    """Expected number of recall units the random tree emits for a story of ``n`` rows."""
    if branching < 2 or depth < 1 or n < 0:
        raise ValueError("branching must be >= 2, depth >= 1 and n >= 0")
    expected = [0.0] + [1.0] * n
    for _ in range(depth - 1):
        upper = [0.0] * (n + 1)
        if n >= 1:
            upper[1] = 1.0
        for m in range(2, n + 1):
            weights = _child_weights(branching, m)
            acc = weights[m]
            for child in range(1, m):
                acc += weights[child] * expected[child]
            upper[m] = branching * acc
        expected = upper
    return expected[n]


def sample_tree_spans(
    branching: int, depth: int, rows: int, rng: random.Random
) -> list[Span]:
    """One draw of the random tree over a film of ``rows`` rows: the spans it emits, in order.

    The process is the one ``tree_size_counts`` computes exactly. Each node cuts its rows into
    ``branching`` consecutive, possibly empty pieces, every cut equally likely, and is emitted
    when it sits at level ``depth``, holds one row, or fails to split. The emitted spans tile
    the film.
    """
    if branching < 2 or depth < 1 or rows < 1:
        raise ValueError("branching must be >= 2, depth >= 1 and rows >= 1")
    out: list[Span] = []
    stack = [(0, rows, 1)]
    while stack:
        lo, n, level = stack.pop()
        if level == depth or n == 1:
            out.append((lo, lo + n - 1))
            continue
        # Stars and bars: every weak composition of n into `branching` pieces is equally likely.
        slots = n + branching - 1
        bars = sorted(rng.sample(range(slots), branching - 1))
        sizes = [b - a - 1 for a, b in zip([-1, *bars], [*bars, slots])]
        if max(sizes) == n:
            out.append((lo, lo + n - 1))
            continue
        children = []
        at = lo
        for size in sizes:
            if size:
                children.append((at, size, level + 1))
            at += size
        stack.extend(reversed(children))
    return out


# --------------------------------------------------------------------------------------------
# Spans and boundaries.
# --------------------------------------------------------------------------------------------


def length(span: Span) -> int:
    lo, hi = span
    if lo < 0 or hi < lo:
        raise ValueError(f"not a span: {span}")
    return hi - lo + 1


def relation(a: Span, b: Span) -> str:
    """``disjoint``, ``nested`` (one contains the other, equality included) or ``crossing``."""
    length(a), length(b)
    if a[1] < b[0] or b[1] < a[0]:
        return "disjoint"
    if (a[0] <= b[0] and b[1] <= a[1]) or (b[0] <= a[0] and a[1] <= b[1]):
        return "nested"
    return "crossing"


def crosses(span: Span, boundaries: frozenset[int]) -> bool:
    """True when some boundary lies strictly inside the span."""
    return any(b in boundaries for b in range(span[0], span[1]))


def null_cross_probability(
    span_length: int, rows: int, boundaries: frozenset[int]
) -> float:
    """P(a span of this length crosses a boundary) when its start is uniform over the film.

    This is what a boundary-blind process predicts: the random tree places its cuts without
    regard to the story.
    """
    if not 1 <= span_length <= rows:
        raise ValueError("span_length must be between 1 and rows")
    if any(b < 0 or b > rows - 2 for b in boundaries):
        raise ValueError("a boundary lies outside the film")
    starts = rows - span_length + 1
    hits = sum(
        1
        for lo in range(starts)
        if any(b in boundaries for b in range(lo, lo + span_length - 1))
    )
    return hits / starts


def boundary_respect(
    spans: Iterable[Span], rows: int, boundaries: frozenset[int]
) -> dict[str, float | int]:
    """Observed and boundary-blind expected crossings among spans of length two or more.

    ``informative`` counts spans whose null probability is strictly between 0 and 1; only those
    can tell a boundary-respecting process from a boundary-blind one.
    """
    observed = 0
    expected = 0.0
    variance = 0.0
    used = 0
    informative = 0
    informative_observed = 0
    informative_expected = 0.0
    cache: dict[int, float] = {}
    for span in spans:
        n = length(span)
        if n < 2:
            continue
        if span[1] > rows - 1:
            raise ValueError(f"span {span} lies outside a film of {rows} rows")
        if n not in cache:
            cache[n] = null_cross_probability(n, rows, boundaries)
        p = cache[n]
        used += 1
        crossed = int(crosses(span, boundaries))
        observed += crossed
        expected += p
        variance += p * (1.0 - p)
        if 0.0 < p < 1.0:
            informative += 1
            informative_observed += crossed
            informative_expected += p
    return {
        "spans": used,
        "informative": informative,
        "observed": observed,
        "expected": expected,
        "variance": variance,
        "informativeObserved": informative_observed,
        "informativeExpected": informative_expected,
    }


def null_pair_crossing(a_length: int, b_length: int) -> float:
    """P(two overlapping spans cross) when their relative offset is uniform, away from film ends.

    With lengths ``a <= b`` there are ``a + b - 1`` overlapping offsets, of which ``b - a + 1``
    put the shorter span inside the longer one.
    """
    a, b = sorted((a_length, b_length))
    if a < 1:
        raise ValueError("lengths must be >= 1")
    return (2 * a - 2) / (a + b - 1)


def pair_counts(groups: Mapping[str, Sequence[Span]]) -> dict[str, float | int]:
    """Nesting and crossing among overlapping spans of different participants in one film.

    Only spans of length two or more enter: a one-row span can never cross anything. A family of
    spans is consistent with a single tree exactly when no two of its members cross.
    """
    nested = 0
    crossing = 0
    expected = 0.0
    for pa, pb in itertools.combinations(sorted(groups), 2):
        for a in groups[pa]:
            la = length(a)
            if la < 2:
                continue
            for b in groups[pb]:
                lb = length(b)
                if lb < 2:
                    continue
                rel = relation(a, b)
                if rel == "disjoint":
                    continue
                nested += int(rel == "nested")
                crossing += int(rel == "crossing")
                expected += null_pair_crossing(la, lb)
    return {
        "pairs": nested + crossing,
        "nested": nested,
        "crossing": crossing,
        "expectedCrossing": expected,
    }


def boundary_profile(spans: Iterable[Span], rows: int) -> list[float | None]:
    """Per boundary: the share of spans touching it that do not bridge it.

    A span touches boundary ``b`` when it holds row ``b`` or row ``b + 1`` and bridges it when it
    holds both. A boundary high in a tree is rarely bridged, so the value estimates how high the
    boundary sits. ``None`` where no span touches the boundary: that boundary is unmeasured.
    """
    touching = [0] * max(rows - 1, 0)
    bridged = [0] * max(rows - 1, 0)
    for lo, hi in spans:
        if hi > rows - 1:
            raise ValueError(f"span {(lo, hi)} lies outside a film of {rows} rows")
        for b in range(max(lo - 1, 0), min(hi, rows - 2) + 1):
            touching[b] += 1
            if lo <= b and hi >= b + 1:
                bridged[b] += 1
    return [None if t == 0 else 1.0 - br / t for t, br in zip(touching, bridged)]


# --------------------------------------------------------------------------------------------
# Small statistics.
# --------------------------------------------------------------------------------------------


def _midranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        shared = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = shared
        i = j + 1
    return ranks


def spearman(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    """Midrank Spearman correlation. ``None`` under three pairs or when either side is constant."""
    if len(xs) != len(ys):
        raise ValueError("xs and ys differ in length")
    if len(xs) < 3:
        return None
    rx, ry = _midranks(xs), _midranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0.0 or syy == 0.0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / math.sqrt(sxx * syy)


def loglog_slope(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    """Least-squares slope of log y on log x. ``None`` under three points or without spread."""
    if len(xs) != len(ys):
        raise ValueError("xs and ys differ in length")
    if len(xs) < 3 or any(v <= 0 for v in xs) or any(v <= 0 for v in ys):
        return None
    lx, ly = [math.log(v) for v in xs], [math.log(v) for v in ys]
    mx, my = sum(lx) / len(lx), sum(ly) / len(ly)
    sxx = sum((a - mx) ** 2 for a in lx)
    if sxx == 0.0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(lx, ly)) / sxx


def share_at_grain(lengths: Sequence[int]) -> float | None:
    """Share of spans exactly one row long. ``None`` when there are no spans."""
    if not lengths:
        return None
    return sum(1 for n in lengths if n == 1) / len(lengths)


def stop_rule_trips(lengths: Sequence[int]) -> bool | None:
    """The ticket's stop rule: more than half of the extents sit at the annotation grain."""
    share = share_at_grain(lengths)
    return None if share is None else share > 0.5


def kappa_2x2(
    both: int, first_only: int, second_only: int, neither: int
) -> float | None:
    """Cohen's kappa of two yes/no codings. ``None`` when chance agreement is complete."""
    n = both + first_only + second_only + neither
    if n == 0:
        return None
    agree = (both + neither) / n
    first_yes = (both + first_only) / n
    second_yes = (both + second_only) / n
    chance = first_yes * second_yes + (1 - first_yes) * (1 - second_yes)
    if chance == 1.0:
        return None
    return (agree - chance) / (1 - chance)


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolation percentile, ``q`` in [0, 100]."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)
    pos = (len(ordered) - 1) * q / 100.0
    lo = math.floor(pos)
    hi = math.ceil(pos)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def participant_bootstrap(
    participants: Sequence[str],
    statistic: Callable[[Sequence[str]], float | None],
    reps: int,
    seed: int,
) -> dict[str, float | int] | None:
    """Percentile interval of a statistic under resampling of participants with replacement.

    The statistic receives the resampled ids, repeats included. Draws on which it is ``None`` are
    dropped and counted; the interval is ``None`` when fewer than half of the draws are usable.
    """
    rng = random.Random(seed)
    values = []
    for _ in range(reps):
        draw = [participants[rng.randrange(len(participants))] for _ in participants]
        value = statistic(draw)
        if value is not None:
            values.append(value)
    if not values or len(values) * 2 < reps:
        return None
    return {
        "lo": percentile(values, 2.5),
        "hi": percentile(values, 97.5),
        "usable": len(values),
    }


# --------------------------------------------------------------------------------------------
# Can the content of a tree be estimated? Agreement of boundary profiles between halves.
# --------------------------------------------------------------------------------------------

FilmSpans = Mapping[str, tuple[int, Mapping[str, Sequence[Span]]]]
"""film id -> (rows in the film, participant id -> that participant's spans in the film)."""


def _halves(
    participants: Sequence[str], limit: int, rng: random.Random
) -> list[tuple[str, ...]]:
    ordered = sorted(participants)
    half = len(ordered) // 2
    if half == 0:
        return []
    total = math.comb(len(ordered), half)
    if total <= limit:
        firsts = list(itertools.combinations(ordered, half))
        if len(ordered) % 2 == 0:
            # Each split of an even group appears twice, once from either side.
            firsts = [f for f in firsts if ordered[0] in f]
        return firsts
    return [tuple(sorted(rng.sample(ordered, half))) for _ in range(limit)]


def _profile_agreement(
    films: FilmSpans, first: Sequence[str]
) -> tuple[float | None, int]:
    chosen = set(first)
    left: list[float] = []
    right: list[float] = []
    for film in sorted(films):
        rows, by_participant = films[film]
        a = boundary_profile(
            (s for p, spans in by_participant.items() if p in chosen for s in spans),
            rows,
        )
        b = boundary_profile(
            (
                s
                for p, spans in by_participant.items()
                if p not in chosen
                for s in spans
            ),
            rows,
        )
        for x, y in zip(a, b):
            if x is not None and y is not None:
                left.append(x)
                right.append(y)
    return spearman(left, right), len(left)


def split_half_agreement(
    films: FilmSpans, limit: int = 200, seed: int = 0
) -> dict | None:
    """Mean rank agreement of boundary profiles built from two halves of the participants.

    Boundaries from all films are pooled before correlating, and only boundaries measured in both
    halves enter. ``stepped`` is the Spearman-Brown value for the full group. ``None`` when no
    split yields a correlation.
    """
    participants = sorted({p for _, by in films.values() for p in by})
    rng = random.Random(seed)
    values = []
    used = []
    for first in _halves(participants, limit, rng):
        rho, n = _profile_agreement(films, first)
        if rho is not None:
            values.append(rho)
            used.append(n)
    if not values:
        return None
    mean = sum(values) / len(values)
    return {
        "splits": len(values),
        "meanRho": mean,
        "stepped": None if mean <= -1.0 else 2.0 * mean / (1.0 + mean),
        "meanBoundaries": sum(used) / len(used),
    }


def replaced(films: FilmSpans, rng: random.Random) -> dict:
    """The same spans, each moved to a uniformly random start inside its own film."""
    out = {}
    for film, (rows, by_participant) in films.items():
        moved = {}
        for p, spans in by_participant.items():
            new = []
            for span in spans:
                n = length(span)
                lo = rng.randrange(rows - n + 1)
                new.append((lo, lo + n - 1))
            moved[p] = new
        out[film] = (rows, moved)
    return out


def split_half_null(
    films: FilmSpans, reps: int, limit: int = 200, seed: int = 0
) -> dict | None:
    """Split-half agreement after every span is moved to a random place in its film.

    Lengths and the number of spans per participant are kept, so what is removed is only where in
    the story each span sits.
    """
    rng = random.Random(seed)
    values = []
    for _ in range(reps):
        result = split_half_agreement(
            replaced(films, rng), limit=limit, seed=rng.randrange(2**31)
        )
        if result is not None:
            values.append(result["meanRho"])
    if not values or len(values) * 2 < reps:
        return None
    return {
        "reps": len(values),
        "mean": sum(values) / len(values),
        "p975": percentile(values, 97.5),
        "max": max(values),
    }
