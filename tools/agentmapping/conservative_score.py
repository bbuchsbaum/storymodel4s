"""Paired tuning scores of conservative scene changes. No checking or live mode.

Use the original study scorers, including their support, exclusions and rankings.
Reconstruct the unscored inventories and decisions before touching either endpoint.
"""
from collections import Counter, defaultdict
import csv
import json
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conservative as rule  # noqa: E402
import conservative_trial as trial_io  # noqa: E402
import conservative_screen as screen  # noqa: E402
from crossfilm import ac, inputs, require, ff, ff_gold, row_key  # noqa: E402
import crossfilm as prior  # noqa: E402


def reconcile(trial, decisions):
    """Include every original unit. No agreement, exclusion or fallback may disappear."""
    require(trial.cases.keys() == decisions.keys(), "incomplete decision inventory")
    for key, case in trial.cases.items():
        item = decisions[key]
        require(set(item) == set(rule.FIELDS), "missing field decision")
        for f in rule.FIELDS:
            d = item[f]
            require(d["pair"] == case.pairs.get(f), "different candidate pair")
            require(
                (d["proposal"] is not None) == (f in case.pairs),
                "incorrect first filter",
            )
            supported = (d["proposal"] or {}).get("reason") == "supports-change"
            require((d["challenge"] is not None) == supported, "incomplete challenge")
            changed = supported and d["challenge"]["reason"] == "supports-change"
            require(d["changed"] is changed, "override without both checks")


def apply_rows(study, sessions, decisions, first_only):
    result = {}
    for (p, s), arms in sessions.items():
        units = []
        for a, b in zip(arms["incumbent"]["rows"], arms["full"]["rows"], strict=True):
            ds = decisions[study, p, s, a["row"]]
            if first_only:
                ds = {
                    f: dict(d, changed=d["challenge"] is not None)
                    for f, d in ds.items()
                }
            units.append(rule.apply(a, b, ds))
        result[p, s] = units
    return result


def sherlock_records(rows):
    """Reapply the frozen identity and interval checks to the selected openings."""
    with tempfile.TemporaryDirectory(dir=inputs.ROOT.parent) as tmp:
        prior.legacy_sherlock(
            {k: {"incumbent": {"rows": v}} for k, v in rows.items()}, Path(tmp)
        )
        scored, _ = prior.sherlock.score(Path(tmp))
    return list(scored.values())


def festival_records(rows, gold, films, valid):
    docs = {
        f"{p}_{s}": dict(participant=p, session=s, units=units)
        for (p, s), units in rows.items()
    }
    expected = defaultdict(list)
    for p, s in rows:
        expected[p].append(s)
    scored, _ = ff.accuracy_records(
        gold, films, valid, docs, "referent", expected, prior.RANK
    )
    bykey = {(p, s, r["row"]): r for (p, s), units in rows.items() for r in units}
    for r in scored:
        if r["kind"] == "film":
            r["film_only"] = bykey[row_key(r)]["referent"]["film"]
    controls = {}
    for kind in ("film_only", "nonfilm"):
        subset = [u for u in gold if u["cls"] == kind]
        values = []
        for u in subset:
            k = (*prior.identity(u), u["row"])
            x = ff.normalise(bykey[k]["referent"], films, valid)
            ok = (
                (x["kind"] == "film" and x["film"] == u["film"])
                if kind == "film_only"
                else x["kind"] == "none"
            )
            values.append((ok, x["kind"] == "scene"))
        controls[kind] = dict(
            n=len(values),
            correct=sum(ok for ok, _ in values),
            false_scenes=sum(f for _, f in values),
        )
    return scored, controls


