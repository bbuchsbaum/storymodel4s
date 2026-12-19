"""Do people agree on which episodes they tell at more or less length than the film gives them?

Run (after film_map_input.py and the two mappers):
    python3 tools/case-studies/recall-trees/filmmap.py [OUT.json, default filmmap.json]

Why: PR #44 measured each episode's film extent from recall, and any extent chosen that way
carries an error shared by everyone, which by itself makes residuals agree. Here two mappers
placed each P1 episode in the film from its codebook line and the film annotation alone
(prompts/film_map.txt), so the extent no longer depends on anyone's recall.

A blind extent still has mapping error, and that error is still shared: if an episode's length
is overstated, every person's residual for it drops together. So the residual consistency is
judged against a mapping-error null, not only the within-person shuffle null:
- tau, the SD of one mapper's log-extent error, is estimated from the two mappers'
  disagreement as SD(log A - log B) / sqrt(2), assuming their errors are independent;
- under the null (null_model) the mapped log extent is the true one plus error of SD tau;
  true extents are drawn given the mapped ones (classical measurement error), each person's
  log share is their disattenuated slope times the true log extent plus their own noise, and
  residuals are refitted on the mapped extents, exactly as for the data, so the only thing
  shared across people is the mapping error;
- the null uses the single-mapper tau even though the main extent is the two mappers'
  geometric mean (whose error would be tau / sqrt(2) if independent), and it is repeated with
  tau scaled up, to show how much larger the mapping error would have to be to explain the
  observed agreement. Two mappers reading the same annotation can share errors, which
  independent-error tau would not see.

Tuning participants only; P1 scaffold only (the mapping is of P1's episodes).
"""

import csv
import json
import math
import os
import random
import statistics
import sys

from common import TUNE, enter_work_dir, load_leaves
from film_map_input import TABLE, map_dir
from nodes import (
    load_scenes,
    add_residuals,
    mean_pairwise,
    node_table,
    pairwise_consistency,
    scaffold,
)
from trees import spearman

SEGMENTS = 1000
LEVELS = ("high", "medium", "low")
# Absolute log-extent error SDs tried beside the estimate. Larger values push the reliability
# to its floor, where the null model no longer describes anything.
SWEEP = (0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5)


def parse_map(lines, episodes):
    """{episode: [(a, b), ...] or None} from CODE<TAB>RANGES<TAB>CONFIDENCE<TAB>NOTE lines.

    Raises ValueError on an unknown, repeated or missing code, a range outside 1..1000 or
    reversed, or a confidence not in high/medium/low."""
    out, conf = {}, {}
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        f = line.rstrip("\n").split("\t")
        if len(f) < 3:
            raise ValueError(f"line {n}: expected CODE, RANGES, CONFIDENCE")
        code, ranges, c = f[0].strip(), f[1].strip(), f[2].strip()
        if code not in episodes:
            raise ValueError(f"line {n}: unknown episode {code!r}")
        if code in out:
            raise ValueError(f"line {n}: {code} repeated")
        if c not in LEVELS:
            raise ValueError(f"line {n}: confidence {c!r}")
        if ranges == "NONE":
            out[code] = None
        else:
            rs = []
            for part in ranges.split(","):
                ends = part.strip().split("-")  # "262" is the range 262-262
                if len(ends) not in (1, 2):
                    raise ValueError(f"line {n}: bad range {part!r}")
                a, b = int(ends[0]), int(ends[-1])
                if not 1 <= a <= b <= SEGMENTS:
                    raise ValueError(f"line {n}: bad range {part!r}")
                rs.append((a, b))
            out[code] = rs
        conf[code] = c
    missing = [c for c in episodes if c not in out]
    if missing:
        raise ValueError(f"episodes missing: {missing}")
    return out, conf


def segment_seconds(path):
    """{segment: seconds} from the Musz & Chen table (its clock restarts for part 2, so a
    segment's length is its own end minus start)."""
    with open(path, newline="") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    head = [h.strip() for h in rows[0]]
    i, t0, t1 = (
        head.index("Segment Number"),
        head.index("Start Time (s)"),
        head.index("End Time (s)"),
    )
    return {int(r[i]): float(r[t1]) - float(r[t0]) for r in rows[1:]}


def extent(ranges, seconds, film):
    """Fraction of the film covered by the union of the ranges; None for NONE."""
    if ranges is None:
        return None
    segs = {k for a, b in ranges for k in range(a, b + 1)}
    return sum(seconds[k] for k in segs) / film


