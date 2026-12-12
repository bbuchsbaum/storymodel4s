"""Paired development diagnostics and the fixed cross-film selection rule.

Only the scorers see a reference film or endpoint. The selector receives one row
per scored unit, with all arms present. It never takes whole-session estimates.
All decisions use exact rational differences, including ties at zero.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "filmfestival")]
import accuracy as ac  # noqa: E402

BASE = "incumbent"
VARIANTS = ("first", "uncertain", "full")
STUDIES = ("sherlock", "filmfestival")


@dataclass(frozen=True)
class Paired:
    """A complete primary-endpoint observation, never an unscored exclusion."""

    study: str
    person: str
    session: str
    position: int
    film: int
    hits: dict[str, bool]
    second: frozenset[str]

    def delta(self, policy):
        return self.hits[policy] - self.hits[BASE]

    @property
    def key(self):
        return self.study, self.person, self.session, self.position


def grouped(rows, key):
    result = defaultdict(list)
    for row in rows:
        result[key(row)].append(row)
    return dict(sorted(result.items()))


def mean(values):
    values = list(values)
    return sum(values, Fraction(0)) / len(values) if values else None


def gain(rows, policy):
    """Participant-average change. A person with no eligible rows has no mean."""
    people = grouped(rows, lambda r: r.person)
    return mean(mean(r.delta(policy) for r in group) for group in people.values())


def select(rows):
    """One choice rule, unchanged in every fold. No tuning tie is left to floats."""
    split = grouped(rows, lambda r: r.study)
    films = grouped(split.get("filmfestival", ()), lambda r: r.film)
    results, candidates = {}, []
    for i, policy in enumerate(VARIANTS):
        changes = {s: gain(split.get(s, ()), policy) for s in STUDIES}
        film_gains = sorted(gain(group, policy) for group in films.values())
        trimmed = mean(film_gains[:-1])
        reads = sum(policy in r.second for r in rows)
        passes = all(x is not None and x > 0 for x in (*changes.values(), trimmed))
        results[policy] = {
            "participant_change": {
                s: float(d) if d is not None else None for s, d in changes.items()
            },
            "film_mean_without_best": None if trimmed is None else float(trimmed),
            "second_reads": reads,
            "eligible": passes,
        }
        if passes:
            candidates.append((min(changes.values()), -reads, -i, policy))
    return {"choice": max(candidates)[-1] if candidates else BASE, "variants": results}


def cell(rows, policy, people):
    groups = grouped(rows, lambda r: r.person)
    return {
        "n": len(rows),
        "people": len(groups),
        "missing": sorted(set(people) - groups.keys()),
        "by_participant": {
            p: {"n": len(group), "net": sum(x.delta(policy) for x in group)}
            for p, group in groups.items()
        },
        "change": float(gain(rows, policy)) if rows else None,
        "corrections": sum(r.delta(policy) > 0 for r in rows),
        "regressions": sum(r.delta(policy) < 0 for r in rows),
    }


def distribution(cells):
    changes = [c["change"] for c in cells.values() if c["change"] is not None]
    return {
        "improved": sum(x > 0 for x in changes),
        "unchanged": changes.count(0),
        "declined": sum(x < 0 for x in changes),
        "worst": min(changes, default=None),
        "mean": ac.mean(changes),
        "missing": len(cells) - len(changes),
    }


def count_rows(rows):
    """Sufficient statistics for every omission, without text, unit IDs or named people.

    A person's cells stay together. Assign anonymous numbers independently within
    each study by sorting the observed count vectors, independent of roster order.
    """
    counts = []
    for study, group in grouped(rows, lambda r: r.study).items():
        people = []
        for own in grouped(group, lambda r: r.person).values():
            cells = []
            for film, cell in grouped(own, lambda r: r.film).items():
                values = dict(
                    film=film,
                    units=len(cell),
                    incumbent=sum(r.hits[BASE] for r in cell),
                )
                for p in VARIANTS:
                    values[p + "_fixed"] = sum(r.delta(p) > 0 for r in cell)
                    values[p + "_broke"] = sum(r.delta(p) < 0 for r in cell)
                    if p != "first":
                        values[p + "_reads"] = sum(p in r.second for r in cell)
                cells.append(values)
            people.append(cells)
        people.sort(key=lambda cells: [tuple(c.values()) for c in cells])
        for i, cells in enumerate(people, 1):
            counts.extend(dict(study=study, person=i, **c) for c in cells)
    return counts


def transfer(rows, people, films):
    """Omit labels, never source candidates. Keep every session of a person together."""
    if set(people) != set(STUDIES) or not films or len(set(films)) != len(films):
        raise ac.AccuracyError("declare both studies and unique reference films")
    if not rows or len({r.key for r in rows}) != len(rows):
        raise ac.AccuracyError("empty or duplicated selection rows")
    for r in rows:
        if (
            r.study not in people
            or r.person not in people[r.study]
            or (r.study == "filmfestival" and r.film not in films)
            or set(r.hits) != {BASE, *VARIANTS}
            or not all(isinstance(v, bool) for v in r.hits.values())
            or r.second not in (set(), {"full"}, {"uncertain", "full"})
        ):
            raise ac.AccuracyError("undeclared row or incomplete policy comparison")
    chosen = select(rows)
    preferred = chosen["choice"]
    ff = [r for r in rows if r.study == "filmfestival"]
    by_film, by_policy, omitted = {}, {}, []
    for film in films:
        held = [r for r in ff if r.film == film]
        train = [r for r in rows if r.study != "filmfestival" or r.film != film]
        fold = select(train)
        by_film[film] = {**fold, **cell(held, fold["choice"], people["filmfestival"])}
        omitted.append(gain(held, fold["choice"]))
        for policy in (BASE, *VARIANTS):
            by_policy.setdefault(policy, {})[film] = cell(
                held, policy, people["filmfestival"]
            )
    by_person = {}
    for study in STUDIES:
        cells = {}
        for person in sorted(people[study]):
            held = [r for r in rows if (r.study, r.person) == (study, person)]
            train = [r for r in rows if (r.study, r.person) != (study, person)]
            fold = select(train)
            cells[person] = {**fold, **cell(held, fold["choice"], {person})}
        by_person[study] = {
            "folds": cells,
            "summary": distribution(cells),
            "changed_choice": sum(c["choice"] != preferred for c in cells.values()),
        }
    # No missing title may silently shrink the denominator of the transfer screen.
    complete = None not in omitted and all(
        {r.person for r in rows if r.study == s} == set(people[s]) for s in STUDIES
    )
    screen = complete and mean(omitted) > 0 and preferred != BASE
    return {
        "selection": chosen,
        "policy_films": {
            p: {"films": cells, "summary": distribution(cells)}
            for p, cells in by_policy.items()
        },
        "omit_film": {
            "folds": by_film,
            "summary": distribution(by_film),
            "changed_choice": sum(c["choice"] != preferred for c in by_film.values()),
        },
        "omit_person": by_person,
        "complete": complete,
        "screen_passed": screen,
        "candidate_for_review": preferred if screen else BASE,
    }


def stages(first, final, candidates, decisions):
    """Separate opportunity from realized benefit, on exactly the units sent back."""

    def keyed(rows):
        return {(r["participant"], r["session"], r["position"]): r for r in rows}

    a, b = keyed(first), keyed(final)
    if (
        a.keys() != b.keys()
        or len(a) != len(first)
        or len(b) != len(final)
        or candidates.keys() != decisions.keys()
        or not candidates.keys() <= a.keys()
        or any(a[k]["exact_targets"] != b[k]["exact_targets"] for k in a)
    ):
        raise ac.AccuracyError("different stage populations or targets")

    def primary(r):
        return (r["kind"], r["predicted"][:1], r.get("film_only"))

    for k in a:
        changed = primary(a[k]) != primary(b[k])
        if changed != (decisions.get(k) == "changed"):
            raise ac.AccuracyError("change without a matching second decision")
        if changed and not (
            b[k]["predicted"] and b[k]["predicted"][0] in candidates[k]
        ):
            raise ac.AccuracyError("replacement outside candidate set")
    errors = [k for k in candidates if not a[k]["flags"]["exact"]]
    missed = [k for k in a if k not in candidates and not a[k]["flags"]["exact"]]
    reachable = [
        k for k in errors if set(a[k]["exact_targets"]).intersection(candidates[k])
    ]
    recovered = sum(b[k]["flags"]["exact"] for k in reachable)

    # These are descriptions of the recorded decisions only. A nearby initial
    # miss can be repaired, but a different, initially correct unit can be lost
    # to a neighbour. Neither belongs in the other's denominator.
    def adjacent(row):
        return not row["flags"]["exact"] and row["flags"]["within_one"]

    return {
        "eligible": len(a),
        "sent": len(candidates),
        "initial_errors_not_sent": len(missed),
        "initial_errors_reachable": len(reachable),
        "recovered": recovered,
        "reachable_not_recovered": len(reachable) - recovered,
        "unrecovered_reasons": dict(
            sorted(
                Counter(
                    decisions[k] for k in reachable if not b[k]["flags"]["exact"]
                ).items()
            )
        ),
        "adjacent": {
            "initial_misses": sum(adjacent(r) for r in a.values()),
            "sent": sum(adjacent(a[k]) for k in errors),
            "reachable": sum(adjacent(a[k]) for k in reachable),
            "recovered": sum(
                adjacent(a[k]) and b[k]["flags"]["exact"] for k in reachable
            ),
            "lost_to_neighbour": sum(
                a[k]["flags"]["exact"] and adjacent(b[k]) for k in candidates
            ),
        },
        "correct_at_risk": len(candidates) - len(errors),
        "initial_errors_sent": len(errors),
        "absent_from_candidates": sum(
            not set(a[k]["exact_targets"]).intersection(candidates[k]) for k in errors
        ),
        "changes_on_sent": ac.paired_changes((a[k], b[k]) for k in candidates),
        "decisions": dict(sorted(Counter(decisions.values()).items())),
    }


def saved(data):
    """Replay both declared tuning scorers on the saved incumbent, counts only."""
    import tuning_analysis as t
    import ff_tuning_bounds as ff

    if data.resolve() != t.a.c.DATA.resolve():
        raise ac.AccuracyError(
            "set SM_DATA to the data root before importing the scorers"
        )
    base, _ = t.score(t.a.BASE)
    multi = [r for r in base.values() if r["span_scenes"] > 1]
    return {
        "side": "tuning",
        "sherlock": {
            "eligible": len(base),
            "exact": sum(map(t.exact, base.values())),
            "multi": len(multi),
            "multi_exact": sum(map(t.exact, multi)),
            "multi_in_span": sum(r["flags"]["span_aware"] for r in multi),
        },
        "filmfestival": ff.run(data),
    }


if __name__ == "__main__":
    print(json.dumps(saved(Path(sys.argv[1])), indent=2, sort_keys=True))
