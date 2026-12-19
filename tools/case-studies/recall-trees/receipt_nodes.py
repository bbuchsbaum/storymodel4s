"""Numbers-only receipt for the 2026-12-19 run: level-metric agreement and node measures.

Run (after compare.py results-20261219.json and nodes.py nodes-20261219.json):
    python3 tools/case-studies/recall-trees/receipt_nodes.py \
        docs/refactor/evidence/recall-nodes-20261219/receipt.json

Why: the inputs and outputs stay in the ignored data root; this pins them by hash and carries
only codes and numbers (no codebook descriptions, no recall text).
"""

import hashlib
import json
import os
import statistics
import sys

from common import TUNE, enter_work_dir

FILES = [
    "leaves.json",
    "p1_codebook.txt",
    "p1_labels.txt",
    "p2/p2_output.txt",
    "results-20261219.json",
    "nodes-20261219.json",
    "../Sherlock_Segments_1000_NN_2017.tsv",
]


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def agreement_means(agreement, subjects):
    out = {}
    pairs = sorted({k.split("/")[0] for k in agreement})
    for p in pairs:
        rows = [
            r
            for k, r in agreement.items()
            if k.startswith(p + "/") and k.split("/")[1] in subjects
        ]
        if rows:
            out[p] = {key: statistics.mean(r[key] for r in rows) for key in rows[0]}
            out[p]["n"] = len(rows)
    return out


def main():
    out_path = os.path.abspath(sys.argv[1])
    enter_work_dir()
    with open("results-20261219.json") as f:
        res = json.load(f)
    with open("nodes-20261219.json") as f:
        nodes = json.load(f)
    receipt = {
        "note": "Numbers, codes and hashes only; every file named here is in the ignored data root.",
        "work_dir": "<data root>/sherlock/recall-trees-20261218",
        "tuning_participants": TUNE,
        "sha256": {p: sha256(p) for p in FILES},
        "agreement_tuning6": agreement_means(res["agreement"], set(TUNE)),
        "agreement_P1~P2_all17": agreement_means(
            {k: v for k, v in res["agreement"].items() if k.startswith("P1~P2/")},
            {k.split("/")[1] for k in res["agreement"]},
        ),
        "validity_size": {
            k: v for k, v in res["validity"].items() if k.split("/")[1] in TUNE
        },
        "validity_level": {
            k: v for k, v in res["validity_level"].items() if k.split("/")[1] in TUNE
        },
        "film": {"scenes": nodes["scenes"], "film_seconds": nodes["film_seconds"]},
        "nodes": nodes["scaffolds"],
        "node_residuals": {
            name: {c: [rows[s][c]["resid"] for s in TUNE] for c in rows[TUNE[0]]}
            for name, rows in nodes["rows"].items()
        },
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(receipt, f, indent=1)
        f.write("\n")
    print("wrote", out_path)


if __name__ == "__main__":
    main()
