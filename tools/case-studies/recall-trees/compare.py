"""Compare recall trees across construction arms; writes results.json in the work directory.

Run: python3 tools/case-studies/recall-trees/compare.py [OUT.json, default results.json]

Agreement between two trees over the same recall:
- boundary rho: Spearman of the boundary-strength profiles (tree distance between utterance i
  and i+1, for every i);
- pair-distance rho: Spearman of tree distance over all utterance pairs (60,000 sampled when
  there are more);
- each with a null: tree 2's leaves cyclically relabelled, which keeps its shape and breaks
  its alignment (mean of 30 shifts).
Movie validity: Spearman of tree distance against the distance between the two utterances'
human-coded movie midpoints (Musz & Chen 2022 segments).
"""

import json
import random
import statistics
import sys
from collections import Counter

from arms import load_arms
from common import TUNE, enter_work_dir, load_leaves
from trees import (
    tree_metric,
    all_pairs,
    boundary_profile,
    pair_dists,
    spearman,
)

ARM_PAIRS = [
    ("P1", "P2"),
    ("Ia", "Ib"),
    ("P1", "Ia"),
    ("P1", "Ib"),
    ("P2", "Ia"),
    ("P2", "Ib"),
]


def ari(a, b):
    """Adjusted Rand index of two labelings of the same items."""
    n = len(a)

    def c2(x):
        return x * (x - 1) / 2

    s = sum(c2(v) for v in Counter(zip(a, b)).values())
    sa = sum(c2(v) for v in Counter(a).values())
    sb = sum(c2(v) for v in Counter(b).values())
    exp = sa * sb / c2(n)
    mx = (sa + sb) / 2
    return (s - exp) / (mx - exp) if mx != exp else float("nan")


def depth(nodes):
    """Levels of grouped nodes below the root; utterances are not a level."""
    return 1 + max((depth(nd["c"]) for nd in nodes), default=0) if nodes else 0


def count(nodes):
    return sum(1 + count(nd["c"]) for nd in nodes)


def shape(top):
    return {"top": len(top), "depth": depth(top), "nodes": count(top)}


def movie_validity(top, us, n, metric="size"):
    mid = {
        u["i"]: (u["ms"] + u["me"]) / 2
        for u in us
        if u["ms"] is not None and u["me"] is not None
    }
    idx = sorted(mid)
    pairs = [(i, j) for k, i in enumerate(idx) for j in idx[k + 1 :]]
    d = pair_dists(top, n, pairs, metric)
    return spearman(d, [abs(mid[i] - mid[j]) for i, j in pairs])


def agree(t1, t2, n, shifts=30, seed=1):
    """Boundary and pair-distance agreement, each with a cyclic-relabel null on tree 2.

    pairdist_* use the size metric (as in PR 43); level_* use the level metric.
    """
    pairs = all_pairs(n)
    b1, b2 = boundary_profile(t1, n), boundary_profile(t2, n)
    out = {"boundary_rho": spearman(b1, b2)}
    d1 = {m: pair_dists(t1, n, pairs, m) for m in ("size", "level")}
    d2 = {m: pair_dists(t2, n, pairs, m) for m in ("size", "level")}
    out["pairdist_rho"] = spearman(d1["size"], d2["size"])
    out["level_rho"] = spearman(d1["level"], d2["level"])
    f2 = {m: tree_metric(t2, n, m) for m in ("break", "size", "level")}
    rng = random.Random(seed)
    nulls = {"boundary_null": [], "pairdist_null": [], "level_null": []}
    for _ in range(shifts):
        k = rng.randrange(1, n)

        def sg(i, k=k):
            return (i - 1 + k) % n + 1

        nulls["boundary_null"].append(
            spearman(b1, [f2["break"](sg(i), sg(i + 1)) for i in range(1, n)])
        )
        nulls["pairdist_null"].append(
            spearman(d1["size"], [f2["size"](sg(i), sg(j)) for i, j in pairs])
        )
        nulls["level_null"].append(
            spearman(d1["level"], [f2["level"](sg(i), sg(j)) for i, j in pairs])
        )
    out.update({k: statistics.mean(v) for k, v in nulls.items()})
    return out


