"""Shared accuracy measures for the Sherlock and FilmFestival scene scorers.

Plan: docs/plans/2026-12-11-mapping-accuracy-plan.md, steps 1 and 6. Two tools use this module:
`compare_sherlock.py score|compare-runs` and `ff_score.py accuracy|compare-accuracy`. Each reads
its own study's inputs, declares the expected rows, and hands this module one record per scored
unit. Nothing here reads recall text, and nothing here prints it.

Cohorts. A cohort file (schema `storymodel4s.accuracy.cohort/v1`, see `cohorts/`) lists every
development participant of one dataset, the ones that cannot be scored with the reason, and a
fixed split into a tuning side and a checking side. The split is recomputed from its rule on
every load and must equal the stored lists:

    rank(id) = sha256(utf8(salt + ":" + id)) as lowercase hex
    the scored participants sorted by rank; the first floor(n / 2) are the checking side and the
    rest the tuning side; participants that cannot be scored are put on the tuning side.

A split is by participant, so each person's sessions stay together. The six reserved Sherlock
participants are refused in any cohort.

Rows. Every expected row must appear exactly once. `reconcile` reports omitted, duplicated and
unexpected rows; any of them refuses the run. A row that is present but holds no valid scene
answer is a failed unit: it is scored as wrong and counted by reason, never dropped.

Measures, per scored unit. `p` is the predicted onset scene (the first scene of the predicted
scene set), `T` the exact targets (Sherlock: the gold scene at the unit's onset; FilmFestival:
the utterance's reference scene set), and `S` the span targets (Sherlock: every gold scene whose
interval overlaps the unit's span, including the onset scene; FilmFestival: the reference set, so
span-aware equals exact there).
- exact: p is in T.
- within_one: p is in T, or a neighbour of p (the scene immediately before or after it) is in T.
- span_aware: p is in S.
- scene set: with P the predicted set, `set_overlap` (P meets S), `set_equal` (P equals S),
  `excess` (|P - S|, scenes named outside the span targets) and `gold_covered` (|P & S| / |S|).
  A broad answer earns overlap credit only beside its excess count.
Each binary measure is reported pooled (over units), as the participant average (the mean of
per-participant rates) and for each participant.

Coverage. Units are ranked by a score, highest first. The default score is the probability the
mapper's own alternatives give its chosen scene (0.0 when the chosen scene is not among them); the
other choice is the raw confidence. A unit with no score (no scene answer, or no usable
alternatives or confidence) ranks after every scored unit. Ties are broken by recall order: the
unit's position in its recall, then participant, then session. At coverage f the first
floor(f * N) units are kept and their exact agreement is reported. Observed exact agreement is
also reported by score band.

Comparison. Two runs over the same expected rows give, per measure, the participant-average and
pooled change, each participant's change, and the number of participants whose exact agreement
fell. A paired bootstrap over participants and a sign test are reported as decision aids only.
"""

import hashlib
import json
import math
import random

COHORT_SCHEMA = "storymodel4s.accuracy.cohort/v1"
REPORT_SCHEMA = "storymodel4s.accuracy.report/v1"
COMPARISON_SCHEMA = "storymodel4s.accuracy.comparison/v1"
RESERVED_SHERLOCK = frozenset(("NN01", "NN02", "NN09", "NN10", "NN12", "NN14"))
SIDES = ("all", "tuning", "checking")
MEASURES = ("exact", "within_one", "span_aware", "set_overlap", "set_equal")
COVERAGES = (0.5, 0.8)
BANDS = ((0.0, 0.5), (0.5, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.0))
RANKINGS = ("alternative-probability", "confidence")
SPLIT_RULE = [
    "rank(id) = sha256(utf8(salt + ':' + id)) as lowercase hex",
    "scored participants sorted by rank; the first floor(n/2) are the checking side",
    "the remaining scored participants are the tuning side",
    "participants that cannot be scored are put on the tuning side",
]
TIE_RULE = (
    "score descending; units with no score last; ties by recall position ascending, then "
    "participant, then session; the first floor(f*N) units are kept at coverage f"
)
BOOTSTRAP_DRAWS = 5000
BOOTSTRAP_SEED = 20261211
DECISION_AID = "decision aid only: a participant-level resample, not a 95% guarantee"


class AccuracyError(ValueError):
    pass


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


# --- cohorts and the split -------------------------------------------------------------------


def split_rank(salt, participant):
    return hashlib.sha256(f"{salt}:{participant}".encode("utf-8")).hexdigest()


