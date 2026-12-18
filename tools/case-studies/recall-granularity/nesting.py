"""Do the recall spans of different people nest as the nodes of one shared tree would?

Ticket bd-01MA5GM131DV0MX7XCFXJ8XBVF. Standard library only, no file access. The measures,
references, controls and rule below were fixed in the ticket before any of them was computed on
a record; run_nesting.py reads the records and test_nesting.py states every expected value from
first principles.

Vocabulary, adding to granularity.py:

- A *part* is one film or movie part, with rows numbered from 0.
- An *edge position* ``e`` in ``0..rows`` sits before row ``e``: 0 is the part's start and
  ``rows`` its end. A span ``(lo, hi)`` has its edges at ``lo`` and ``hi + 1``. Boundary ``b``
  of granularity.py is edge position ``b + 1``.
- A span *enters* when it is two rows or longer; a participant's identical spans enter once.

Two measures. N1 counts crossings between spans of different participants against the number
expected at a random offset. N2 estimates the strength of every boundary from five participants
and asks of the sixth whether a span's edges are stronger than what lies inside it.

Every reference judges one participant at a time against the other participants as recorded,
so a moved span meets the same neighbours the real span met. The rule counts participants: a
participant passes a measure when the recorded value lies beyond the 2.5th (N1) or 97.5th (N2)
percentile of that participant's own draws. A pooled value is compared with the mean of the
draws only, never with their spread: the draws move every participant independently, which
makes a pooled spread too narrow.
"""

from __future__ import annotations

import bisect
import itertools
import math
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence

import granularity as g

Span = g.Span
Parts = Mapping[str, tuple[int, Mapping[str, Sequence[Span]]]]
"""part -> (rows in the part, participant -> that participant's spans in the part)."""

RULES = ("free", "flat", "flat-scene")
"""free: any start. flat: each edge keeps the number of other participants who share it.
flat-scene: flat, and the span keeps the number of scene boundaries inside it."""

MIN_SPANS = 10
MIN_PARTICIPANTS = 4
MIN_PAIRS = 200
MIN_STARTS = 5
"""The ticket's thresholds for a measurable dataset and a usable flat reference."""

PASSES_FOR_SHOWN = 5
PASSES_FOR_NOT_SHOWN = 1
"""Shown: at least five of six participants pass each measure. Not shown: at most one passes
each. Stated for six participants; a dataset of another size uses the same two numbers."""


def entering(spans: Sequence[Span]) -> list[Span]:
    """The distinct spans of two or more rows, ascending."""
    return sorted({(lo, hi) for lo, hi in spans if g.length((lo, hi)) >= 2})


def prepared(parts: Parts) -> dict[str, tuple[int, dict[str, list[Span]]]]:
    """Every participant's entering spans, checked to lie inside their part."""
    out = {}
    for part, (rows, by_participant) in parts.items():
        kept = {}
        for participant, spans in by_participant.items():
            kept[participant] = entering(spans)
            if any(hi > rows - 1 for _, hi in kept[participant]):
                raise ValueError(f"a span lies outside part {part} of {rows} rows")
        out[part] = (rows, kept)
    return out


# --------------------------------------------------------------------------------------------
# N1: crossing between one participant's spans and everyone else's.
# --------------------------------------------------------------------------------------------


class Others:
    """The other participants' spans in one part, ordered for quick overlap lookups."""

    def __init__(self, spans: Sequence[Span]):
        self.spans = sorted(spans)
        self.starts = [lo for lo, _ in self.spans]
        self.longest = max((hi - lo + 1 for lo, hi in self.spans), default=0)

    def identical(self, span: Span) -> int:
        """How many of the other spans are this very span."""
        return bisect.bisect_right(self.spans, span) - bisect.bisect_left(self.spans, span)

    def against(self, span: Span) -> tuple[int, int, float]:
        """(nested, crossing, expected crossing) over the other spans that overlap ``span``.

        The expectation is granularity.null_pair_crossing: two overlapping spans at a uniformly
        random offset.
        """
        lo, hi = span
        mine = hi - lo + 1
        first = bisect.bisect_left(self.starts, lo - self.longest + 1)
        last = bisect.bisect_right(self.starts, hi)
        nested = crossing = 0
        expected = 0.0
        for other_lo, other_hi in self.spans[first:last]:
            if other_hi < lo:
                continue
            if (lo <= other_lo and other_hi <= hi) or (
                other_lo <= lo and hi <= other_hi
            ):
                nested += 1
            else:
                crossing += 1
            theirs = other_hi - other_lo + 1
            expected += (2 * min(mine, theirs) - 2) / (mine + theirs - 1)
        return nested, crossing, expected


def pair_kinds(tally: Sequence[float], identical: int, halve: bool) -> dict:
    """Overlapping pairs split three ways. Added after the first run on the records.

    A nested pair is either the same span twice or one span properly inside the other. Only
    the second kind is more than a shared unit. ``crossingShareOfDifferent`` is the share of
    crossing pairs among the pairs that are not identical; ``None`` when there is none.
    ``halve`` when every pair was met from both participants.
    """
    nested, crossing, _ = tally
    by = 2 if halve else 1
    different = nested + crossing - identical
    return {
        "identical": _shared_out(identical, by),
        "properlyNested": _shared_out(nested - identical, by),
        "crossing": _shared_out(crossing, by),
        "crossingShareOfDifferent": None if different == 0 else crossing / different,
    }