def compare_rows(base, alternative, endpoint_decisions):
    """Check both unmodified and overridden assignments against the decisions we scored."""
    result = ac.compare(base, alternative, prior.RANK)
    indexed = {row_key(r): r for r in alternative}
    pairs = []
    for old in base:
        k = row_key(old)
        new = indexed[k]
        decision = endpoint_decisions[k]
        if decision["pair"]:
            a, b = decision["pair"]
            require(
                old["predicted"][:1] == [a]
                and new["predicted"][:1] == [b if decision["changed"] else a],
                "scored scene differs from decision",
            )
        else:
            require(
                all(
                    old.get(x) == new.get(x) for x in ("kind", "predicted", "film_only")
                ),
                "scored protected answer changed",
            )
        pairs.append((old, new))

    def adjacent(r):
        return not r["flags"]["exact"] and r["flags"]["within_one"]

    result["adjacent"] = dict(
        current=sum(adjacent(a) for a, b in pairs),
        final=sum(adjacent(b) for a, b in pairs),
        fixed=sum(adjacent(a) and b["flags"]["exact"] for a, b in pairs),
        broke=sum(a["flags"]["exact"] and adjacent(b) for a, b in pairs),
    )
    return result


def cells(study, base, guarded, targets, ds):
    """Anonymous sufficient statistics for the single selectable policy."""
    result = []
    a = {row_key(r): r for r in base}
    b = {row_key(r): r for r in guarded}
    grouped = defaultdict(lambda: defaultdict(list))
    for k, film in targets.items():
        grouped[k[0]][film].append(k)
    vectors = []
    for group in grouped.values():
        own = []
        for film, keys in sorted(group.items()):
            transitions = ac.paired_changes((a[k], b[k]) for k in keys)
            own.append(
                (
                    film,
                    len(keys),
                    transitions["incumbent_hits"],
                    sum(ds[k]["pair"] is not None for k in keys),
                    sum(ds[k]["challenge"] is not None for k in keys),
                    sum(ds[k]["changed"] for k in keys),
                    transitions["corrections"],
                    transitions["regressions"],
                    transitions["wrong_to_wrong"],
                    transitions["right_to_right"],
                )
            )
        vectors.append(own)
    for person, vector in enumerate(sorted(vectors), 1):
        for values in vector:
            result.append(
                dict(zip(screen.COLUMNS, (study, person, *values), strict=True))
            )
    return result


def breakdown(items):
    output = {"units": len(items)}
    for field in rule.FIELDS:
        rows = [a[field] for a in items]
        output[field] = dict(
            protected=sum(d["pair"] is None for d in rows),
            pairs=sum(d["pair"] is not None for d in rows),
            changed=sum(d["changed"] for d in rows),
            **{
                s: dict(Counter(d[s]["reason"] for d in rows if d[s] is not None))
                for s in ("proposal", "challenge")
            },
        )
    for stage in ("proposal", "challenge"):
        output[stage + "_units"] = sum(
            any(r[f][stage] is not None for f in rule.FIELDS) for r in items
        )
    return output


def measure(study, sessions, decisions):
    endpoint = "narrative" if study == "sherlock" else "referent"
    root = inputs.ROOT / study
    initial = {k: a["incumbent"]["rows"] for k, a in sessions.items()}
    selected = apply_rows(study, sessions, decisions, False)
    supported = apply_rows(study, sessions, decisions, True)
    control = {}
    if study == "sherlock":
        records, excluded = prior.sherlock_records(sessions, root)
        support = prior.sherlock.cs.load_support(
            inputs.sherlock.c.RUN / "support.json", inputs.tuning(study)
        )
        targets = {
            (p, "recall", i): 1
            for p, x in support.items()
            for i, (_, ex) in x["rows"].items()
            if ex is None
        }
        records["guarded"] = sherlock_records(selected)
        records["intermediate"] = sherlock_records(supported)
    else:
        records, excluded, gold, films, valid = prior.festival_records(sessions, root)
        targets = {
            (*prior.identity(r), r["row"]): r["film"]
            for r in gold
            if r["cls"] in ff_gold.SCENE_CLASSES
        }
        for name, rows in (
            ("incumbent", initial),
            ("intermediate", supported),
            ("guarded", selected),
        ):
            scored, control[name] = festival_records(rows, gold, films, valid)
            if name == "incumbent":
                require(scored == records[name], "different old FilmFestival scoring")
            records[name] = scored
    for name, rows in records.items():
        prior.checked(targets, [row_key(r) for r in rows], name)
    base = records["incumbent"]
    all_ds = {
        (p, s, r["row"]): decisions[study, p, s, r["row"]]
        for (p, s), rows in initial.items()
        for r in rows
    }
    ds = {k: all_ds[k][endpoint] for k in targets}
    guarded = records["guarded"]
    comparison = compare_rows(base, guarded, ds)
    audit = prior.index_rows(sessions, "first", "review")
    return dict(
        endpoint=endpoint,
        exclusions=excluded,
        all_inputs=breakdown(list(all_ds.values())),
        eligible=breakdown([all_ds[k] for k in targets]),
        full=ac.paired_changes((a, b) for a, b in paired(base, records["full"])),
        intermediate=ac.compare(base, records["intermediate"], prior.RANK),
        guarded=comparison,
        slices=prior.groups_by_target(study, base, guarded, audit),
        controls=control,
    ), cells(study, base, guarded, targets, ds)