def scene_extent(r1, r2, scene_of, scene_seconds, film):
    """A coarser, still recall-blind definition: the whole Musz & Chen scenes that either
    mapper's ranges touch, as a fraction of the film."""
    segs = {k for rs in (r1, r2) for a, b in rs for k in range(a, b + 1)}
    return sum(scene_seconds[k] for k in {scene_of[g] for g in segs}) / film


def overlap(r1, r2):
    """Segment Jaccard of two range lists (None when either is NONE)."""
    if r1 is None or r2 is None:
        return None
    s1 = {k for a, b in r1 for k in range(a, b + 1)}
    s2 = {k for a, b in r2 for k in range(a, b + 1)}
    return len(s1 & s2) / len(s1 | s2)


def mapping_tau(ext_a, ext_b):
    """Single-mapper SD of log-extent error, from SD(log A - log B) / sqrt(2)."""
    d = [
        math.log(ext_a[c]) - math.log(ext_b[c])
        for c in ext_a
        if ext_a[c] and ext_b.get(c)
    ]
    return statistics.stdev(d) / math.sqrt(2) if len(d) >= 3 else None


def log_diff_sd(e1, e2):
    """SD over shared episodes of log e1 - log e2: how far two extent definitions move an
    episode's log length relative to the others (a constant factor between them drops out)."""
    d = [math.log(e1[c]) - math.log(e2[c]) for c in e1 if e1[c] and e2.get(c)]
    return statistics.pstdev(d)


def drop_one(table, people, episodes):
    """Residual consistency with each episode left out (residuals refitted): min, max and the
    episode whose removal lowers it most."""
    vals = {}
    for c in episodes:
        sub = {s: {k: dict(r) for k, r in table[s].items() if k != c} for s in people}
        add_residuals(sub, people)
        vals[c] = mean_pairwise(residual_values(sub, people), people)
    worst = min(vals, key=vals.get)
    return {"min": vals[worst], "max": max(vals.values()), "min_without": worst}


def residual_values(table, people):
    return {
        s: {
            c: r["resid"]
            for c, r in table[s].items()
            if r["recalled"] and r.get("resid") is not None
        }
        for s in people
    }


MIN_RELIABILITY = 0.2


def null_model(table, people, tau):
    """Fit the mapping-error null: (per-person fits, extent model).

    Classical measurement error: log mapped extent = log true extent + error (SD tau). Over the
    mapped episodes, with mean m and variance V of the log mapped extent, reliability
    lam = (V - tau^2) / V (floored at MIN_RELIABILITY), true | mapped ~ N(m + lam (x - m),
    lam tau^2). A person's fitted slope b_hat is attenuated, so the true slope is b_hat / lam,
    and the residual variance on mapped extents is b^2 lam tau^2 + noise, so the noise variance
    is the observed residual variance minus b^2 lam tau^2 (floored at 5% of it)."""
    xs = {}
    for s in people:
        for c, r in table[s].items():
            if r["recalled"] and r["share"] and r["extent"]:
                xs[c] = math.log(r["extent"])
    m, v = statistics.mean(xs.values()), statistics.pvariance(xs.values())
    lam = max((v - tau * tau) / v, MIN_RELIABILITY)
    fits = {}
    for s in people:
        rows = [
            (c, r)
            for c, r in table[s].items()
            if r["recalled"] and r["share"] and r["extent"]
        ]
        x = [math.log(r["extent"]) for _, r in rows]
        y = [math.log(r["share"]) for _, r in rows]
        mx, my = statistics.mean(x), statistics.mean(y)
        b_hat = sum((u - mx) * (w - my) for u, w in zip(x, y)) / sum(
            (u - mx) ** 2 for u in x
        )
        a = my - b_hat * mx
        # n - 2 degrees of freedom: a and b_hat were fitted on these points
        resid_var = sum((w - a - b_hat * u) ** 2 for u, w in zip(x, y)) / (len(x) - 2)
        b = b_hat / lam
        noise_var = max(resid_var - b * b * lam * tau * tau, 0.05 * resid_var)
        fits[s] = ([c for c, _ in rows], x, b, math.sqrt(noise_var))
    return fits, {"x": xs, "mean": m, "lam": lam, "sd": math.sqrt(lam) * tau}