def _shared_out(count: int, by: int):
    """``count / by``, kept whole when it divides.

    A draw moves one participant at a time against the others as recorded, so its summed
    counts need not be even. Flooring the half lowered a reference's mean count by up to half a
    pair, which the review of the first results found.
    """
    return count // by if count % by == 0 else count / by


def ratio(tally: Sequence[float]) -> dict:
    """An N1 record from summed (nested, crossing, expected) counts.

    Every unordered pair of spans is met twice, once from either participant, so the counts
    are halved. ``ratio`` is ``None`` when no crossing is expected.
    """
    nested, crossing, expected = tally
    return {
        "pairs": (nested + crossing) // 2,
        "nested": nested // 2,
        "crossing": crossing // 2,
        "expectedCrossing": expected / 2.0,
        "ratio": None if expected == 0 else crossing / expected,
    }


def one_sided(tally: Sequence[float]) -> dict:
    """One participant's spans against everyone else's: each pair is met once, nothing halved."""
    nested, crossing, expected = tally
    return {
        "pairs": nested + crossing,
        "nested": nested,
        "crossing": crossing,
        "expectedCrossing": expected,
        "ratio": None if expected == 0 else crossing / expected,
    }


# --------------------------------------------------------------------------------------------
# N2: boundary strength from the other participants, and a span scored against it.
# --------------------------------------------------------------------------------------------

STRONGEST = math.inf
"""The strength of a part's start and end."""


def strength(spans: Sequence[Span], rows: int) -> list[float | None]:
    """Per boundary: of the spans touching it, the share that end there, as (ends+1)/(n+2).

    A span touches boundary ``b`` when it holds row ``b`` or row ``b + 1``; it ends there when
    it holds only one of them. ``None`` where no span touches the boundary: it is unmeasured.
    """
    touching = [0] * max(rows - 1, 0)
    ends = [0] * max(rows - 1, 0)
    for lo, hi in spans:
        if lo < 0 or hi < lo or hi > rows - 1:
            raise ValueError(f"span {(lo, hi)} does not lie in a part of {rows} rows")
        if lo >= 1:
            touching[lo - 1] += 1
            ends[lo - 1] += 1
        if hi <= rows - 2:
            touching[hi] += 1
            ends[hi] += 1
        for b in range(lo, hi):
            touching[b] += 1
    return [None if t == 0 else (e + 1) / (t + 2) for t, e in zip(touching, ends)]


def _edge_values(span: Span, values: Sequence[float | None], rows: int):
    lo, hi = span
    left = STRONGEST if lo == 0 else values[lo - 1]
    right = STRONGEST if hi == rows - 1 else values[hi]
    return left, right


def edge_over_interior(
    span: Span, values: Sequence[float | None], rows: int
) -> float | None:
    """Share of the span's (edge, interior boundary) pairs in which the edge is stronger.

    A tie counts one half. Unmeasured boundaries are left out; ``None`` when no pair is left.
    """
    lo, hi = span
    edges = [v for v in _edge_values(span, values, rows) if v is not None]
    inner = [values[b] for b in range(lo, hi) if values[b] is not None]
    if not edges or not inner:
        return None
    total = 0.0
    for edge in edges:
        for value in inner:
            if edge > value:
                total += 1.0
            elif edge == value:
                total += 0.5
    return total / (len(edges) * len(inner))


def is_node(span: Span, values: Sequence[float | None], rows: int) -> bool | None:
    """Are both edges strictly stronger than every boundary inside the span?

    ``None`` unless both edges and every interior boundary are measured.
    """
    lo, hi = span
    left, right = _edge_values(span, values, rows)
    inner = [values[b] for b in range(lo, hi)]
    if left is None or right is None or any(v is None for v in inner):
        return None
    return min(left, right) > max(inner)


# --------------------------------------------------------------------------------------------
# Where a span may be moved to under each reference.
# --------------------------------------------------------------------------------------------


def edge_owners(by_participant: Mapping[str, Sequence[Span]], rows: int) -> list[set]:
    """Per edge position 0..rows: the participants with a span edge there."""
    owners: list[set] = [set() for _ in range(rows + 1)]
    for participant, spans in by_participant.items():
        for lo, hi in spans:
            owners[lo].add(participant)
            owners[hi + 1].add(participant)
    return owners


def shared_with(owners: Sequence[set], participant: str) -> list[int]:
    """Per edge position: how many participants other than this one have an edge there."""
    return [len(o) - int(participant in o) for o in owners]


def scenes_before(scene_boundaries: frozenset[int], rows: int) -> list[int]:
    """Per edge position ``e``: the number of scene boundaries at edge positions 1..e.

    A scene boundary ``b`` lies between row ``b`` and row ``b + 1``, at edge position ``b + 1``.
    """
    if any(b < 0 or b > rows - 2 for b in scene_boundaries):
        raise ValueError("a scene boundary lies outside the part")
    out = [0] * (rows + 1)
    for e in range(1, rows + 1):
        out[e] = out[e - 1] + int((e - 1) in scene_boundaries)
    return out


