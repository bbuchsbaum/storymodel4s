"""Offline ceilings for revisiting first-session FilmFestival referents on tuning only."""
import collections
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ff_score as f  # noqa: E402


def bounds(records, selected, candidates=None):
    """Perfect correction with no losses. Average over everyone, even if never selected."""
    sizes = collections.Counter(r["participant"] for r in records)
    selected_rows = [r for r in records if key(r) in selected]
    errors = [r for r in selected_rows if not r["flags"]["exact"]]
    reachable = [
        r
        for r in errors
        if candidates is None
        or set(r["exact_targets"]).intersection(candidates[key(r)])
    ]
    return {
        "eligible": len(selected_rows),
        "errors": len(errors),
        "reachable": len(reachable),
        "people_with_reachable_errors": len({r["participant"] for r in reachable}),
        "max_mean_gain_points": round(
            100 * sum(1 / sizes[r["participant"]] for r in reachable) / len(sizes), 4
        ),
    }


def key(r):
    return r["participant"], r["session"], r["position"]


def run(data):
    arm = data / "study/filmfestival/llm-transfer-arms-20261109/opus"
    source = data / "filmfestival/derived"
    gold_path = source / "gold-scenematched.tsv"
    codes = arm / "scene-codes.tsv"
    annotation = source / "annotation-JL.tsv"
    manifest = arm / "manifest.json"
    frozen = f.check_inputs(manifest, gold_path, codes, annotation)
    cohort = f.accuracy.load_cohort(
        HERE.parent / "agentmapping/cohorts/filmfestival-development.json"
    )
    expected = f.accuracy.expected_sessions(cohort, "tuning", "run-01")
    sessions = {(p, s) for p, group in expected.items() for s in group}
    gold = f.ff_gold.load_gold(gold_path, codes, sessions=sessions)
    films, valid = f.ff_gold.load_dictionary(annotation)
    f.ff_gold.check_join(gold, films)
    docs = f.selected_replies(arm / "replies", expected, films, valid)
    f.check_reply_documents(docs, frozen, f.file_sha(manifest))
    records, _ = f.accuracy_records(
        gold, films, valid, docs, "referent", expected, "confidence"
    )
    lengths = {
        (r["participant"], r["run"], int(r["gold_row"])): float(r["end_s"])
        - float(r["start_s"])
        for r in f.ff_gold.read_tsv(gold_path)
        if (r["participant"], r["run"]) in sessions
    }
    rows = {
        (d["participant"], d["session"], u["row"]): u
        for d in docs.values()
        for u in d["units"]
    }
    if rows.keys() != lengths.keys() or not all(
        math.isfinite(t) and t >= 0 for t in lengths.values()
    ):
        raise ValueError("invalid utterance timings")
    if not all(
        f.accuracy.is_number(u["conf"]) and 0 <= u["conf"] <= 1 for u in rows.values()
    ):
        raise ValueError("invalid raw confidence")
    uncertain = {k for k, u in rows.items() if u["conf"] < 0.8}
    alternatives = {k: {s for s, _ in u["alts"] if s in valid} for k, u in rows.items()}
    adjacent = f.neighbours(films, valid)
    expanded = {}
    for k, u in rows.items():
        current = f.normalise(u["referent"], films, valid)["scene"]
        expanded[k] = alternatives[k] | set(adjacent.get(current, ()))
    result = {
        "side": "tuning",
        "manifest": f.file_sha(manifest),
        "all": bounds(records, set(rows)),
        "duration20": bounds(records, {k for k, t in lengths.items() if t >= 20}),
        "below_08": bounds(records, uncertain),
        "narrative_alternatives_below_08": bounds(records, uncertain, alternatives),
        "plus_referent_neighbours_below_08": bounds(records, uncertain, expanded),
    }
    return result


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