def per_utterance(runs, n, f):
    v = [None] * (n + 1)
    for a, b, c in runs:
        for i in range(a, b + 1):
            v[i] = f(c)
    return v[1:]


def main():
    enter_work_dir()
    leaves = load_leaves()
    n_of = {s: len(us) for s, us in leaves.items()}
    arms, p1, p2 = load_arms(n_of)

    res = {"shapes": {}, "validity": {}, "validity_level": {}, "agreement": {}, "ari": {}}
    for a, trees in arms.items():
        for s, t in trees.items():
            res["shapes"][f"{a}/{s}"] = shape(t)
            res["validity"][f"{a}/{s}"] = movie_validity(t, leaves[s], n_of[s])
            res["validity_level"][f"{a}/{s}"] = movie_validity(t, leaves[s], n_of[s], "level")
    for x, y in ARM_PAIRS:
        if x not in arms or y not in arms:
            continue
        for s in sorted(set(arms[x]) & set(arms[y]), key=lambda z: int(z[1:])):
            res["agreement"][f"{x}~{y}/{s}"] = agree(arms[x][s], arms[y][s], n_of[s])
    for s in sorted(set(p1) & set(p2), key=lambda z: int(z[1:])):
        n = n_of[s]
        res["ari"][s] = {
            "act": ari(
                per_utterance(p1[s], n, lambda c: c[0]),
                per_utterance(p2[s], n, lambda c: c[0]),
            ),
            "episode": ari(per_utterance(p1[s], n, str), per_utterance(p2[s], n, str)),
        }
    out_name = sys.argv[1] if len(sys.argv) > 1 else "results.json"
    with open(out_name, "w") as f:
        json.dump(res, f, indent=1)

    def summ(prefix, key, subjects=None):
        v = [
            r[key]
            for k, r in res["agreement"].items()
            if k.startswith(prefix + "/")
            and (subjects is None or k.split("/")[1] in subjects)
        ]
        return (statistics.mean(v), min(v), max(v), len(v)) if v else None

    print("\n== agreement (mean, min, max, n participants) ==")
    for x, y in ARM_PAIRS:
        for subset, name in [(None, "all"), (TUNE, "tuning6")]:
            r = summ(f"{x}~{y}", "boundary_rho", subset)
            if not r:
                continue
            print(
                f"{x}~{y} [{name}]  boundary rho {r[0]:.2f} ({r[1]:.2f}..{r[2]:.2f}, n={r[3]})"
                f"  null {summ(f'{x}~{y}', 'boundary_null', subset)[0]:.2f}"
                f" | pair-dist rho {summ(f'{x}~{y}', 'pairdist_rho', subset)[0]:.2f}"
                f"  null {summ(f'{x}~{y}', 'pairdist_null', subset)[0]:.2f}"
                f" | level rho {summ(f'{x}~{y}', 'level_rho', subset)[0]:.2f}"
                f"  null {summ(f'{x}~{y}', 'level_null', subset)[0]:.2f}"
            )
    for key, name in [("validity", "size"), ("validity_level", "level")]:
        print(f"\n== movie validity ({name} metric): rho(tree distance, movie distance), tuning six ==")
        for a in arms:
            v = [res[key][f"{a}/{s}"] for s in TUNE if f"{a}/{s}" in res[key]]
            if v:
                print(f"{a}: mean {statistics.mean(v):.2f}  ({', '.join(f'{x:.2f}' for x in v)})")
    print("\n== shapes, tuning six: (participant, top-level nodes, depth, nodes) ==")
    for a in arms:
        print(
            a,
            [
                (s, *res["shapes"][f"{a}/{s}"].values())
                for s in TUNE
                if f"{a}/{s}" in res["shapes"]
            ],
        )
    if res["ari"]:
        print(
            "\n== P1 vs P2 label ARI, all 17: act mean %.2f, episode mean %.2f"
            % (
                statistics.mean(r["act"] for r in res["ari"].values()),
                statistics.mean(r["episode"] for r in res["ari"].values()),
            )
        )


if __name__ == "__main__":
    main()
