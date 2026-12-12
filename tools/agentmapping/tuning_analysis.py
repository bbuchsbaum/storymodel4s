"""Offline exploratory Sherlock tuning comparisons. Only aggregate counts and hashes leave data/."""
import collections
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import onset_experiment as a  # noqa: E402
import accuracy as ac  # noqa: E402
import compare_sherlock as cs  # noqa: E402

GRID = range(0, 31, 5)
RANKING = ac.RANKINGS[0]


def key(r):
    return r["participant"], r["position"]


def score(directory):
    records, report = cs.score_run(
        directory,
        ac.load_cohort(a.COHORT),
        "tuning",
        "narrative",
        RANKING,
        a.c.RUN / "support.json",
        a.c.DATA / "sherlock/Sherlock_Recall_Scene_n50_Onsets.csv",
        a.c.RUN / "A",
    )
    return {key(r): r for r in records}, report


def choose(old, new, seconds, threshold):
    return new if seconds >= threshold else old


def exact(r):
    return int(r["flags"]["exact"])


def select_threshold(base, challenger, lengths, omit):
    """Tune on other people only. Prefer fewer overrides in a tie."""

    def gain(t):
        return sum(
            exact(challenger[k]) - exact(x)
            for k, x in base.items()
            if k[0] != omit and lengths[k] >= t
        )

    return max(GRID, key=lambda t: (gain(t), t))


def compare(base, proposal):
    summary = ac.compare(list(base.values()), list(proposal.values()), RANKING)

    def paired(subset):
        counts = collections.Counter(
            (exact(base[k]), exact(proposal[k])) for k in subset
        )
        return dict(
            n=sum(counts.values()),
            old=counts[1, 1] + counts[1, 0],
            new=counts[1, 1] + counts[0, 1],
            corrections=counts[0, 1],
            regressions=counts[1, 0],
        )

    cluster = [
        k
        for k, x in base.items()
        if {30, 31, 33}.intersection(x["predicted"] + x["exact_targets"])
    ]
    summary["slices"] = {
        "all": paired(base),
        "cluster": paired(cluster),
        "outside": paired(base.keys() - set(cluster)),
        "multi": paired(k for k, x in base.items() if x["span_scenes"] > 1),
        "single": paired(k for k, x in base.items() if x["span_scenes"] == 1),
        "participants": {
            p: paired(k for k in base if k[0] == p)
            for p in sorted({k[0] for k in base})
        },
    }
    return summary


def combine(incumbent, onset, spans, threshold=20):
    """Select whole answers using recall timing alone, before looking at any gold."""
    if incumbent["participant"] != onset["participant"]:
        raise ValueError("different participants")
    if incumbent["missing"] or onset["missing"]:
        raise ValueError("incomplete inputs")
    rows = []
    for i, (old, new) in enumerate(
        zip(incumbent["units"], onset["units"], strict=True)
    ):
        if old["index"] != i or new["index"] != i or old["id"] != new["id"]:
            raise ValueError("unaligned units")
        lo, hi = spans[i]
        picked = choose(old, new, hi - lo, threshold)
        rows.append(dict(picked, reader="onset" if picked is new else "incumbent"))
    return dict(
        participant=incumbent["participant"],
        units=rows,
        missing=[],
        thresholdSeconds=threshold,
    )


def build_candidate(people):
    dest = a.ROOT / "onset-20"
    dest.mkdir(exist_ok=True)
    for name in people:
        old = a.BASE / f"{name}.json"
        new = a.ROOT / "onset" / f"{name}.json"
        result = combine(
            json.loads(old.read_text()),
            json.loads(new.read_text()),
            cs.load_spans(a.c.RUN / "A", name),
        )
        result["inputs"] = [cs.sha256_file(path) for path in (old, new)]
        path = dest / f"{name}.json"
        if not path.exists() or json.loads(path.read_text()) != result:
            ac.write_new(path, result)
    return dest


def main():
    os.umask(0o077)
    base, source = score(a.BASE)
    people = a.sessions()
    lengths = {
        (name[:4], i): hi - lo
        for name in people
        for i, (lo, hi) in cs.load_spans(a.c.RUN / "A", name).items()
    }
    out = {
        "side": "tuning",
        "incumbent": source,
        "cohort": cs.sha256_file(a.COHORT),
        "support": cs.sha256_file(a.c.RUN / "support.json"),
        "gold": cs.sha256_file(
            a.c.DATA / "sherlock/Sherlock_Recall_Scene_n50_Onsets.csv"
        ),
        "rule": cs.sha256_file(cs.RULE_PATH),
    }
    for arm in ("onset", "second"):
        directory = a.ROOT / arm
        new, report = score(directory)
        raw = [json.loads((directory / f"{name}.json").read_text()) for name in people]
        calls = [k for doc in raw for k in doc["calls"]]
        report["cache_sha256"] = [
            cs.sha256_file(a.llm.CACHE / f"{k}.json") for k in calls
        ]
        report["decisions"] = dict(
            collections.Counter(
                u["review"] for doc in raw for u in doc["units"] if "review" in u
            )
        )
        report["eligible_decisions"] = dict(
            collections.Counter(
                u["review"]
                for doc in raw
                for u in doc["units"]
                if "review" in u and (doc["participant"][:4], u["index"]) in base
            )
        )
        out[arm] = report
        report["full"] = compare(base, new)
        thresholds = {
            name[:4]: select_threshold(base, new, lengths, name[:4]) for name in people
        }
        report["thresholds"] = thresholds
        report["grid"] = {}
        for t in [*GRID, None]:
            mixed = {
                k: choose(
                    x, new[k], lengths[k], t if t is not None else thresholds[k[0]]
                )
                for k, x in base.items()
            }
            label = str(t) if t is not None else "leave_one_participant_out"
            result = compare(base, mixed) if t != 0 else report["full"]
            report["grid"][label] = (
                result if t in (20, None) else result["slices"]["all"]
            )
            print(arm, label, result["slices"]["all"])
    actual, _ = score(build_candidate(people))
    if compare(base, actual) != out["onset"]["grid"]["20"]:
        raise ValueError("materialized challenger differs from the paired comparison")
    path = a.ROOT / "analysis.json"
    if not path.exists() or json.loads(path.read_text()) != out:
        ac.write_new(path, out)
    print("analysis sha256", cs.sha256_file(path))


if __name__ == "__main__":
    main()
