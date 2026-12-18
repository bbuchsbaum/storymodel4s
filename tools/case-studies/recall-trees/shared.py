"""Do isolated trees put their top-level breaks at the same film points across people?

Run: python3 tools/case-studies/recall-trees/shared.py

Why: pooling imposes shared structure by construction. This asks whether trees built from one
recall alone (arms Ia and Ib) already share it. Each top-level break is placed in film time
(Musz & Chen segments, about 3 s each) from its neighbouring utterances. For every ordered pair
of tuning participants, it counts the share of A's breaks within 15 segments of one of B's,
against a null in which B's breaks fall at random utterances.
"""

import random
import statistics

from common import TUNE, enter_work_dir, load_leaves
from trees import check_tree, parse_outline

TOL = 15


def movie_pos(us, i):
    """Film position of the break after utterance i, or None."""
    before = [u for u in us[:i] if u["me"] is not None]
    after = [u for u in us[i:] if u["ms"] is not None]
    a = before[-1]["me"] if before else None
    b = after[0]["ms"] if after else None
    if a is not None and b is not None and abs(a - b) < 60:
        return (a + b) / 2
    return b if b is not None else a


def top_breaks(s, run, n):
    t = parse_outline(f"indep/{s}{run}/tree.txt")
    errs = check_tree(t, n)
    if errs:
        raise SystemExit(f"I{run} {s}: invalid tree {errs[:3]}")
    return [nd["e"] for nd in t[:-1]]


def hit_rate(xs, ys, tol):
    if not xs:
        raise ValueError("no placeable breaks")
    return sum(any(abs(a - b) <= tol for b in ys) for a in xs) / len(xs)


def main():
    enter_work_dir()
    leaves = load_leaves()
    rng = random.Random(3)
    obs, null = [], []
    for run in "ab":
        pos = {
            s: [
                p
                for p in (movie_pos(leaves[s], i) for i in top_breaks(s, run, len(leaves[s])))
                if p is not None
            ]
            for s in TUNE
        }
        for sa in TUNE:
            for sb in TUNE:
                if sa == sb:
                    continue
                obs.append(hit_rate(pos[sa], pos[sb], TOL))
                n = len(leaves[sb])
                nb = len(top_breaks(sb, run, n))
                draws = []
                for _ in range(100):
                    rand = [
                        movie_pos(leaves[sb], i) for i in rng.sample(range(1, n), nb)
                    ]
                    draws.append(
                        hit_rate(
                            pos[sa], [p for p in rand if p is not None] or [1e9], TOL
                        )
                    )
                null.append(statistics.mean(draws))
    print(
        f"top-level breaks of person A within {TOL} segments (~45 s) of a top-level break of person B:"
    )
    print(
        f"  observed {statistics.mean(obs):.2f}   null {statistics.mean(null):.2f}   pairs {len(obs)}"
    )
    print(
        f"  pairs above their null: {sum(o > n for o, n in zip(obs, null))}/{len(obs)}"
    )


if __name__ == "__main__":
    main()
