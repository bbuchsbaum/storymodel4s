"""Recompute the one-challenger tuning decision from anonymous counts only.

Run with the path to counts.csv. Changes are proportions, with rational arithmetic
for selection and floating-point display. No private files or project imports.
"""
import csv
from fractions import Fraction
import json
from pathlib import Path
import sys

STUDIES = ("sherlock", "filmfestival")
TITLES = tuple(range(1, 11))
COLUMNS = (
    "study",
    "person",
    "film",
    "units",
    "current",
    "pairs",
    "supported",
    "changed",
    "fixed",
    "lost",
    "wrong_to_wrong",
    "right_to_right",
)


def validate(rows):
    """Check every denominator, subset and transition before taking a mean."""
    if len({(r["study"], r["person"], r["film"]) for r in rows}) != len(rows):
        raise ValueError("duplicate person and film")
    for r in rows:
        if (
            set(r) != set(COLUMNS)
            or r["study"] not in STUDIES
            or any(
                not isinstance(r[c], int) or isinstance(r[c], bool) or r[c] < 0
                for c in COLUMNS[1:]
            )
            or r["units"] == 0
            or r["person"] == 0
            or not (r["changed"] <= r["supported"] <= r["pairs"] <= r["units"])
            or r["changed"] != sum(r[c] for c in COLUMNS[-4:])
            or r["lost"] + r["right_to_right"] > r["current"]
            or r["fixed"] + r["wrong_to_wrong"] > r["units"] - r["current"]
        ):
            raise ValueError("invalid paired counts")


def read(path):
    with path.open(encoding="utf-8", newline="") as stream:
        data = csv.DictReader(stream)
        if tuple(data.fieldnames or ()) != COLUMNS:
            raise ValueError("unexpected count table header")
        rows = [{k: v if k == "study" else int(v) for k, v in r.items()} for r in data]
    validate(rows)
    population(rows)
    return rows


def population(rows):
    for name, people, titles, units, cells in (
        ("sherlock", 5, (1,), 728, 5),
        ("filmfestival", 8, TITLES, 1483, 66),
    ):
        part = [r for r in rows if r["study"] == name]
        if (
            len(part) != cells
            or {r["person"] for r in part} != set(range(1, people + 1))
            or {r["film"] for r in part} != set(titles)
            or sum(r["units"] for r in part) != units
        ):
            raise ValueError("different primary tuning population")


def mean(xs):
    return sum(xs, Fraction(0)) / len(xs)


def gains(rows):
    people = {r["person"] for r in rows}
    if not people:
        raise ValueError("empty study or title")
    return [
        Fraction(
            sum(r["fixed"] - r["lost"] for r in rows if r["person"] == p),
            sum(r["units"] for r in rows if r["person"] == p),
        )
        for p in sorted(people)
    ]


def choose(rows):
    groups = {s: [r for r in rows if r["study"] == s] for s in STUDIES}
    changes = {s: mean(gains(rs)) for s, rs in groups.items()}
    ff = groups["filmfestival"]
    films = {
        f: mean(gains([r for r in ff if r["film"] == f]))
        for f in sorted({r["film"] for r in ff})
    }
    if len(films) < 2:
        raise ValueError("not enough films to drop the best")
    trimmed = mean(sorted(films.values())[:-1])
    selected = min(*changes.values(), trimmed) > 0
    return dict(
        selected=selected,
        changes={s: float(d) for s, d in changes.items()},
        film_change={f: float(d) for f, d in films.items()},
        film_mean=float(mean(list(films.values()))),
        without_best=float(trimmed),
    )


def screen(rows):
    validate(rows)
    population(rows)
    full = choose(rows)

    def fold(omit):
        held = [r for r in rows if omit(r)]
        selected = choose([r for r in rows if not omit(r)])["selected"]
        change = mean(gains(held))
        return selected, change if selected else Fraction(0)

    def display(pairs):
        return dict(
            folds=[dict(selected=s, change=float(d)) for s, d in pairs],
            mean=float(mean([d for _, d in pairs])),
            changed_choice=sum(s != full["selected"] for s, _ in pairs),
        )

    films = [
        fold(lambda r: r["study"] == "filmfestival" and r["film"] == f)
        for f in sorted(full["film_change"])
    ]
    people = {
        s: display(
            [
                fold(lambda r: r["study"] == s and r["person"] == p)
                for p in sorted({r["person"] for r in rows if r["study"] == s})
            ]
        )
        for s in STUDIES
    }
    return dict(
        full=full,
        omit_film=display(films),
        omit_person=people,
        passed=full["selected"] and mean([d for _, d in films]) > 0,
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: conservative_screen.py counts.csv")
    print(json.dumps(screen(read(Path(sys.argv[1]))), indent=2, sort_keys=True))
