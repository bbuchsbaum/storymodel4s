"""Per-person recall, compression and order at each node of a pooled scaffold.

Run: python3 tools/case-studies/recall-trees/nodes.py [OUT.json, default nodes.json]

Why: a pooled scaffold names the same story stretch for everyone, so it can serve as a
coordinate system. This asks, for the tuning participants only, how people differ in which
episodes they recall, how much they say about each, and in what order, and whether the amount
said is consistent across people once the episode's film length is accounted for.

For each scaffold (P1, then P2 as a replication), participant s and episode c:
- recalled: s has at least one utterance coded c (bare-act summaries are counted apart);
- words: words in s's utterances coded c; share = words / all of s's story words;
- extent: c's film extent in Musz & Chen segments, from the OTHER participants' human spans
  (10th percentile of starts to 90th of ends, over at least 3 utterances from at least 2
  people), so a person's own spans never set the length they are scored against;
- ratio: log(share / (extent / film length)); above 0 means more said than the length implies;
- runs: separate stretches of recall coded c; revisits = runs - 1.
Order per person: Kendall tau between codebook order and first-mention order.

Consistency across people (mean pairwise Spearman over episodes both people recalled), each
against a null that shuffles each person's values across their recalled episodes:
- share: driven partly by film length;
- residual: each person's log share regressed on log extent; the residual is how much more or
  less that person said than film length predicts. Correlating ratios instead would be
  circular: every person's ratio subtracts the same per-episode extent, which correlates them
  even when the shares are noise.
Per person, the regression slope says how words scale with film length (1 = proportionally).
Recall consistency: variance across episodes of how many people recalled them, against a null
that shuffles each person's recalled set across episodes (keeping how many they recalled).
"""

import json
import math
import random
import re
import statistics
import sys
from itertools import combinations

from common import TUNE, enter_work_dir, load_leaves
from trees import parse_labels, spearman

FILM_SEGMENTS = 1000
MIN_UTTS, MIN_PEOPLE = 3, 2
CODE = re.compile(r"^([A-Z])(\d*)\s")


def codebook_codes(lines):
    """Codes in codebook order, from lines starting 'A  ...' or 'A1   ...'; X excluded."""
    out = []
    for line in lines:
        m = CODE.match(line)
        if m and m.group(1) != "X":
            out.append(m.group(1) + m.group(2))
    return out


def merged(runs, skip=("X",)):
    """Runs of one code joined when adjacent or separated only by `skip` (non-story) runs.

    Joined runs keep their own utterance ranges, so an aside is never counted as episode
    speech; only the run count (and so revisits) sees through it.
    """
    out = []
    for a, b, c in runs:
        if c in skip:
            continue
        if out and out[-1][0] == c:
            out[-1][1].append((a, b))
        else:
            out.append((c, [(a, b)]))
    return out


def quantile(v, q):
    """Nearest-rank quantile trimmed the same number of values from each end.

    The lower tail index is floor(q * (n - 1) + 0.5); an upper quantile mirrors the matching
    lower one, so q and 1 - q always drop equal counts (round() would round halves to even).
    """
    v = sorted(v)
    n = len(v)
    tail = round(min(q, 1 - q), 9)  # 1 - 0.9 is not exactly 0.1 in floating point
    k = math.floor(tail * (n - 1) + 0.5)
    return v[k] if q <= 0.5 else v[n - 1 - k]


def thin(spans):
    return len(spans) < MIN_UTTS or len({p for p, _, _ in spans}) < MIN_PEOPLE


def span_extent(spans):
    """Recalled film extent, as a fraction of the film: the 10th percentile of the spans' starts
    to the 90th of their ends. It widens with how much of the film recall covered, so a shared
    misestimate moves every person's residual the same way. None when too thin."""
    if thin(spans):
        return None
    lo = quantile([a for _, a, _ in spans], 0.1)
    hi = quantile([b for _, _, b in spans], 0.9)
    return max(hi - lo + 1, 1) / FILM_SEGMENTS


def load_scenes(path):
    """(scene of each segment, seconds of each scene, film seconds) from the Musz & Chen
    segment table, whose "Scene Segments" column names a scene at its first segment."""
    import csv

    with open(path, newline="") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    head = [h.strip() for h in rows[0]]
    col, t0, t1 = head.index("Scene Segments"), head.index("Start Time (s)"), head.index("End Time (s)")
    seg_col = head.index("Segment Number")
    if not rows[1][col].strip():
        raise ValueError("the first segment does not start a scene")
    scene_of, seconds, k = {}, {}, 0
    for r in rows[1:]:
        if r[col].strip():
            k += 1
        seg = int(r[seg_col])
        scene_of[seg] = k
        seconds[k] = seconds.get(k, 0) + float(r[t1]) - float(r[t0])
    return scene_of, seconds, sum(seconds.values())