def eligible_starts(
    span: Span,
    rows: int,
    shared: Sequence[int] | None = None,
    before: Sequence[int] | None = None,
) -> list[int]:
    """The starts at which a span of this length keeps what a reference holds fixed.

    ``shared`` (flat): both edges keep their number of sharing participants. ``before``
    (flat-scene): the span also keeps the number of scene boundaries strictly inside it. With
    neither, every start in the part. The span's own start always qualifies.
    """
    lo, hi = span
    n = hi - lo + 1
    if n > rows:
        raise ValueError("the span is longer than its part")
    out = []
    for s in range(rows - n + 1):
        if shared is not None and (
            shared[s] != shared[lo] or shared[s + n] != shared[hi + 1]
        ):
            continue
        if before is not None and (
            before[s + n - 1] - before[s] != before[hi] - before[lo]
        ):
            continue
        out.append(s)
    return out


# --------------------------------------------------------------------------------------------
# One dataset, seen one participant at a time against the others as recorded.
# --------------------------------------------------------------------------------------------


class View:
    """A prepared dataset with, for each participant and part, what the others fix."""

    def __init__(
        self,
        parts: Parts,
        scene_boundaries: Mapping[str, frozenset[int]] | None = None,
        rules: Sequence[str] = ("free", "flat"),
    ):
        self.parts = prepared(parts)
        self.participants = sorted({p for _, by in self.parts.values() for p in by})
        self.rules = tuple(rules)
        if "flat-scene" in self.rules and scene_boundaries is None:
            raise ValueError("the flat-scene reference needs scene boundaries")
        self.cells: dict[tuple[str, str], dict] = {}
        for part in sorted(self.parts):
            rows, by = self.parts[part]
            owners = edge_owners(by, rows)
            before = (
                scenes_before(scene_boundaries[part], rows)
                if scene_boundaries is not None
                else None
            )
            for participant in self.participants:
                spans = by.get(participant, [])
                rest = [s for p, ss in by.items() if p != participant for s in ss]
                shared = shared_with(owners, participant)
                starts = {}
                for rule in self.rules:
                    starts[rule] = [
                        eligible_starts(
                            span,
                            rows,
                            None if rule == "free" else shared,
                            before if rule == "flat-scene" else None,
                        )
                        for span in spans
                    ]
                self.cells[(participant, part)] = {
                    "rows": rows,
                    "spans": spans,
                    "others": Others(rest),
                    "values": strength(rest, rows),
                    "starts": starts,
                }

    def moved(self, rule: str, rng: random.Random) -> dict[tuple[str, str], list[Span]]:
        """Every participant's spans, each drawn to one of its eligible starts."""
        out = {}
        for key in sorted(self.cells):
            cell = self.cells[key]
            placed = []
            for (lo, hi), starts in zip(cell["spans"], cell["starts"][rule]):
                start = starts[rng.randrange(len(starts))]
                placed.append((start, start + hi - lo))
            out[key] = entering(placed)
        return out

    def dataset(self, spans: Mapping[tuple[str, str], Sequence[Span]]) -> dict:
        """Moved spans as a dataset of their own."""
        out = {}
        for part, (rows, _) in self.parts.items():
            out[part] = (
                rows,
                {p: list(spans[(p, part)]) for p in self.participants},
            )
        return out

    def statistics(
        self, spans: Mapping[tuple[str, str], Sequence[Span]] | None = None
    ) -> dict:
        """N1 and N2 of the recorded spans, or of ``spans`` judged against the recorded others."""
        total = [0, 0, 0.0]
        own: dict[str, list] = {p: [0, 0, 0.0] for p in self.participants}
        by_part: dict[str, list] = {part: [0, 0, 0.0] for part in self.parts}
        score: dict[str, list] = {p: [0.0, 0] for p in self.participants}
        part_score: dict[str, dict[str, list]] = {
            part: {p: [0.0, 0] for p in self.participants} for part in self.parts
        }
        nodes = measured = entered = same = 0
        own_same: dict[str, int] = {p: 0 for p in self.participants}
        for (participant, part), cell in self.cells.items():
            mine = cell["spans"] if spans is None else spans[(participant, part)]
            for span in mine:
                entered += 1
                nested, crossing, expected = cell["others"].against(span)
                alike = cell["others"].identical(span)
                same += alike
                own_same[participant] += alike
                for tally in (total, own[participant], by_part[part]):
                    tally[0] += nested
                    tally[1] += crossing
                    tally[2] += expected
                value = edge_over_interior(span, cell["values"], cell["rows"])
                if value is not None:
                    for tally in (score[participant], part_score[part][participant]):
                        tally[0] += value
                        tally[1] += 1
                node = is_node(span, cell["values"], cell["rows"])
                if node is not None:
                    measured += 1
                    nodes += int(node)
        return {
            "spans": entered,
            "n1": ratio(total),
            "n1ByParticipant": {p: one_sided(t) for p, t in sorted(own.items())},
            "n1ByPart": {part: ratio(t) for part, t in sorted(by_part.items())},
            "n2": _participant_mean(score),
            "n2ByPart": {
                part: _participant_mean(s) for part, s in sorted(part_score.items())
            },
            "nodeShare": {
                "fullyMeasured": measured,
                "nodes": nodes,
                "share": None if measured == 0 else nodes / measured,
            },
            "pairKinds": pair_kinds(total, same, halve=True),
            "pairKindsByParticipant": {
                p: pair_kinds(own[p], own_same[p], halve=False) for p in self.participants
            },
        }

    def starts_summary(self, rule: str) -> dict:
        """How much room a reference leaves: eligible starts per span, own start included."""
        counts = sorted(
            len(starts)
            for cell in self.cells.values()
            for starts in cell["starts"][rule]
        )
        if not counts:
            return {"spans": 0, "median": None, "shareWithOneStart": None}
        return {
            "spans": len(counts),
            "median": g.percentile(counts, 50.0),
            "shareWithOneStart": sum(1 for c in counts if c == 1) / len(counts),
        }


