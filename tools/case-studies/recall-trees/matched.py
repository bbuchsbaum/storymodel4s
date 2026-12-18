"""Granularity-matched boundary agreement; writes matched.json in the work directory.

Run: python3 tools/case-studies/recall-trees/matched.py

Why: the arms cut recall at different granularities, so a rank correlation alone can mix
"disagree" with "cut more finely". Here each tree contributes its k strongest boundaries, with
k set by P1 for that participant (its top-level run breaks, or its leaf-group breaks), and two
trees are scored by F1 with a tolerance of one utterance; the tolerant match may pair one break
with two neighbours. Null: k boundaries at random.
Tuning participants only.
"""

import json
import random
import statistics

from arms import load_arms
from common import TUNE, enter_work_dir, load_leaves
from compare import ARM_PAIRS
from trees import boundary_profile


def ranked_boundaries(t, n, seed=0):
    """Boundaries strongest first; boundary i lies between utterance i and i+1."""
    prof = boundary_profile(t, n)
    rng = random.Random(seed)
    return sorted(range(1, n), key=lambda i: (-prof[i - 1], rng.random()))


def f1(a, b, tol=1):
    def hit(x, ys):
        return any(abs(x - y) <= tol for y in ys)

    p = sum(hit(x, b) for x in a) / len(a)
    r = sum(hit(y, a) for y in b) / len(b)
    return 2 * p * r / (p + r) if p + r else 0.0


def top_level_count(t):
    return len(t) - 1


def run_count(t):
    """Leaf-group boundaries in a labels tree."""
    return sum(max(len(nd["c"]), 1) for nd in t) - 1


def main():
    enter_work_dir()
    leaves = load_leaves()
    n_of = {s: len(us) for s, us in leaves.items()}
    arms, _, _ = load_arms(n_of)
    out = {}
    for k_name in ["acts", "episodes"]:
        for x, y in ARM_PAIRS:
            if x not in arms or y not in arms:
                continue
            vals, nulls = [], []
            for s in TUNE:
                if s not in arms[x] or s not in arms[y]:
                    continue
                n = n_of[s]
                p1 = arms["P1"][s]
                k = top_level_count(p1) if k_name == "acts" else run_count(p1)
                a = ranked_boundaries(arms[x][s], n)[:k]
                b = ranked_boundaries(arms[y][s], n)[:k]
                vals.append(f1(a, b))
                rng = random.Random(7)
                nulls.append(
                    statistics.mean(
                        f1(a, rng.sample(range(1, n), k)) for _ in range(200)
                    )
                )
            out[f"{k_name}:{x}~{y}"] = (
                statistics.mean(vals),
                statistics.mean(nulls),
                vals,
            )
            print(
                f"{k_name:8} {x}~{y}: F1 {statistics.mean(vals):.2f} (null {statistics.mean(nulls):.2f})"
                "  per participant " + " ".join(f"{v:.2f}" for v in vals)
            )
    with open("matched.json", "w") as f:
        json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