def draw_split(salt, scored, unscored=()):
    """{"checking": [...], "tuning": [...]}, each sorted, by the rule in the module text."""
    ranked = sorted(scored, key=lambda p: (split_rank(salt, p), p))
    half = len(ranked) // 2
    return {
        "checking": sorted(ranked[:half]),
        "tuning": sorted(ranked[half:] + list(unscored)),
    }


def check_cohort(cohort):
    """Refuse a cohort that is malformed, names a reserved participant, or whose split is not
    the one its rule draws. Returns the cohort."""
    if not isinstance(cohort, dict) or cohort.get("schema") != COHORT_SCHEMA:
        raise AccuracyError(f"not a {COHORT_SCHEMA} document")
    participants = cohort.get("participants")
    unscored = cohort.get("unscored", {})
    sessions = cohort.get("sessions")
    if (
        not isinstance(participants, list)
        or not participants
        or not all(isinstance(p, str) and p for p in participants)
    ):
        raise AccuracyError("the cohort lists no participants")
    if len(set(participants)) != len(participants):
        raise AccuracyError("the cohort lists a participant twice")
    if cohort.get("dataset") == "sherlock" and RESERVED_SHERLOCK & set(participants):
        raise AccuracyError("the cohort names a reserved Sherlock participant")
    if not isinstance(unscored, dict) or not set(unscored) <= set(participants):
        raise AccuracyError("unscored participants must be listed participants")
    scored = [p for p in participants if p not in unscored]
    if not isinstance(sessions, dict) or set(sessions) != set(scored):
        raise AccuracyError(
            "the cohort must give the sessions of every scored participant"
        )
    for p in scored:
        if not isinstance(sessions[p], list) or not sessions[p]:
            raise AccuracyError(f"no sessions for {p}")
        if len(set(sessions[p])) != len(sessions[p]):
            raise AccuracyError(f"a session is listed twice for {p}")
    split = cohort.get("split")
    if not isinstance(split, dict) or not isinstance(split.get("salt"), str):
        raise AccuracyError("the cohort records no split")
    if split.get("rule") != SPLIT_RULE:
        raise AccuracyError("the cohort's split rule is not this module's rule")
    drawn = draw_split(split["salt"], scored, list(unscored))
    if (
        split.get("checking") != drawn["checking"]
        or split.get("tuning") != drawn["tuning"]
    ):
        raise AccuracyError("the recorded split is not the one its rule draws")
    return cohort


def load_cohort(path):
    with open(path, encoding="utf-8") as handle:
        return check_cohort(json.load(handle))


def side_arguments(parser):
    parser.allow_abbrev = False
    parser.add_argument("--side", choices=SIDES, default="tuning")
    parser.add_argument(
        "--acknowledge-checking",
        action="store_true",
        help="required for checking and all, including comparisons",
    )


def check_side(args):
    if args.side != "tuning" and not args.acknowledge_checking:
        raise AccuracyError(f"--side {args.side} requires --acknowledge-checking")


def expected_sessions(cohort, side="tuning", session=None):
    """{participant: [sessions]} for the scored participants on one side.

    `session`, when given, keeps only that session (a participant without it is left out).
    """
    if side not in SIDES:
        raise AccuracyError(f"side must be one of {SIDES}")
    keep = set(cohort["participants"]) if side == "all" else set(cohort["split"][side])
    out = {}
    for p in sorted(cohort["sessions"]):
        if p not in keep:
            continue
        chosen = [s for s in cohort["sessions"][p] if session is None or s == session]
        if chosen:
            out[p] = chosen
    if not out:
        raise AccuracyError("no scored participant-session on this side")
    return out


def cohort_receipt(cohort, side, session, path_sha256=None):
    return {
        "name": cohort.get("name"),
        "dataset": cohort.get("dataset"),
        "side": side,
        "session": session,
        "unscored": dict(sorted(cohort.get("unscored", {}).items())),
        "split_salt": cohort["split"]["salt"],
        "split_sizes": {k: len(cohort["split"][k]) for k in ("tuning", "checking")},
        "file_sha256": path_sha256,
    }


# --- exactly once ----------------------------------------------------------------------------


def reconcile(expected, observed):
    """Compare expected row keys with the observed ones (a list that may repeat).

    Returns {"expected", "observed", "omitted", "duplicated", "unexpected", "complete"}; the three
    lists hold keys only and are sorted.
    """
    expected = set(expected)
    counts = {}
    for key in observed:
        counts[key] = counts.get(key, 0) + 1
    return {
        "expected": len(expected),
        "observed": len(observed),
        "omitted": sorted(expected - set(counts)),
        "duplicated": sorted(k for k, n in counts.items() if n > 1),
        "unexpected": sorted(k for k in counts if k not in expected),
        "complete": expected == set(counts) and all(n == 1 for n in counts.values()),
    }