def _participant_mean(score: Mapping[str, Sequence[float]]) -> dict:
    """N2: the mean over participants of each participant's mean span score."""
    means = {p: (s / n if n else None) for p, (s, n) in sorted(score.items())}
    usable = [m for m in means.values() if m is not None]
    return {
        "byParticipant": means,
        "spansScored": {p: n for p, (_, n) in sorted(score.items())},
        "participantsScored": len(usable),
        "mean": sum(usable) / len(usable) if usable else None,
    }


# --------------------------------------------------------------------------------------------
# References and the rule.
# --------------------------------------------------------------------------------------------


def summary(values: Sequence[float | None], reps: int) -> dict | None:
    """Mean, 2.5th and 97.5th percentiles; ``None`` when under half the draws gave a value."""
    usable = [v for v in values if v is not None]
    if not usable or len(usable) * 2 < reps:
        return None
    return {
        "mean": sum(usable) / len(usable),
        "p025": g.percentile(usable, 2.5),
        "p975": g.percentile(usable, 97.5),
        "usable": len(usable),
    }


def _mean(values: Sequence[float | None], reps: int) -> float | None:
    """Mean of the draws; ``None`` when fewer than half of them gave a value."""
    usable = [v for v in values if v is not None]
    if not usable or len(usable) * 2 < reps:
        return None
    return sum(usable) / len(usable)


def reference(view: View, rule: str, reps: int, rng: random.Random) -> dict:
    """``reps`` draws of one reference: each participant's own N1 and N2, and pooled means."""
    n1: dict[str, list] = {p: [] for p in view.participants}
    n2: dict[str, list] = {p: [] for p in view.participants}
    pooled_n1, pooled_n2, share = [], [], []
    different: dict[str, list] = {p: [] for p in view.participants}
    kinds: dict[str, list] = {
        k: [] for k in ("identical", "properlyNested", "crossing", "crossingShareOfDifferent")
    }
    by_part: dict[str, list] = {part: [] for part in view.parts}
    n2_by_part: dict[str, list] = {part: [] for part in view.parts}
    for _ in range(reps):
        stats = view.statistics(view.moved(rule, rng))
        for p in view.participants:
            n1[p].append(stats["n1ByParticipant"][p]["ratio"])
            n2[p].append(stats["n2"]["byParticipant"][p])
            different[p].append(
                stats["pairKindsByParticipant"][p]["crossingShareOfDifferent"]
            )
        for kind, values in kinds.items():
            values.append(stats["pairKinds"][kind])
        pooled_n1.append(stats["n1"]["ratio"])
        pooled_n2.append(stats["n2"]["mean"])
        share.append(stats["nodeShare"]["share"])
        for part in view.parts:
            by_part[part].append(stats["n1ByPart"][part]["ratio"])
            n2_by_part[part].append(stats["n2ByPart"][part]["mean"])
    return {
        "reps": reps,
        "byParticipant": {
            p: {
                "n1": summary(n1[p], reps),
                "n2": summary(n2[p], reps),
                "crossingShareOfDifferent": summary(different[p], reps),
            }
            for p in view.participants
        },
        "pooledMean": {
            "pairKinds": {kind: _mean(values, reps) for kind, values in kinds.items()},
            "n1": _mean(pooled_n1, reps),
            "n2": _mean(pooled_n2, reps),
            "nodeShare": _mean(share, reps),
            "n1ByPart": {part: _mean(v, reps) for part, v in sorted(by_part.items())},
            "n2ByPart": {part: _mean(v, reps) for part, v in sorted(n2_by_part.items())},
        },
    }


def measurable(view: View) -> dict:
    """The ticket's test of whether the dataset can carry the measures at all."""
    holding = {}
    for part, (_, by) in sorted(view.parts.items()):
        holding[part] = sum(1 for spans in by.values() if len(spans) >= MIN_SPANS)
    pairs = view.statistics()["n1"]["pairs"]
    reasons = []
    for part, count in holding.items():
        if count < MIN_PARTICIPANTS:
            reasons.append(
                f"{part}: {count} participants hold {MIN_SPANS} or more entering spans"
            )
    if pairs < MIN_PAIRS:
        reasons.append(f"{pairs} overlapping pairs in all")
    return {
        "measurable": not reasons,
        "participantsHoldingEnough": holding,
        "overlappingPairs": pairs,
        "reasons": reasons,
    }


