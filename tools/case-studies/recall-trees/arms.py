"""Load the four tree-construction arms from the work directory.

Why: compare.py and matched.py must judge exactly the same trees, so both load them here.

P1  pooled scaffold coded in the main session (p1_labels.txt), all 17 participants;
P2  pooled scaffold derived and coded by an independent agent (p2/p2_output.txt), all 17;
Ia, Ib  two independent agents per tuning participant, each building one agglomerative tree
        from that recall alone (indep/<S><a|b>/tree.txt).
Run from the work directory (common.enter_work_dir).
"""

import os

from common import TUNE
from trees import check_runs, check_tree, labels_to_tree, parse_labels, parse_outline


def load_arms(n_of, log=print):
    """Return ({arm: {subject: tree}}, P1 runs, P2 runs). Invalid trees are logged and dropped."""
    arms = {}
    p1 = parse_labels("p1_labels.txt")
    for s, runs in p1.items():
        err = check_runs(runs, n_of[s])
        if err:
            log("P1", s, err)
    arms["P1"] = {
        s: labels_to_tree(r) for s, r in p1.items() if not check_runs(r, n_of[s])
    }
    p2 = {}
    if os.path.exists("p2/p2_output.txt"):
        p2 = parse_labels("p2/p2_output.txt", "# LABELS")
        for s, runs in p2.items():
            err = check_runs(runs, n_of[s])
            if err:
                log("P2", s, err)
        arms["P2"] = {
            s: labels_to_tree(r) for s, r in p2.items() if not check_runs(r, n_of[s])
        }
    for run in "ab":
        arm = {}
        for s in TUNE:
            path = f"indep/{s}{run}/tree.txt"
            if not os.path.exists(path):
                continue
            t = parse_outline(path)
            errs = check_tree(t, n_of[s])
            if errs:
                log(f"I{run}", s, errs[:3])
                continue
            arm[s] = t
        arms[f"I{run}"] = arm
    return arms, p1, p2
