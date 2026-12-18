"""Write a numbers-only receipt of a recall-tree run: file hashes, counts and results.

Run: python3 tools/case-studies/recall-trees/receipt.py docs/refactor/evidence/recall-trees-20261218/receipt.json

Why: the inputs, codebooks, labels and trees hold or paraphrase participant recall and stay in
the ignored data root. The receipt pins exactly which files produced the committed numbers,
without carrying any of their text. Run compare.py and matched.py first.
"""

import glob
import hashlib
import json
import os
import sys

from common import TUNE, enter_work_dir, load_leaves
from trees import parse_labels

FILES = [
    "leaves.json",
    "p1_codebook.txt",
    "p1_labels.txt",
    "p2/input.txt",
    "p2/p2_output.txt",
    "results.json",
    "matched.json",
]


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def codebook_counts(lines):
    """Acts and episodes in a codebook: lines starting with a code like 'A' or 'A1', X excluded."""
    acts = eps = 0
    for line in lines:
        code = line.split()[0] if line.strip() else ""
        if not code or code.startswith("#") or code == "X":
            continue
        if len(code) == 1 and code.isupper():
            acts += 1
        elif code[0].isupper() and code[1:].isdigit():
            eps += 1
    return acts, eps


def main():
    out_path = os.path.abspath(sys.argv[1])
    enter_work_dir()
    leaves = load_leaves()
    files = (
        FILES
        + sorted(glob.glob("indep/*/input.txt"))
        + sorted(glob.glob("indep/*/tree.txt"))
    )
    with open("p1_codebook.txt") as f:
        p1_book = f.read().splitlines()
    with open("p2/p2_output.txt") as f:
        p2_text = f.read().splitlines()
    p2_book = p2_text[: p2_text.index("# LABELS")]
    with open("results.json") as f:
        results = json.load(f)
    with open("matched.json") as f:
        matched = json.load(f)
    receipt = {
        "note": "Numbers and hashes only; every file named here is in the ignored data root.",
        "work_dir": "<data root>/sherlock/recall-trees-20261218",
        "participants": len(leaves),
        "utterances": sum(len(us) for us in leaves.values()),
        "utterances_per_participant": {s: len(us) for s, us in leaves.items()},
        "tuning_participants": TUNE,
        "scaffolds": {
            "P1": dict(zip(("acts", "episodes"), codebook_counts(p1_book))),
            "P2": dict(zip(("acts", "episodes"), codebook_counts(p2_book))),
        },
        "label_runs": {
            "P1": sum(len(r) for r in parse_labels("p1_labels.txt").values()),
            "P2": sum(
                len(r) for r in parse_labels("p2/p2_output.txt", "# LABELS").values()
            ),
        },
        "sha256": {p: sha256(p) for p in files},
        "results": results,
        "matched": {
            k: {"f1": v[0], "null": v[1], "per_participant": v[2]}
            for k, v in matched.items()
        },
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(receipt, f, indent=1, sort_keys=False)
        f.write("\n")
    print("wrote", out_path)


if __name__ == "__main__":
    main()