def _below(value: float | None, ref: dict | None) -> bool | None:
    return None if value is None or ref is None else value < ref["p025"]


def _above(value: float | None, ref: dict | None) -> bool | None:
    return None if value is None or ref is None else value > ref["p975"]


def outcome(n1_passes: Sequence[bool | None], n2_passes: Sequence[bool | None]) -> str:
    """The ticket's rule from each participant's two tests against one reference.

    A participant whose test cannot be computed has not passed it. When so few participants
    can be tested on a measure that "shown" is out of reach, nothing is concluded.
    """
    for passes in (n1_passes, n2_passes):
        if sum(1 for v in passes if v is not None) < PASSES_FOR_SHOWN:
            return "not computable"
    n1 = sum(1 for v in n1_passes if v)
    n2 = sum(1 for v in n2_passes if v)
    if n1 >= PASSES_FOR_SHOWN and n2 >= PASSES_FOR_SHOWN:
        return "shown"
    if n1 <= PASSES_FOR_NOT_SHOWN and n2 <= PASSES_FOR_NOT_SHOWN:
        return "not shown"
    return "mixed"


def too_tight(rule: str, median_starts: float | None) -> bool:
    """Does a reference leave its spans too little room to move? Never true of ``free``."""
    return rule != "free" and (median_starts is None or median_starts < MIN_STARTS)


def settled(result: str, tight: bool) -> str:
    """A tight reference moves spans little, which can hide nesting and cannot invent it.

    So it voids every outcome but "shown".
    """
    return "reference too tight" if tight and result != "shown" else result


def _over(value: float | None, mean: float | None) -> float | None:
    if value is None or mean is None or mean == 0:
        return None
    return value / mean


def participant_tests(observed: dict, ref: dict, participants: Sequence[str]) -> dict:
    """Each participant's recorded N1 and N2 against that participant's own draws."""
    tests = {}
    for p in participants:
        drawn = ref["byParticipant"][p]
        tests[p] = {
            "n1Below": _below(observed["n1ByParticipant"][p]["ratio"], drawn["n1"]),
            "n2Above": _above(observed["n2"]["byParticipant"][p], drawn["n2"]),
        }
    return tests


def different_pairs(observed: dict, ref: dict, participants: Sequence[str]) -> dict:
    """Added after the first run, without a verdict: the crossing test on non-identical pairs.

    For each participant, is the share of crossing pairs among their non-identical overlapping
    pairs below the 2.5th percentile of their own draws?
    """
    below = {
        p: _below(
            observed["pairKindsByParticipant"][p]["crossingShareOfDifferent"],
            ref["byParticipant"][p]["crossingShareOfDifferent"],
        )
        for p in participants
    }
    return {
        "belowOnDifferentPairs": below,
        "participantsBelowOnDifferentPairs": sum(1 for v in below.values() if v),
    }


def judge(
    parts: Parts,
    scene_boundaries: Mapping[str, frozenset[int]] | None,
    rules: Sequence[str],
    reps: int,
    seed: str,
) -> dict:
    """Everything the rule needs for one dataset: observed values, references, the outcome.

    ``rules`` are the references to draw. The rule is applied against every reference but
    ``free``, which is drawn for comparison only.
    """
    view = View(parts, scene_boundaries, rules)
    check = measurable(view)
    if not check["measurable"]:
        return {"measured": False, "reason": "; ".join(check["reasons"]), "check": check}
    observed = view.statistics()
    out = {
        "measured": True,
        "check": check,
        "participants": view.participants,
        "observed": observed,
        "references": {},
        "rule": {},
    }
    for rule in rules:
        ref = reference(view, rule, reps, random.Random(f"{seed}:{rule}"))
        ref["starts"] = view.starts_summary(rule)
        out["references"][rule] = ref
        tests = participant_tests(observed, ref, view.participants)
        tight = too_tight(rule, ref["starts"]["median"])
        n1_passes = [tests[p]["n1Below"] for p in view.participants]
        n2_passes = [tests[p]["n2Above"] for p in view.participants]
        out["rule"][rule] = {
            "byParticipant": tests,
            "n1Passes": sum(1 for v in n1_passes if v),
            "n2Passes": sum(1 for v in n2_passes if v),
            "referenceTooTight": tight,
            "outcome": settled(outcome(n1_passes, n2_passes), tight),
            "n1OverReferenceMean": _over(observed["n1"]["ratio"], ref["pooledMean"]["n1"]),
            "afterFirstRun": different_pairs(observed, ref, view.participants),
        }
    return out


# --------------------------------------------------------------------------------------------
# Controls: simulated datasets with a known answer, built from the records' span lengths.
# --------------------------------------------------------------------------------------------


def tree_nodes(rows: int, rng: random.Random) -> dict[int, list[Span]]:
    """The nodes of two rows or more of a random binary tree over a part, by length.

    Every boundary gets a distinct random strength; a node is a run of rows whose two edges are
    stronger than every boundary inside it, the part's ends being strongest.
    """
    if rows < 1:
        raise ValueError("a part has at least one row")
    rank = list(range(rows - 1))
    rng.shuffle(rank)
    nodes: dict[int, list[Span]] = defaultdict(list)
    stack = [(0, rows - 1)]
    while stack:
        lo, hi = stack.pop()
        if hi == lo:
            continue
        nodes[hi - lo + 1].append((lo, hi))
        cut = max(range(lo, hi), key=rank.__getitem__)
        stack.append((lo, cut))
        stack.append((cut + 1, hi))
    return dict(nodes)