def require_complete(reconciliation, what="rows"):
    if not reconciliation["complete"]:
        parts = [
            f"{len(reconciliation[k])} {k}"
            for k in ("omitted", "duplicated", "unexpected")
            if reconciliation[k]
        ]
        first = next(
            reconciliation[k][0]
            for k in ("omitted", "duplicated", "unexpected")
            if reconciliation[k]
        )
        raise AccuracyError(
            f"{what} are not each present exactly once: {', '.join(parts)}; "
            f"first {first}"
        )


# --- per-unit measures -----------------------------------------------------------------------


def chosen_probability(scene, alternatives):
    """The probability the alternatives give `scene`: None if they are unusable, 0.0 if absent."""
    if scene is None or not isinstance(alternatives, list) or not alternatives:
        return None
    total = None
    for pair in alternatives:
        if not (
            isinstance(pair, list)
            and len(pair) == 2
            and is_int(pair[0])
            and is_number(pair[1])
            and 0.0 <= pair[1] <= 1.0
        ):
            return None
        if pair[0] == scene:
            total = pair[1] if total is None else max(total, pair[1])
    return 0.0 if total is None else float(total)


def ranking_score(ranking, scene, alternatives, confidence):
    if ranking not in RANKINGS:
        raise AccuracyError(f"ranking must be one of {RANKINGS}")
    if scene is None:
        return None
    if ranking == "alternative-probability":
        return chosen_probability(scene, alternatives)
    return (
        float(confidence)
        if is_number(confidence) and 0.0 <= confidence <= 1.0
        else None
    )


def unit(
    participant,
    session,
    position,
    predicted,
    exact_targets,
    span_targets,
    kind,
    score,
    reason=None,
    neighbours=(),
):
    """One scored unit with its flags. `predicted` is the predicted scene set, onset first."""
    predicted = tuple(predicted)
    exact_targets, span_targets = frozenset(exact_targets), frozenset(span_targets)
    if not exact_targets or not exact_targets <= span_targets:
        raise AccuracyError(
            f"{participant} {session} {position}: targets are not nested"
        )
    if len(set(predicted)) != len(predicted):
        raise AccuracyError(
            f"{participant} {session} {position}: a predicted scene repeats"
        )
    onset = predicted[0] if predicted else None
    chosen = set(predicted)
    flags = {
        "exact": onset is not None and onset in exact_targets,
        "within_one": onset is not None
        and (onset in exact_targets or any(n in exact_targets for n in neighbours)),
        "span_aware": onset is not None and onset in span_targets,
        "set_overlap": bool(chosen & span_targets),
        "set_equal": chosen == span_targets,
    }
    return {
        "participant": participant,
        "session": session,
        "position": position,
        "kind": kind,
        "reason": reason,
        "predicted": list(predicted),
        "flags": flags,
        "excess": len(chosen - span_targets),
        "gold_covered": len(chosen & span_targets) / len(span_targets),
        "span_scenes": len(span_targets),
        "exact_targets": sorted(exact_targets),
        "span_targets": sorted(span_targets),
        "score": score,
    }


# --- summaries -------------------------------------------------------------------------------


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def rate(flags):
    flags = list(flags)
    return {
        "n": len(flags),
        "hits": sum(1 for f in flags if f),
        "rate": mean(1.0 if f else 0.0 for f in flags),
    }


def by_participant(records):
    groups = {}
    for r in records:
        groups.setdefault(r["participant"], []).append(r)
    return dict(sorted(groups.items()))


def measure(records, key):
    groups = by_participant(records)
    per = {p: rate(r["flags"][key] for r in rs) for p, rs in groups.items()}
    return {
        "pooled": rate(r["flags"][key] for r in records),
        "participant_average": mean(v["rate"] for v in per.values() if v["n"]),
        "participants": len(per),
        "by_participant": per,
    }


def rank_key(record):
    score = record["score"]
    return (
        score is None,
        -(score if score is not None else 0.0),
        record["position"],
        record["participant"],
        record["session"],
    )