def paired(base, alternative):
    bykey = {row_key(r): r for r in alternative}
    for r in base:
        x = bykey[row_key(r)]
        require(
            (r["exact_targets"], r["span_targets"])
            == (x["exact_targets"], x["span_targets"]),
            "different reference targets",
        )
        yield r, x


def evaluate(trial, decisions):
    reconcile(trial, decisions)
    results = {}
    counts = []
    for study in screen.STUDIES:
        sessions = trial.sessions[study]
        primary = {k: a for k, a in sessions.items() if k[1] != "run-02"}
        repeat = {k: a for k, a in sessions.items() if k[1] == "run-02"}
        results[study], cells_ = measure(study, primary, decisions)
        counts.extend(cells_)
        if repeat:
            results["repeat"], _ = measure(study, repeat, decisions)
    for name, expected in {
        "sherlock": (802, 728, 595, 598),
        "filmfestival": (1687, 1483, 1282, 1265),
        "repeat": (376, 323, 280, 284),
    }.items():
        r = results[name]
        require(
            (
                r["all_inputs"]["units"],
                r["eligible"]["units"],
                r["full"]["incumbent_hits"],
                r["full"]["challenger_hits"],
            )
            == expected,
            "changed matched comparison",
        )
    decision = screen.screen(counts)
    for study in screen.STUDIES:
        delta = results[study]["guarded"]["measures"]["exact"]["participant_average"][
            "change"
        ]
        require(
            abs(delta - decision["full"]["changes"][study]) < 1e-12,
            "inconsistent participant mean",
        )
    return dict(side="tuning", studies=results, screen=decision, counts=counts)


def save(out, report):
    out.mkdir(mode=0o700, exist_ok=False)
    with (out / "counts.csv").open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=screen.COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(report["counts"])
    require(
        screen.screen(screen.read(out / "counts.csv")) == report["screen"],
        "count table mismatch",
    )
    trial_io.driver.write(out / "report.json", report)
    print(
        json.dumps(
            dict(
                side=report["side"],
                protocol=report["protocol"],
                screen_passed=report["screen"]["passed"],
                counts_sha256=inputs.sha(out / "counts.csv"),
            )
        )
    )


def verified_report():
    trial = trial_io.load()
    decisions, passes = trial_io.verified(trial_io.ROOT, trial)
    report = evaluate(trial, decisions)
    for stage, field in (
        ("propose", "proposal_units"),
        ("challenge", "challenge_units"),
    ):
        require(
            sum(x["all_inputs"][field] for x in report["studies"].values())
            == passes[stage]["requests"],
            "request total differs from decisions",
        )
    return dict(
        report,
        protocol=trial_io.driver.CONSERVATIVE,
        passes=passes,
        decisions_sha256=inputs.sha(trial_io.ROOT / "decisions.json"),
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: conservative_score.py NEW_PRIVATE_OUTPUT_DIRECTORY")
    os.umask(0o077)
    out = Path(sys.argv[1])
    require(
        out.resolve().is_relative_to(inputs.ROOT.parent.resolve()),
        "output must be under the private study directory",
    )
    save(out, verified_report())