def node_near(nodes: Mapping[int, Sequence[Span]], span: Span, rng: random.Random) -> Span:
    """The node of the span's length that starts nearest the span's own start.

    Without a node of that length, the nearest length that has one is used, shorter first. Ties
    in distance are drawn at random. Keeping each span near its place keeps the stretches that
    many participants cover, so a control overlaps as the given dataset does.
    """
    if not nodes:
        raise ValueError("the tree has no node of two rows or more")
    n = g.length(span)
    for distance in range(max(nodes) + n + 1):
        for m in (n - distance, n + distance):
            if m >= 2 and nodes.get(m):
                gap = min(abs(lo - span[0]) for lo, _ in nodes[m])
                nearest = [node for node in nodes[m] if abs(node[0] - span[0]) == gap]
                return nearest[rng.randrange(len(nearest))]
    raise ValueError("no node found")


def jitter(span: Span, rows: int, probability: float, rng: random.Random) -> Span:
    """Each edge moves one row, either way, with the given probability.

    A move that would leave the part or bring the span under two rows is not made.
    """
    lo, hi = span
    new_lo = lo + rng.choice((-1, 1)) if rng.random() < probability else lo
    new_hi = hi + rng.choice((-1, 1)) if rng.random() < probability else hi
    if new_lo < 0 or new_hi > rows - 1 or new_hi - new_lo + 1 < 2:
        return span
    return (new_lo, new_hi)


def tree_dataset(
    parts: Parts, rng: random.Random, shared: bool = True, noise: float = 0.0
) -> dict:
    """Every entering span replaced by the tree node of its length nearest its own place.

    ``shared``: one tree per part for all participants, else one per participant.
    """
    out = {}
    for part in sorted(parts):
        rows, by = parts[part]
        common = tree_nodes(rows, rng) if shared else None
        moved = {}
        for participant in sorted(by):
            nodes = common if common is not None else tree_nodes(rows, rng)
            spans = [node_near(nodes, span, rng) for span in entering(by[participant])]
            if noise:
                spans = [jitter(span, rows, noise, rng) for span in spans]
            moved[participant] = entering(spans)
        out[part] = (rows, moved)
    return out


def edge_weighted_dataset(parts: Parts, rng: random.Random) -> dict:
    """Every entering span moved to a start drawn in proportion to how used its new edges are.

    The weight of a start is ``(c_left + 0.5) * (c_right + 0.5)``, where ``c`` counts the
    participants of the given dataset with an edge at that position. Nothing constrains what the
    span contains, so the result has shared edges of graded popularity and no tree.
    """
    out = {}
    for part in sorted(parts):
        rows, by = parts[part]
        kept = {p: entering(s) for p, s in by.items()}
        used = [len(o) + 0.5 for o in edge_owners(kept, rows)]
        moved = {}
        for participant in sorted(kept):
            placed = []
            for lo, hi in kept[participant]:
                n = hi - lo + 1
                weights = [used[s] * used[s + n] for s in range(rows - n + 1)]
                start = rng.choices(range(rows - n + 1), weights=weights)[0]
                placed.append((start, start + n - 1))
            moved[participant] = entering(placed)
        out[part] = (rows, moved)
    return out


CONTROLS = ("tree", "noisy-tree", "separate-trees", "flat", "edges", "tree-edges")
FLAT_CONTROLS = ("flat", "edges", "tree-edges")
"""The controls with shared edges and nothing that nests: a "shown" on them is a false alarm."""
NOISE = 0.2


def control_dataset(kind: str, parts: Parts, rng: random.Random) -> dict:
    """One simulated dataset of the named control, built from the given dataset's spans."""
    if kind == "tree":
        return tree_dataset(parts, rng, shared=True)
    if kind == "noisy-tree":
        return tree_dataset(parts, rng, shared=True, noise=NOISE)
    if kind == "separate-trees":
        return tree_dataset(parts, rng, shared=False)
    if kind == "flat":
        view = View(parts, None, ("flat",))
        return view.dataset(view.moved("flat", rng))
    if kind == "edges":
        return edge_weighted_dataset(parts, rng)
    if kind == "tree-edges":
        # Edges as concentrated as a shared tree's, and nothing constraining what a span holds.
        return edge_weighted_dataset(tree_dataset(parts, rng, shared=True), rng)
    raise ValueError(f"unknown control {kind}")


