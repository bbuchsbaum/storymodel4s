"""Recall trees: parse, build, compare. Experimental, 2026-12-18.

A tree over a recall of n utterances is a nested family of contiguous ranges. Node = (start, end, children).
Distance between utterances i, j = size of the smallest node containing both (root has size n): an ultrametric.
"""
import random
import re
from itertools import combinations


def spearman(x, y):
    def ranks(v):
        order = sorted(range(len(v)), key=lambda k: v[k])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2 + 1
            i = j + 1
        return r

    rx, ry = ranks(x), ranks(y)
    n = len(x)
    mx = sum(rx) / n
    my = sum(ry) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    return sxy / (sxx * syy) ** 0.5 if sxx > 0 and syy > 0 else float("nan")


# ---------- parsing ----------
def parse_runs(line):
    runs = []
    for part in line.split("|"):
        part = part.strip()
        if not part:
            continue
        rng, code = part.split()
        a, b = (rng.split("-") + [rng])[:2] if "-" in rng else (rng, rng)
        runs.append((int(a), int(b), code))
    return runs


def parse_labels(path, section=None):
    out = {}
    on = section is None
    with open(path) as f:
        lines = f.read().splitlines(True)
    for line in lines:
        line = line.rstrip("\n")
        if section and line.startswith("# "):
            on = line.strip() == section
            continue
        if not on or line.startswith("#"):
            continue
        m = re.match(r"^(S\d+):\s*(.*)$", line)
        if m:
            out[m.group(1)] = parse_runs(m.group(2))
    return out


def check_runs(runs, n):
    pos = 1
    for a, b, _ in runs:
        if a != pos or b < a:
            return f"gap/overlap at {a}-{b} (expected start {pos})"
        pos = b + 1
    return None if pos == n + 1 else f"ends at {pos - 1}, n={n}"


def parse_outline(path):
    """Indented outline 'a-b | label' -> list of top-level nodes."""
    stack = [(-1, {"s": None, "e": None, "c": []})]
    with open(path) as f:
        lines = f.read().splitlines(True)
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^(\s*)(\d+)\s*-\s*(\d+)\s*\|?\s*(.*)$", line.rstrip("\n"))
        if not m:
            continue
        depth = len(m.group(1).expandtabs(2)) // 2
        node = {
            "s": int(m.group(2)),
            "e": int(m.group(3)),
            "c": [],
            "label": m.group(4),
        }
        while stack[-1][0] >= depth:
            stack.pop()
        stack[-1][1]["c"].append(node)
        stack.append((depth, node))
    return stack[0][1]["c"]


def check_tree(top, n, allow_flat=False):
    """Coverage errors of a tree over 1..n; empty means valid.

    An empty top level is a flat tree (every utterance a child of the root). It is valid only
    with allow_flat: random_tree can return one, but a coder's outline that parses to nothing
    has failed to parse.
    """
    errs = []

    def chk(nodes, s, e, path):
        pos = s
        for nd in nodes:
            if nd["s"] != pos:
                errs.append(f'{path}: expected {pos}, got {nd["s"]}-{nd["e"]}')
            if nd["e"] < nd["s"]:
                errs.append(f'{path}: empty node {nd["s"]}-{nd["e"]}')
            pos = nd["e"] + 1
            if nd["c"]:
                chk(nd["c"], nd["s"], nd["e"], f'{path}/{nd["s"]}-{nd["e"]}')
        if pos != e + 1:
            errs.append(f"{path}: children end at {pos - 1}, parent ends {e}")

    if top:
        chk(top, 1, n, "root")
    elif not allow_flat:
        errs.append("root: no nodes (outline did not parse?)")
    return errs


# ---------- labels -> tree ----------
def act_of(code):
    return code[0]


def labels_to_tree(runs):
    """root > act runs > episode runs > utterances. Bare-act codes are flat groups under the act."""
    top = []
    for a, b, code in runs:
        act = act_of(code)
        if top and top[-1]["code"] == act and top[-1]["e"] == a - 1:
            top[-1]["e"] = b
        else:
            top.append({"s": a, "e": b, "c": [], "code": act})
        node = top[-1]
        if node["c"] and node["c"][-1]["code"] == code:
            node["c"][-1]["e"] = b
        else:
            node["c"].append({"s": a, "e": b, "c": [], "code": code})
    for nd in top:  # an act node with one child is that child
        if len(nd["c"]) == 1:
            nd["c"] = []
    return top


# ---------- distances ----------
METRICS = ("size", "break", "level")


def tree_metric(top, n, metric="size"):
    """Return d(i, j), a tree distance between utterances i and j (1-based).

    size:  the size of the smallest node containing both (the root has size n). Two utterances
           in one large flat group count as farther apart than two in different children of a
           small node, so sizes are comparable only within one branch.
    break: as size, but neighbours inside one leaf group score 1, below every real break.
           Used for break strength between neighbouring utterances.
    level: 1 inside one leaf group; otherwise 2 + (deepest node depth) - (depth of the smallest
           common node), with top-level nodes at depth 1 and the root at 0. A deeper common node
           is always closer, whatever its size.
    A flat tree (no nodes) puts every utterance in one leaf group: break and level score 1.
    """
    if metric not in METRICS:
        raise ValueError(f"unknown metric {metric!r}")
    chain = [[] for _ in range(n + 1)]  # per utterance: (s, e, depth, is_leaf), smallest first
    deepest = 0

    def walk(nodes, depth):
        nonlocal deepest
        for nd in nodes:
            deepest = max(deepest, depth)
            for i in range(nd["s"], nd["e"] + 1):
                chain[i].append((nd["s"], nd["e"], depth, not nd["c"]))
            walk(nd["c"], depth + 1)

    walk(top, 1)
    for i in range(1, n + 1):
        chain[i].reverse()
    root = (1, n, 0, not top)

    def d(i, j):
        s, e, depth, leaf = next(((s, e, dp, lf) for s, e, dp, lf in chain[i] if s <= j <= e), root)
        if metric == "size":
            return e - s + 1
        if leaf:
            return 1
        return e - s + 1 if metric == "break" else 2 + deepest - depth

    return d


def boundary_profile(top, n):
    """Strength of the break after each utterance i (1..n-1); see tree_metric("break")."""
    d = tree_metric(top, n, "break")
    return [d(i, i + 1) for i in range(1, n)]


def pair_dists(top, n, pairs, metric="size"):
    d = tree_metric(top, n, metric)
    return [d(i, j) for i, j in pairs]


def all_pairs(n, cap=60000, seed=0):
    ps = list(combinations(range(1, n + 1), 2))
    if len(ps) > cap:
        ps = random.Random(seed).sample(ps, cap)
    return ps


# ---------- null ----------
def random_tree(n, K=4, rng=None):
    """Zhong et al. random splitting: K-1 bars among items; stop when a child keeps all or <=1."""
    rng = rng or random.Random()

    def split(s, e):
        m = e - s + 1
        if m <= 1:
            return []
        bars = sorted(rng.sample(range(m + K - 1), K - 1))
        sizes, prev = [], -1
        for b in bars + [m + K - 1]:
            sizes.append(b - prev - 1)
            prev = b
        kids, pos = [], s
        for z in sizes:
            if z == 0:
                continue
            kids.append((pos, pos + z - 1))
            pos += z
        if len(kids) == 1:
            return []
        return [
            {"s": a, "e": b, "c": split(a, b) if b - a + 1 < m else []} for a, b in kids
        ]

    return split(1, n)