def draw_true(model, rng):
    """One draw of the true log extents given the mapped ones: N(m + lam (x - m), lam tau^2)."""
    lam, m, sd = model["lam"], model["mean"], model["sd"]
    return {c: m + lam * (x - m) + rng.gauss(0, sd) for c, x in model["x"].items()}


def simulate_null(fits, model, people, rng, sims=1000):
    """Mean pairwise residual Spearman when only shared mapping error links people: each
    draw picks true extents given the mapped ones, shares from the true extents with each
    person's own noise, and refits residuals on the mapped extents, as for the data."""
    out = []
    for _ in range(sims):
        true = draw_true(model, rng)
        vals = {}
        for s in people:
            cs, x, b, noise = fits[s]
            y = [b * true[c] + rng.gauss(0, noise) for c in cs]
            mx, my = statistics.mean(x), statistics.mean(y)
            sxx = sum((u - mx) ** 2 for u in x)
            bb = sum((u - mx) * (w - my) for u, w in zip(x, y)) / sxx
            aa = my - bb * mx
            vals[s] = {c: w - aa - bb * u for c, u, w in zip(cs, x, y)}
        out.append(mean_pairwise(vals, people))
    return out


def calibrated(obs, null):
    return {
        "null_mean": statistics.mean(null),
        "null_p95": sorted(null)[int(0.95 * len(null))],
        "p": (1 + sum(x >= obs for x in null)) / (1 + len(null)),
    }


def break_even(mapping_null, alpha=0.05):
    """Smallest tried tau (keys are tau to 3 decimals) whose null p exceeds alpha, or None."""
    for key in sorted(mapping_null, key=float):
        if mapping_null[key]["p"] > alpha:
            return float(key)
    return None


def analyse(table, people, taus, seed=11, sims=1000, shuffles=1000):
    """Residual consistency on a fixed-extent table: observed, shuffle null, and the
    mapping-error null at each tau in `taus` (keyed by its value to 3 decimals)."""
    rng = random.Random(seed)
    slopes = add_residuals(table, people)
    obs = mean_pairwise(residual_values(table, people), people)
    out = {
        "observed": obs,
        "slopes": slopes,
        "shuffle": pairwise_consistency(table, "resid", people, rng, shuffles),
        "mapping_null": {},
    }
    for t in taus:
        fits, model = null_model(table, people, t)
        res = calibrated(obs, simulate_null(fits, model, people, rng, sims))
        res["reliability"] = model["lam"]
        out["mapping_null"][f"{t:.3f}"] = res
    out["break_even_tau"] = break_even(out["mapping_null"])
    # the null runs about 7% at a nominal 5% in a data-like regime (test_filmmap), so the
    # stricter margin is reported too
    out["break_even_tau_01"] = break_even(out["mapping_null"], alpha=0.01)
    return out