def simulated(make, datasets: int, reps: int, stem: str) -> dict:
    """The rule against the flat reference on ``datasets`` simulated datasets.

    ``make`` builds one dataset from the generator seeded with ``stem``; dataset ``i`` is
    judged with the seed ``stem:i``.
    """
    rng = random.Random(stem)
    outcomes: dict[str, int] = defaultdict(int)
    passes: dict[str, list] = {"n1": [], "n2": []}
    kinds: dict[str, list] = {"identical": [], "crossing": []}
    n1, n2 = [], []
    for index in range(datasets):
        judged = judge(make(rng), None, ("flat",), reps, f"{stem}:{index}")
        if not judged["measured"]:
            outcomes["not measurable"] += 1
            continue
        outcomes[judged["rule"]["flat"]["outcome"]] += 1
        passes["n1"].append(judged["rule"]["flat"]["n1Passes"])
        passes["n2"].append(judged["rule"]["flat"]["n2Passes"])
        n1.append(judged["observed"]["n1"]["ratio"])
        n2.append(judged["observed"]["n2"]["mean"])
        for kind, values in kinds.items():
            values.append(judged["observed"]["pairKinds"][kind])
    usable_n1 = [v for v in n1 if v is not None]
    usable_n2 = [v for v in n2 if v is not None]
    return {
        "datasets": datasets,
        "reps": reps,
        "outcomes": dict(sorted(outcomes.items())),
        # Added after the first run on the records, to read a "mixed" against: how many
        # participants passed each measure in every simulated dataset.
        "participantsPassing": {k: list(v) for k, v in sorted(passes.items())},
        "meanParticipantsPassing": {
            k: (sum(v) / len(v) if v else None) for k, v in sorted(passes.items())
        },
        "meanN1": sum(usable_n1) / len(usable_n1) if usable_n1 else None,
        "meanN2": sum(usable_n2) / len(usable_n2) if usable_n2 else None,
        # Added after the review of the first results.
        "meanPairKinds": {k: (sum(v) / len(v) if v else None) for k, v in sorted(kinds.items())},
    }


def controls(parts: Parts, datasets: int, reps: int, seed: str) -> dict:
    """The rule's outcome on simulated datasets of each control, against the flat reference."""
    return {
        kind: simulated(
            lambda rng, kind=kind: control_dataset(kind, parts, rng),
            datasets,
            reps,
            f"{seed}:control:{kind}",
        )
        for kind in CONTROLS
    }


NOISE_SWEEP = (0.3, 0.4, 0.5, 0.7)
"""Noise levels above the fixed control's 0.2, tried after the review. They carry no verdict."""


def noise_sweep(parts: Parts, levels: Sequence[float], datasets: int, reps: int, seed: str) -> dict:
    """Added after the review: the shared-tree control with more of its edges moved.

    The fixed test has one noise level, so on its own it excludes a shared tree only at that
    level. This shows what the rule and the two measures do as the noise grows.
    """
    return {
        str(level): simulated(
            lambda rng, level=level: tree_dataset(parts, rng, shared=True, noise=level),
            datasets,
            reps,
            f"{seed}:noise:{level}",
        )
        for level in levels
    }


def edges_moved(
    parts: Parts, levels: Sequence[float], datasets: int, seed: str
) -> dict:
    """Added after the second review: the share of span edges a noise level really moves.

    A noise level is the chance that ``jitter`` tries to move an edge. A move that would leave
    the part or bring the span under two rows is refused, so fewer edges move than are tried,
    and fewest among short spans. Counted over ``datasets`` shared trees a level, on the spans
    ``tree_dataset`` jitters: every entering span's node, before spans that end up equal are
    counted once. The generator is this function's own.
    """
    out = {}
    for level in levels:
        rng = random.Random(f"{seed}:moved:{level}")
        edges = moved = 0
        for _ in range(datasets):
            for part in sorted(parts):
                rows, by = parts[part]
                nodes = tree_nodes(rows, rng)
                for participant in sorted(by):
                    for span in entering(by[participant]):
                        node = node_near(nodes, span, rng)
                        after = jitter(node, rows, level, rng)
                        edges += 2
                        moved += int(after[0] != node[0]) + int(after[1] != node[1])
        out[str(level)] = {
            "edges": edges,
            "moved": moved,
            "share": None if edges == 0 else moved / edges,
        }
    return out


def other_seeds(
    parts: Parts,
    scene_boundaries: Mapping[str, frozenset[int]] | None,
    rules: Sequence[str],
    reps: int,
    seeds: Sequence[str],
) -> dict:
    """Added after the review: the rule on the same dataset with other seeds for the draws.

    A participant close to a percentile passes with one seed and not with another, so the
    counts of participants passing are not exact. ``None`` for a dataset that is not measurable.
    """
    out = {}
    for seed in seeds:
        judged = judge(parts, scene_boundaries, rules, reps, seed)
        if not judged["measured"]:
            out[seed] = None
            continue
        out[seed] = {
            rule: {
                "n1Passes": verdict["n1Passes"],
                "n2Passes": verdict["n2Passes"],
                "outcome": verdict["outcome"],
                "participantsBelowOnDifferentPairs": verdict["afterFirstRun"][
                    "participantsBelowOnDifferentPairs"
                ],
            }
            for rule, verdict in judged["rule"].items()
        }
    return out


TREE_SHOWN_SHARE = 0.8
FALSE_ALARM_SHARE = 0.1
"""The ticket's 16 of 20 and 2 of 20, as shares of the simulated datasets."""


