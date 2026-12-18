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
def lca_size_matrix(top, n):
    """For every utterance i, the chain of ancestor ranges (smallest first)."""
    anc = [[] for _ in range(n + 1)]

    def walk(nodes):
        for nd in nodes:
            for i in range(nd["s"], nd["e"] + 1):
                anc[i].append((nd["s"], nd["e"]))
            walk(nd["c"])

    walk(top)
    for i in range(1, n + 1):
        anc[i] = list(reversed(anc[i]))  # smallest first
    return anc


def dist(anc, i, j, n):
    for s, e in anc[i]:
        if s <= j <= e:
            return e - s + 1
    return n


def boundary_profile(top, n):
    """Strength of the break after each utterance i (1..n-1).

    A break between two children of a node scores that node's size, so a break at the top level
    scores n. Two neighbours inside one leaf group are not separated by any node and score 1,
    below every real break; scoring them by the group's size would rank a non-break inside a
    large flat group above a real break inside a smaller node.
    """
    anc = lca_size_matrix(top, n)
    leaf_groups = set()

    def walk(nodes):
        for nd in nodes:
            if nd["c"]:
                walk(nd["c"])
            else:
                leaf_groups.add((nd["s"], nd["e"]))

    walk(top)
    out = []
    for i in range(1, n):
        lca = next(((s, e) for s, e in anc[i] if s <= i + 1 <= e), None)
        out.append(1 if (lca in leaf_groups or (lca is None and not top)) else dist(anc, i, i + 1, n))
    return out


def pair_dists(top, n, pairs):
    anc = lca_size_matrix(top, n)
    return [dist(anc, i, j, n) for i, j in pairs]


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