def coverage(records, fractions=COVERAGES):
    ordered = sorted(records, key=rank_key)
    out = {}
    for f in fractions:
        k = math.floor(f * len(ordered))
        kept = ordered[:k]
        out[f"{f:.2f}"] = {
            "kept": k,
            "of": len(ordered),
            "exact": rate(r["flags"]["exact"] for r in kept),
            "tied_at_cut": sum(r["score"] == kept[-1]["score"] for r in ordered)
            if k
            else 0,
            "tied_kept": sum(r["score"] == kept[-1]["score"] for r in kept) if k else 0,
            "lowest_kept_score": kept[-1]["score"] if kept else None,
        }
    return out


def bands(records):
    out = []
    for lo, hi in BANDS:
        last = hi == BANDS[-1][1]
        inside = [
            r
            for r in records
            if r["score"] is not None
            and lo <= r["score"]
            and (r["score"] < hi or (last and r["score"] <= hi))
        ]
        out.append(
            {
                "band": f"[{lo},{hi}{']' if last else ')'}",
                "exact": rate(r["flags"]["exact"] for r in inside),
            }
        )
    out.append(
        {
            "band": "no score",
            "exact": rate(r["flags"]["exact"] for r in records if r["score"] is None),
        }
    )
    return out


def summarise(records, ranking):
    if not records:
        raise AccuracyError("no scored units")
    kinds, reasons = {}, {}
    for r in records:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        if r["kind"] == "failed":
            reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
    excess = {
        "total": sum(r["excess"] for r in records),
        "units_with_excess": sum(1 for r in records if r["excess"]),
        "mean_per_unit": mean(r["excess"] for r in records),
        "by_participant": {
            p: sum(r["excess"] for r in rs) for p, rs in by_participant(records).items()
        },
    }
    return {
        "units": len(records),
        "participants": sorted(by_participant(records)),
        "prediction_kinds": dict(sorted(kinds.items())),
        "failure_reasons": dict(sorted(reasons.items())),
        "measures": {key: measure(records, key) for key in MEASURES},
        "scene_set": {
            "excess_scenes": excess,
            "predicted_multi": sum(len(r["predicted"]) > 1 for r in records),
            "gold_covered_mean": mean(r["gold_covered"] for r in records),
            "multi_scene_units": sum(1 for r in records if r["span_scenes"] > 1),
        },
        "ranking": ranking,
        "tie_rule": TIE_RULE,
        "coverage": coverage(records),
        "score_bands": bands(records),
        "units_without_score": sum(1 for r in records if r["score"] is None),
    }


def headline(summary):
    """Short lines of the key figures, ids and numbers only."""

    def pct(x):
        return "n/a" if x is None else f"{100 * x:.2f}%"

    lines = []
    for key in ("exact", "within_one", "span_aware"):
        m = summary["measures"][key]
        lines.append(
            f"{key}: pooled {pct(m['pooled']['rate'])} ({m['pooled']['hits']}/{m['pooled']['n']}),"
            f" participant average {pct(m['participant_average'])} over {m['participants']}"
        )
    for f, c in summary["coverage"].items():
        lines.append(
            f"coverage {f}: exact {pct(c['exact']['rate'])} on {c['kept']}/{c['of']}"
        )
    lines.append(f"excess scenes: {summary['scene_set']['excess_scenes']['total']}")
    if not summary["scene_set"]["predicted_multi"]:
        lines.append("Single-scene predictions only. Set overlap equals span-aware.")
    return lines


# --- comparison ------------------------------------------------------------------------------


def sign_test(better, worse):
    """Exact two-sided binomial p for `better` against `worse` (ties left out)."""
    n = better + worse
    if n == 0:
        return None
    k = min(better, worse)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


def paired_bootstrap(changes, draws=BOOTSTRAP_DRAWS, seed=BOOTSTRAP_SEED):
    values = [changes[p] for p in sorted(changes)]
    if len(values) < 2:
        return None
    rng = random.Random(seed)
    means = sorted(
        mean(values[rng.randrange(len(values))] for _ in values) for _ in range(draws)
    )
    lo, hi = int(0.025 * draws), int(0.975 * draws) - 1
    return {
        "interval95": [means[lo], means[hi]],
        "share_of_draws_above_zero": sum(1 for m in means if m > 0) / draws,
        "draws": draws,
        "seed": seed,
        "note": DECISION_AID,
    }


