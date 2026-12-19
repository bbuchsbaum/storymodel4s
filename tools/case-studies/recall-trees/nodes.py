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


def merged(runs):
    """Runs with adjacent runs of one code joined."""
    out = []
    for a, b, c in runs:
        if out and out[-1][2] == c and out[-1][1] == a - 1:
            out[-1] = (out[-1][0], b, c)
        else:
            out.append((a, b, c))
    return out


def quantile(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(q * len(v)))]


def extent(spans):
    """Film extent from (participant, start, end) spans, or None when too thin."""
    if len(spans) < MIN_UTTS or len({p for p, _, _ in spans}) < MIN_PEOPLE:
        return None
    lo, hi = (
        quantile([a for _, a, _ in spans], 0.1),
        quantile([b for _, _, b in spans], 0.9),
    )
    return max(hi - lo + 1, 1)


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


def node_table(runs_of, leaves, episodes, people):
    """{person: {episode: row}} for the given people."""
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
        story_words = sum(
            words[s][i] for a, b, c in runs if c != "X" for i in range(a, b + 1)
        )
        rows = {}
        for c in episodes:
            mine = [(a, b) for a, b, cc in runs if cc == c]
            w = sum(words[s][i] for a, b in mine for i in range(a, b + 1))
            ext = extent([x for x in spans_of[c] if x[0] != s])
            share = w / story_words if story_words else None
            ratio = math.log(share / (ext / FILM_SEGMENTS)) if share and ext else None
            rows[c] = {
                "recalled": bool(mine),
                "utterances": sum(b - a + 1 for a, b in mine),
                "words": w,
                "share": share,
                "extent": ext,
                "ratio": ratio,
                "runs": len(mine),
                "first": mine[0][0] if mine else None,
            }
        table[s] = rows
    return table


def order_tau(rows, episodes):
    rec = [c for c in episodes if rows[c]["recalled"]]
    return kendall_tau(
        [episodes.index(c) for c in rec], [rows[c]["first"] for c in rec]
    )


def pairwise_consistency(table, key, people, rng, shuffles=1000):
    """Mean pairwise Spearman of `key` over shared recalled episodes, and its shuffle null."""

    def stat(vals):
        rs = []
        for a, b in combinations(people, 2):
            common = sorted(set(vals[a]) & set(vals[b]))
            if len(common) >= 4:
                r = spearman([vals[a][c] for c in common], [vals[b][c] for c in common])
                if r == r:
                    rs.append(r)
        return statistics.mean(rs) if rs else float("nan")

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


def main():
    out_name = sys.argv[1] if len(sys.argv) > 1 else "nodes.json"
    enter_work_dir()
    leaves = load_leaves()
    out = {"people": TUNE, "scaffolds": {}, "rows": {}}
    for name in ("P1", "P2"):
        codes, runs_of = scaffold(name)
        episodes = [c for c in codes if len(c) > 1]
        table = node_table(runs_of, leaves, episodes, TUNE)
        summ = summarize(name, table, episodes, TUNE)
        out["scaffolds"][name] = summ
        out["rows"][name] = table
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
    with open(out_name, "w") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
