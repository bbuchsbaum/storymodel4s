"""Check a scaffold's codes against the Musz & Chen human movie-segment spans.

Run: python3 tools/case-studies/recall-trees/validity.py p1_labels.txt
     python3 tools/case-studies/recall-trees/validity.py p2/p2_output.txt "# LABELS"

Why: a coordinate system is only useful if its codes mean the same film stretch for everyone.
Prints each code's median and interquartile range of utterance movie midpoints, the Spearman
of codebook order against median position, and the share of utterances whose span lies far
outside their code's pooled range.
"""

import statistics
import sys

from common import enter_work_dir, load_leaves
from trees import parse_labels, spearman


def order_key(c):
    return (c[0], int(c[1:]) if c[1:].isdigit() else -1)


def main():
    path, section = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else None)
    enter_work_dir()
    leaves = load_leaves()
    lab = parse_labels(path, section)
    code_of = {}
    for s, runs in lab.items():
        for a, b, c in runs:
            for i in range(a, b + 1):
                code_of[(s, i)] = c
    mids = {}
    for s, us in leaves.items():
        for u in us:
            if u["ms"] is None or u["me"] is None:
                continue
            mids.setdefault(code_of[(s, u["i"])], []).append((u["ms"] + u["me"]) / 2)
    codes = sorted(mids, key=order_key)
    print(f"{'code':5}{'n':>5}{'median':>8}{'IQR':>14}")
    for c in codes:
        v = sorted(mids[c])
        q = statistics.quantiles(v, n=4) if len(v) > 1 else [v[0]] * 3
        print(f"{c:5}{len(v):5}{q[1]:8.0f}   {q[0]:5.0f}-{q[2]:<5.0f}")
    story = [c for c in codes if c != "X"]
    rho = spearman(list(range(len(story))), [statistics.median(mids[c]) for c in story])
    print("Spearman(codebook order, median movie position) =", round(rho, 3))
    # outliers: utterance midpoint outside its code's pooled 10-90% range widened by 20 segments
    out = tot = 0
    for c in story:
        v = sorted(mids[c])
        if len(v) < 5:
            continue
        lo, hi = v[int(0.1 * len(v))] - 20, v[int(0.9 * len(v)) - 1] + 20
        tot += len(v)
        out += sum(1 for m in v if m < lo or m > hi)
    print(
        f"utterances with a human span far from their code's pooled range: {out}/{tot} = {out / tot:.1%}"
    )


if __name__ == "__main__":
    main()