def scene_extent_fn(scene_of, seconds, film_seconds, min_share=0.2):
    # The share counts utterances, so one verbose person can carry a scene past the threshold.
    """Film extent from the film's own scene durations: the scenes holding at least `min_share`
    of the spans' midpoints, as a fraction of the film. Recall picks the scenes; their length
    comes from the film, not from how widely recall spread."""

    def f(spans):
        if thin(spans):
            return None
        counts = {}
        for _, a, b in spans:
            k = scene_of[round((a + b) / 2)]
            counts[k] = counts.get(k, 0) + 1
        keep = [k for k, n in counts.items() if n >= min_share * len(spans)]
        return sum(seconds[k] for k in keep) / film_seconds

    return f


def kendall_tau(x, y):
    """Tau-a over pairs; None for fewer than 2 items."""
    n = len(x)
    if n < 2:
        return None
    conc = sum(
        ((x[i] - x[j]) * (y[i] - y[j]) > 0) - ((x[i] - x[j]) * (y[i] - y[j]) < 0)
        for i, j in combinations(range(n), 2)
    )
    return conc / (n * (n - 1) / 2)


def node_table(runs_of, leaves, episodes, people, extent_of=span_extent, fixed_extent=None):
    """{person: {episode: row}} for the given people. extent_of maps the other participants'
    (participant, start, end) spans for an episode to a fraction of the film, or None.
    fixed_extent, when given, is {episode: fraction or None} set without recall and used
    instead, the same for every person."""
    words = {s: {u["i"]: len(u["text"].split()) for u in leaves[s]} for s in people}
    span = {
        s: {
            u["i"]: (u["ms"], u["me"])
            for u in leaves[s]
            if u["ms"] is not None and u["me"] is not None
        }
        for s in people
    }
    spans_of = {c: [] for c in episodes}
    for s in people:
        for a, b, c in runs_of[s]:
            if c in spans_of:
                spans_of[c] += [
                    (s, *span[s][i]) for i in range(a, b + 1) if i in span[s]
                ]
    table = {}
    for s in people:
        runs = merged(runs_of[s])
        ep_set = set(episodes)
        episode_words = sum(  # the denominator: words coded to any episode (no bare-act summaries)
            words[s][i] for c, rs in runs if c in ep_set for a, b in rs for i in range(a, b + 1)
        )
        rows = {}
        for c in episodes:
            mine = [rs for cc, rs in runs if cc == c]
            ranges = [ab for rs in mine for ab in rs]
            w = sum(words[s][i] for a, b in ranges for i in range(a, b + 1))
            if fixed_extent is not None:
                if c not in fixed_extent:
                    raise KeyError(f"fixed_extent has no entry for {c}")
                ext = fixed_extent[c]
            else:
                ext = extent_of([x for x in spans_of[c] if x[0] != s])
            share = w / episode_words if episode_words else None
            ratio = math.log(share / ext) if share and ext else None
            rows[c] = {
                "recalled": bool(mine),
                "utterances": sum(b - a + 1 for a, b in ranges),
                "words": w,
                "share": share,
                "extent": ext,
                "ratio": ratio,
                "runs": len(mine),
                "first": ranges[0][0] if ranges else None,
            }
        table[s] = rows
    return table


def order_tau(rows, episodes):
    rec = [c for c in episodes if rows[c]["recalled"]]
    return kendall_tau(
        [episodes.index(c) for c in rec], [rows[c]["first"] for c in rec]
    )


def mean_pairwise(vals, people):
    """Mean over pairs of people of the Spearman of their {episode: value} maps, over the
    episodes both have (pairs sharing fewer than 4 are skipped); NaN when no pair qualifies."""
    rs = []
    for a, b in combinations(people, 2):
        common = sorted(set(vals[a]) & set(vals[b]))
        if len(common) >= 4:
            r = spearman([vals[a][c] for c in common], [vals[b][c] for c in common])
            if r == r:
                rs.append(r)
    return statistics.mean(rs) if rs else float("nan")


def pairwise_consistency(table, key, people, rng, shuffles=1000):
    """Mean pairwise Spearman of `key` over shared recalled episodes, and its shuffle null."""

    def stat(vals):
        return mean_pairwise(vals, people)

    vals = {
        s: {
            c: r[key]
            for c, r in table[s].items()
            if r["recalled"] and r[key] is not None
        }
        for s in people
    }
    obs = stat(vals)
    null = []
    for _ in range(shuffles):
        sh = {}
        for s in people:
            cs = list(vals[s])
            v = [vals[s][c] for c in cs]
            rng.shuffle(v)
            sh[s] = dict(zip(cs, v))
        null.append(stat(sh))
    p = (1 + sum(x >= obs for x in null)) / (1 + len(null))
    return {"observed": obs, "null_mean": statistics.mean(null), "p": p}


def recall_consistency(table, episodes, people, rng, shuffles=1000):
    """Variance across episodes of how many people recalled each, against a shuffle null."""

    def var(sets):
        return statistics.pvariance(
            [sum(c in sets[s] for s in people) for c in episodes]
        )

    sets = {s: {c for c in episodes if table[s][c]["recalled"]} for s in people}
    obs = var(sets)
    null = []
    for _ in range(shuffles):
        null.append(var({s: set(rng.sample(episodes, len(sets[s]))) for s in people}))
    p = (1 + sum(x >= obs for x in null)) / (1 + len(null))
    return {"observed": obs, "null_mean": statistics.mean(null), "p": p}