def paired_changes(pairs):
    """Count primary-choice changes. An added mention is not a change of opening."""
    pairs = list(pairs)

    def primary(r):
        return (r["kind"], r["predicted"][:1], r.get("film_only"))

    def hit(r):
        return r["flags"]["exact"]

    return {
        "units": len(pairs),
        "incumbent_hits": sum(hit(a) for a, _ in pairs),
        "challenger_hits": sum(hit(b) for _, b in pairs),
        "corrections": sum(not hit(a) and hit(b) for a, b in pairs),
        "regressions": sum(hit(a) and not hit(b) for a, b in pairs),
        "wrong_to_wrong": sum(
            not hit(a) and not hit(b) and primary(a) != primary(b) for a, b in pairs
        ),
        "right_to_right": sum(
            hit(a) and hit(b) and primary(a) != primary(b) for a, b in pairs
        ),
    }


def compare(incumbent, challenger, ranking):
    """Compare two record lists over the same rows. Returns the comparison report."""

    def keyed(records):
        out = {}
        for r in records:
            key = (r["participant"], r["session"], r["position"])
            if key in out:
                raise AccuracyError(f"a scored unit appears twice: {key}")
            out[key] = r
        return out

    a, b = keyed(incumbent), keyed(challenger)
    if set(a) != set(b):
        diff = sorted(set(a) ^ set(b))
        raise AccuracyError(
            f"the runs do not score the same units: {len(diff)} differ, "
            f"first {diff[0]}"
        )
    for key in a:
        if any(a[key][k] != b[key][k] for k in ("exact_targets", "span_targets")):
            raise AccuracyError(f"the runs do not share their targets at {key}")
    sa, sb = summarise(incumbent, ranking), summarise(challenger, ranking)
    out = {
        "measures": {},
        **paired_changes((a[k], b[k]) for k in a),
    }
    for key in MEASURES:
        ma, mb = sa["measures"][key], sb["measures"][key]
        per = {}
        for p in ma["by_participant"]:
            ra, rb = ma["by_participant"][p]["rate"], mb["by_participant"][p]["rate"]
            per[p] = {"incumbent": ra, "challenger": rb, "change": rb - ra}
        out["measures"][key] = {
            "pooled": {
                "incumbent": ma["pooled"]["rate"],
                "challenger": mb["pooled"]["rate"],
                "change": mb["pooled"]["rate"] - ma["pooled"]["rate"],
            },
            "participant_average": {
                "incumbent": ma["participant_average"],
                "challenger": mb["participant_average"],
                "change": mb["participant_average"] - ma["participant_average"],
            },
            "by_participant": per,
        }
    exact = out["measures"]["exact"]["by_participant"]
    changes = {p: v["change"] for p, v in exact.items()}
    better = sum(1 for c in changes.values() if c > 0)
    worse = sum(1 for c in changes.values() if c < 0)
    out["participants_worse"] = worse
    out["participants_better"] = better
    out["participants_unchanged"] = len(changes) - better - worse
    out["worse_participants"] = sorted(p for p, c in changes.items() if c < 0)
    out["coverage"] = {
        f: {
            "incumbent": sa["coverage"][f]["exact"]["rate"],
            "challenger": sb["coverage"][f]["exact"]["rate"],
            "change": sb["coverage"][f]["exact"]["rate"]
            - sa["coverage"][f]["exact"]["rate"]
            if sa["coverage"][f]["kept"]
            else None,
        }
        for f in sa["coverage"]
    }
    out["excess_scenes"] = {
        "incumbent": sa["scene_set"]["excess_scenes"]["total"],
        "challenger": sb["scene_set"]["excess_scenes"]["total"],
    }
    out["decision_aids"] = {
        "note": DECISION_AID,
        "exact_participant_average_bootstrap": paired_bootstrap(changes),
        "exact_sign_test": {
            "better": better,
            "worse": worse,
            "p_two_sided": sign_test(better, worse),
        },
    }
    out["ranking"] = ranking
    out["tie_rule"] = TIE_RULE
    out["incumbent"] = sa
    out["challenger"] = sb
    return out


def comparison_headline(report):
    def pts(x):
        return "n/a" if x is None else f"{100 * x:+.2f} pts"

    lines = []
    for key in ("exact", "within_one", "span_aware"):
        m = report["measures"][key]
        lines.append(
            f"{key}: participant average {pts(m['participant_average']['change'])}, "
            f"pooled {pts(m['pooled']['change'])}"
        )
    for f, c in report["coverage"].items():
        lines.append(f"coverage {f}: exact {pts(c['change'])}")
    lines.append(
        f"participants worse on exact: {report['participants_worse']} "
        f"(better {report['participants_better']}, "
        f"unchanged {report['participants_unchanged']})"
    )
    return lines


def write_new(path, value):
    """Write JSON to a path that must not exist."""
    with open(path, "x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=1, sort_keys=True)
        handle.write("\n")
