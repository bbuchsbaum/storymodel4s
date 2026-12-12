"""Recompute the tuning screen from the published counts alone, using exact fractions.

No project imports, transcript, original participant ID, unit identity or model access.
The anonymous person numbers are local to a study and have no ordering role.
"""
import csv
from fractions import Fraction
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ARMS = ("first", "uncertain", "full")
STUDIES = ("sherlock", "filmfestival")
TITLE = range(1, 11)


def require(condition):
    if not condition:
        raise ValueError("incomplete or inconsistent tuning count table")


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        rows = [
            {k: v if k == "study" else int(v) for k, v in row.items()}
            for row in csv.DictReader(f)
        ]
    require(len({(r["study"], r["person"], r["film"]) for r in rows}) == len(rows))
    for r in rows:
        require(
            r["study"] in STUDIES
            and r["units"] > 0
            and 0 <= r["incumbent"] <= r["units"]
        )
        require(r["film"] in TITLE if r["study"] == "filmfestival" else r["film"] == 1)
        require(0 <= r["uncertain_reads"] <= r["full_reads"] <= r["units"])
        for arm in ARMS:
            require(0 <= r[arm + "_fixed"] <= r["units"] - r["incumbent"])
            require(0 <= r[arm + "_broke"] <= r["incumbent"])
    require({r["film"] for r in rows if r["study"] == "filmfestival"} == set(TITLE))
    for study, n, total in (("sherlock", 5, 728), ("filmfestival", 8, 1483)):
        group = [r for r in rows if r["study"] == study]
        require({r["person"] for r in group} == set(range(1, n + 1)))
        require(sum(r["units"] for r in group) == total)
    return rows


def avg(xs):
    return sum(xs, Fraction(0)) / len(xs)


def gain(rows, arm):
    if arm == "incumbent":
        return Fraction(0)
    per = []
    for person in {r["person"] for r in rows}:
        own = [r for r in rows if r["person"] == person]
        per.append(
            Fraction(
                sum(r[arm + "_fixed"] - r[arm + "_broke"] for r in own),
                sum(r["units"] for r in own),
            )
        )
    return avg(per)


def select(rows):
    sh, ff = ([r for r in rows if r["study"] == s] for s in STUDIES)
    choices = []
    for i, arm in enumerate(ARMS):
        titles = {r["film"] for r in ff}
        gains = [gain([r for r in ff if r["film"] == f], arm) for f in titles]
        gains.remove(max(gains))
        weaker = min(gain(sh, arm), gain(ff, arm))
        if weaker > 0 and avg(gains) > 0:
            reads = sum(r.get(arm + "_reads", 0) for r in rows)
            choices.append((weaker, -reads, -i, arm))
    return max(choices)[3] if choices else "incumbent"


def fold(rows, omit):
    held = [r for r in rows if omit(r)]
    arm = select([r for r in rows if not omit(r)])
    return arm, gain(held, arm)


def audit(rows):
    choice = select(rows)
    films = [
        fold(rows, lambda r: r["study"] == "filmfestival" and r["film"] == film)
        for film in TITLE
    ]
    people = {
        s: [
            fold(rows, lambda r: r["study"] == s and r["person"] == p)
            for p in sorted({r["person"] for r in rows if r["study"] == s})
        ]
        for s in STUDIES
    }
    change = avg([d for _, d in films])

    def show(pairs):
        return [dict(choice=arm, change=float(d)) for arm, d in pairs]

    return dict(
        choice=choice,
        participant_change={
            arm: {
                s: float(gain([r for r in rows if r["study"] == s], arm))
                for s in STUDIES
            }
            for arm in ARMS
        },
        omitted_films=show(films),
        omitted_film_mean=float(change),
        omitted_people={s: show(folds) for s, folds in people.items()},
        screen_passed=choice != "incumbent" and change > 0,
    )


if __name__ == "__main__":
    table = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "counts.csv"
    print(json.dumps(audit(read(table)), indent=2, sort_keys=True))
