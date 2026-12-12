"""Post hoc attribution of the paired changes and the FilmFestival coverage loss.

Read only the verified tuning replay. These diagnostics never select a policy.
"""
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "tools/agentmapping"))
import conservative_score as score  # noqa: E402
from crossfilm import ac, inputs, require, row_key  # noqa: E402


def compare(base, candidate, final, field, decisions):
    """Follow each possible correction or loss through both filters."""
    full, accepted = ({row_key(r): r for r in seq} for seq in (candidate, final))
    stages = defaultdict(Counter)
    span = Counter()
    for old in base:
        k = row_key(old)
        new = full[k]
        used = accepted[k]
        d = decisions[k][field]
        require(
            old["exact_targets"] == used["exact_targets"] == new["exact_targets"],
            "different targets",
        )
        if d["pair"] is None:
            stage = "protected"
        elif d["challenge"] is None:
            stage = "no_proposal"
        elif d["changed"]:
            stage = "changed"
            span[
                ("inside" if old["flags"]["span_aware"] else "outside")
                + "_to_"
                + ("inside" if used["flags"]["span_aware"] else "outside")
            ] += 1
        else:
            stage = "vetoed"
        require(
            used["predicted"][:1] == (new if d["changed"] else old)["predicted"][:1],
            "wrong decision",
        )
        a, b = old["flags"]["exact"], new["flags"]["exact"]
        stages[stage][
            "fixed"
            if b and not a
            else "lost"
            if a and not b
            else "both"
            if a
            else "neither"
        ] += 1
    return dict(full_outcomes=stages, span_moves=span)


def ranking(base, final, old_weights):
    """Separate changed answers on a fixed subset from movement into and out of it."""
    initial, current, retained = (
        {row_key(x): x for x in records} for records in (base, final, old_weights)
    )
    require(
        initial.keys() == current.keys() == retained.keys(),
        "different ranking populations",
    )
    require(
        all(current[k]["predicted"] == r["predicted"] for k, r in retained.items()),
        "different referents",
    )

    def hits(keys):
        return sum(current[k]["flags"]["exact"] for k in keys)

    result = {}
    for f in ac.COVERAGES:

        def keep(records):
            return {
                row_key(r)
                for r in sorted(records, key=ac.rank_key)[: int(len(records) * f)]
            }

        a, b = keep(base), keep(final)
        result[str(f)] = dict(
            kept=len(a),
            original=sum(initial[k]["flags"]["exact"] for k in a),
            fixed_subset=hits(a),
            original_weights=hits(keep(old_weights)),
            final=hits(b),
            replaced=len(a - b),
            exiting_hits=hits(a - b),
            entering_hits=hits(b - a),
        )
    return result


def trace(study, sessions, all_decisions):
    final = score.apply_rows(study, sessions, all_decisions, False)
    decisions = {
        (p, s, i): value
        for (name, p, s, i), value in all_decisions.items()
        if name == study and (p, s) in sessions
    }
    root = inputs.ROOT / study
    if study == "sherlock":
        records, _ = score.prior.sherlock_records(sessions, root)
        return compare(
            records["incumbent"],
            records["full"],
            score.sherlock_records(final),
            "narrative",
            decisions,
        )
    records, _, gold, films, valid = score.prior.festival_records(sessions, root)

    def rescore(rows):
        return score.festival_records(rows, gold, films, valid)[0]

    # Keep exactly the proposed referents but use the old list of narrative alternatives.
    restored = {}
    for k, rows in final.items():
        old = sessions[k]["incumbent"]["rows"]
        require(
            [r["row"] for r in rows] == [r["row"] for r in old], "different row order"
        )
        restored[k] = [
            dict(a, alts=b["alts"], conf=b["conf"])
            for a, b in zip(rows, old, strict=True)
        ]
    base = records["incumbent"]
    scored = rescore(final)
    return dict(
        compare(base, records["full"], scored, "referent", decisions),
        coverage=ranking(base, scored, rescore(restored)),
    )


def main():
    trial = score.trial_io.load()
    decisions, _ = score.trial_io.verified(score.trial_io.ROOT, trial)
    score.reconcile(trial, decisions)
    result = {}
    for name, sessions in trial.sessions.items():
        for repeat in (False, True):
            subset = {k: v for k, v in sessions.items() if (k[1] == "run-02") == repeat}
            if subset:
                result["repeat" if repeat else name] = trace(name, subset, decisions)
    return result


if __name__ == "__main__":
    os.umask(0o077)
    print(json.dumps(main(), sort_keys=True))