def ols(x, y):
    """Slope and intercept of y on x; None when x has no spread."""
    mx, my = statistics.mean(x), statistics.mean(y)
    sxx = sum((a - mx) ** 2 for a in x)
    if sxx == 0:
        return None
    slope = sum((a - mx) * (b - my) for a, b in zip(x, y)) / sxx
    return slope, my - slope * mx


def add_residuals(table, people):
    """Set row["resid"] (log share minus its fit on log extent) per person; return slopes."""
    slopes = {}
    for s in people:
        rows = [r for r in table[s].values() if r["recalled"] and r["share"] and r["extent"]]
        for r in table[s].values():
            r["resid"] = None
        fit = ols([math.log(r["extent"]) for r in rows], [math.log(r["share"]) for r in rows]) if len(rows) >= 3 else None
        slopes[s] = fit[0] if fit else None
        if fit:
            for r in rows:
                r["resid"] = math.log(r["share"]) - (fit[1] + fit[0] * math.log(r["extent"]))
    return slopes


def summarize(name, table, episodes, people, seed=5):
    rng = random.Random(seed)
    slopes = add_residuals(table, people)
    per_node = {}
    for c in episodes:
        rows = [table[s][c] for s in people]
        exts = [r["extent"] for r in rows if r["extent"] is not None]
        ratios = [r["ratio"] for r in rows if r["ratio"] is not None]
        per_node[c] = {
            "recalled_by": sum(r["recalled"] for r in rows),
            "extent_median": statistics.median(exts) if exts else None,
            "ratio_median": statistics.median(ratios) if ratios else None,
            "revisits": sum(max(r["runs"] - 1, 0) for r in rows),
        }
    rec_by = [
        per_node[c]["recalled_by"] for c in episodes if per_node[c]["extent_median"]
    ]
    ext = [
        per_node[c]["extent_median"] for c in episodes if per_node[c]["extent_median"]
    ]
    per_person = {
        s: {
            "episodes_recalled": sum(table[s][c]["recalled"] for c in episodes),
            "order_tau": order_tau(table[s], episodes),
            "revisits": sum(max(table[s][c]["runs"] - 1, 0) for c in episodes),
            "extent_slope": slopes[s],
        }
        for s in people
    }
    return {
        "scaffold": name,
        "episodes": len(episodes),
        "episodes_with_extent": len(ext),
        "per_person": per_person,
        "per_node": per_node,
        "recall_vs_extent_rho": spearman(rec_by, ext),
        "recall_consistency": recall_consistency(table, episodes, people, rng),
        "share_consistency": pairwise_consistency(table, "share", people, rng),
        "residual_consistency": pairwise_consistency(table, "resid", people, rng),
    }


def scaffold(name):
    if name == "P1":
        with open("p1_codebook.txt") as f:
            codes = codebook_codes(f.read().splitlines())
        return codes, parse_labels("p1_labels.txt")
    with open("p2/p2_output.txt") as f:
        lines = f.read().splitlines()
    codes = codebook_codes(lines[: lines.index("# LABELS")])
    return codes, parse_labels("p2/p2_output.txt", "# LABELS")


EXTENTS = ("scene", "span")


def main():
    out_name = sys.argv[1] if len(sys.argv) > 1 else "nodes.json"
    enter_work_dir()
    leaves = load_leaves()
    scene_of, seconds, film = load_scenes("../Sherlock_Segments_1000_NN_2017.tsv")
    extent_fns = {"scene": scene_extent_fn(scene_of, seconds, film), "span": span_extent}
    for share in (0.1, 0.3):
        extent_fns[f"scene{share}"] = scene_extent_fn(scene_of, seconds, film, share)
    out = {"people": TUNE, "scenes": len(seconds), "film_seconds": film, "scaffolds": {}, "rows": {}}
    for name in ("P1", "P2"):
        codes, runs_of = scaffold(name)
        episodes = [c for c in codes if len(c) > 1]
        for mode in extent_fns:
            key = f"{name}/{mode}"
            table = node_table(runs_of, leaves, episodes, TUNE, extent_fns[mode])
            summ = summarize(key, table, episodes, TUNE)
            out["scaffolds"][key] = summ
            out["rows"][key] = table
            report(key, summ, episodes)
    with open(out_name, "w") as f:
        json.dump(out, f, indent=1)


def report(name, summ, episodes):
    print(
        f"\n== {name}: {len(episodes)} episodes, {summ['episodes_with_extent']} with a film extent =="
    )
    for s, r in summ["per_person"].items():
        print(
            f"  {s}: recalled {r['episodes_recalled']}/{len(episodes)}, order tau {r['order_tau']:.2f}, revisits {r['revisits']}, extent slope {r['extent_slope']:.2f}"
        )
    print(f"  recall vs extent: rho {summ['recall_vs_extent_rho']:.2f}")
    for key in ("recall_consistency", "share_consistency", "residual_consistency"):
        c = summ[key]
        print(
            f"  {key}: observed {c['observed']:.3f}  null {c['null_mean']:.3f}  p {c['p']:.3f}"
        )


if __name__ == "__main__":
    main()