def reading(result: dict, control_results: dict | None) -> dict:
    """The rule's outcome for a dataset, qualified by what the rule did on the controls.

    A "not shown" is uninformative when the rule misses a shared tree too often; a "shown" is
    unreliable when it fires too often on a flat control.
    """
    if not result["measured"]:
        return {"outcome": "not measurable", "reason": result["reason"]}
    flat = result["rule"]["flat"]
    out = {
        "outcome": flat["outcome"],
        "qualified": flat["outcome"],
        "n1Passes": flat["n1Passes"],
        "n2Passes": flat["n2Passes"],
        "n1OverFlatMean": flat["n1OverReferenceMean"],
        "againstFlatScene": result["rule"].get("flat-scene", {}).get("outcome"),
    }
    if control_results is None:
        return out
    tree = control_results["tree"]
    tree_share = tree["outcomes"].get("shown", 0) / tree["datasets"]
    alarms = {
        kind: control_results[kind]["outcomes"].get("shown", 0)
        / control_results[kind]["datasets"]
        for kind in FLAT_CONTROLS
    }
    informative = tree_share >= TREE_SHOWN_SHARE
    reliable = all(share <= FALSE_ALARM_SHARE for share in alarms.values())
    if flat["outcome"] == "not shown" and not informative:
        out["qualified"] = "not shown, uninformative"
    if flat["outcome"] == "shown" and not reliable:
        out["qualified"] = "shown, unreliable"
    observed = result["observed"]["n2"]["mean"]
    flat_mean = result["references"]["flat"]["pooledMean"]["n2"]
    tree_mean = tree["meanN2"]
    position = None
    if None not in (observed, flat_mean, tree_mean) and tree_mean != flat_mean:
        position = (observed - flat_mean) / (tree_mean - flat_mean)
    out.update(
        {
            "treeControlShownShare": tree_share,
            "flatControlShownShare": alarms,
            "notShownWouldBeInformative": informative,
            "shownWouldBeReliable": reliable,
            "n2BetweenFlatAndTree": position,
        }
    )
    return out


# --------------------------------------------------------------------------------------------
# Reported without a verdict.
# --------------------------------------------------------------------------------------------


def separation(values: Sequence[float | None], marked: frozenset[int]) -> dict:
    """How well strength tells marked boundaries from the rest.

    ``auc`` is the chance that a marked boundary is stronger than an unmarked one, a tie counting
    one half, over measured boundaries; ``None`` when either side has none.
    """
    inside = [v for b, v in enumerate(values) if v is not None and b in marked]
    outside = [v for b, v in enumerate(values) if v is not None and b not in marked]
    if not inside or not outside:
        return {"marked": len(inside), "unmarked": len(outside), "auc": None}
    wins = 0.0
    for a in inside:
        for b in outside:
            wins += 1.0 if a > b else 0.5 if a == b else 0.0
    return {
        "marked": len(inside),
        "unmarked": len(outside),
        "auc": wins / (len(inside) * len(outside)),
    }


def split_half(parts: Parts) -> dict | None:
    """Rank agreement of the strength profile between halves of the participants, within parts.

    Every split of the participants into two halves is used, a part at a time, over boundaries
    measured in both halves. ``None`` when no split of any part gives a correlation.
    """
    data = prepared(parts)
    participants = sorted({p for _, by in data.values() for p in by})
    half = len(participants) // 2
    if half == 0:
        return None
    firsts = list(itertools.combinations(participants, half))
    if len(participants) % 2 == 0:
        firsts = [f for f in firsts if participants[0] in f]
    values = []
    for first in firsts:
        chosen = set(first)
        for part in sorted(data):
            rows, by = data[part]
            a = strength([s for p, ss in by.items() if p in chosen for s in ss], rows)
            b = strength(
                [s for p, ss in by.items() if p not in chosen for s in ss], rows
            )
            both = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
            rho = g.spearman([x for x, _ in both], [y for _, y in both])
            if rho is not None:
                values.append(rho)
    if not values:
        return None
    return {"correlations": len(values), "meanRho": sum(values) / len(values)}


def split_half_free(parts: Parts, reps: int, rng: random.Random) -> dict | None:
    """Split-half agreement after every span is moved to a uniformly random start in its part."""
    data = prepared(parts)
    values = []
    for _ in range(reps):
        moved = g.replaced(data, rng)
        result = split_half(moved)
        values.append(None if result is None else result["meanRho"])
    return summary(values, reps)


LENGTH_BINS = (
    (2, 2, "2"),
    (3, 5, "3-5"),
    (6, 10, "6-10"),
    (11, 20, "11-20"),
    (21, None, "over 20"),
)


def description(parts: Parts) -> dict:
    """Counts only: entering spans per participant and part, and their lengths in bins."""
    data = prepared(parts)
    lengths = [g.length(s) for _, by in data.values() for ss in by.values() for s in ss]
    bins = {
        label: sum(1 for n in lengths if n >= lo and (hi is None or n <= hi))
        for lo, hi, label in LENGTH_BINS
    }
    return {
        "enteringSpans": {
            part: {p: len(ss) for p, ss in sorted(by.items())}
            for part, (_, by) in sorted(data.items())
        },
        "rows": {part: rows for part, (rows, _) in sorted(data.items())},
        "total": len(lengths),
        "lengths": bins,
        "longest": max(lengths) if lengths else None,
        "meanLength": sum(lengths) / len(lengths) if lengths else None,
    }