def main():
    out_name = sys.argv[1] if len(sys.argv) > 1 else "filmmap.json"
    enter_work_dir()
    leaves = load_leaves()
    codes, runs_of = scaffold("P1")
    episodes = [c for c in codes if len(c) > 1]
    seconds = segment_seconds(os.path.join("..", TABLE))
    film = sum(seconds.values())
    md = map_dir()
    maps, conf = {}, {}
    for k in ("A", "B"):
        with open(os.path.join(md, k, "map.txt")) as f:
            maps[k], conf[k] = parse_map(f.read().splitlines(), episodes)
    ext = {k: {c: extent(maps[k][c], seconds, film) for c in episodes} for k in maps}
    both = [c for c in episodes if ext["A"][c] and ext["B"][c]]
    ext["AB"] = {
        c: math.sqrt(ext["A"][c] * ext["B"][c]) if c in both else None for c in episodes
    }
    scene_of, scene_seconds, _ = load_scenes(os.path.join("..", TABLE))
    ext["scene"] = {
        c: scene_extent(maps["A"][c], maps["B"][c], scene_of, scene_seconds, film) if c in both else None
        for c in episodes
    }
    tau = mapping_tau(ext["A"], ext["B"])
    agreement = {
        "episodes": len(episodes),
        "none": {k: sum(maps[k][c] is None for c in episodes) for k in maps},
        "low_confidence": {k: sum(conf[k][c] == "low" for c in episodes) for k in maps},
        "both_mapped": len(both),
        "log_extent_rho": spearman(
            [ext["A"][c] for c in both], [ext["B"][c] for c in both]
        ),
        "segment_jaccard_median": statistics.median(
            overlap(maps["A"][c], maps["B"][c]) for c in both
        ),
        "tau": tau,
        "abs_log_ratio_median": statistics.median(
            abs(math.log(ext["A"][c] / ext["B"][c])) for c in both
        ),
    }
    with open("nodes-20261219.json") as f:
        prior = json.load(f)["scaffolds"]
    vs_recall = {}
    for mode in ("scene", "span"):
        pn = prior[f"P1/{mode}"]["per_node"]
        cs = [c for c in both if pn[c]["extent_median"]]
        vs_recall[mode] = {
            "n": len(cs),
            "rho": spearman(
                [ext["AB"][c] for c in cs], [pn[c]["extent_median"] for c in cs]
            ),
            "log_diff_sd": log_diff_sd(ext["AB"], {c: pn[c]["extent_median"] for c in cs}),
        }
    agreement["scene_vs_AB_log_diff_sd"] = log_diff_sd(ext["AB"], ext["scene"])
    agreement["AB_log_extent_sd"] = statistics.pstdev(math.log(ext["AB"][c]) for c in both)
    results, per_node = {}, {}
    for k in ("AB", "A", "B", "scene"):
        table = node_table(runs_of, leaves, episodes, TUNE, fixed_extent=ext[k])
        results[k] = analyse(table, TUNE, (tau, *SWEEP))
        results[k]["drop_one"] = drop_one(table, TUNE, both)
        if k == "AB":
            per_node = {
                c: {
                    "extent": ext["AB"][c],
                    "recalled_by": sum(table[s][c]["recalled"] for s in TUNE),
                    "resid_median": statistics.median(rs)
                    if (
                        rs := [
                            table[s][c]["resid"]
                            for s in TUNE
                            if table[s][c].get("resid") is not None
                        ]
                    )
                    else None,
                }
                for c in episodes
            }
    out = {
        "people": TUNE,
        "film_seconds": film,
        "agreement": agreement,
        "blind_vs_recall_extent": vs_recall,
        "extents": ext,
        "residual_consistency": results,
        "per_node": per_node,
    }
    with open(os.path.join(md, out_name), "w") as f:
        json.dump(out, f, indent=1)
    report(out)


def report(out):
    a = out["agreement"]
    print(
        f"mappers: {a['both_mapped']}/{a['episodes']} both mapped, NONE {a['none']}, low {a['low_confidence']}"
    )
    print(
        f"  log-extent rho {a['log_extent_rho']:.2f}, median Jaccard {a['segment_jaccard_median']:.2f}, "
        f"median |log A/B| {a['abs_log_ratio_median']:.2f}, tau {a['tau']:.2f}"
    )
    print(f"  SD log extent {a['AB_log_extent_sd']:.2f}; scene-snapped vs AB log-diff SD {a['scene_vs_AB_log_diff_sd']:.2f}")
    for m, v in out["blind_vs_recall_extent"].items():
        print(f"  blind vs PR #44 {m} extent: rho {v['rho']:.2f}, log-diff SD {v['log_diff_sd']:.2f} (n {v['n']})")
    for k, r in out["residual_consistency"].items():
        print(
            f"\n== extent {k}: residual consistency {r['observed']:.3f}; shuffle null {r['shuffle']['null_mean']:.3f} p {r['shuffle']['p']:.3f}"
        )
        print(f"   smallest tau with mapping-null p > 0.05: {r['break_even_tau']}")
        d = r["drop_one"]
        print(f"   drop one episode: {d['min']:.3f}..{d['max']:.3f} (lowest without {d['min_without']})")
        print("   slopes " + " ".join(f"{s}:{v:.2f}" for s, v in r["slopes"].items()))
        for sc, n in r["mapping_null"].items():
            print(
                f"   mapping null tau {sc}: reliability {n['reliability']:.2f}, mean {n['null_mean']:.3f}, 95th {n['null_p95']:.3f}, p {n['p']:.3f}"
            )
    pn = out["per_node"]
    ranked = sorted(
        (v["resid_median"], c) for c, v in pn.items() if v["resid_median"] is not None
    )
    print("\nunder-told (chat only):", " ".join(c for _, c in ranked[:5]))
    print("over-told (chat only):", " ".join(c for _, c in ranked[::-1][:5]))


if __name__ == "__main__":
    main()
