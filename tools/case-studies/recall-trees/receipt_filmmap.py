"""Numbers-only receipt for the recall-blind film mapping (2026-12-19), and its README table.

Run (after filmmap.py filmmap-20261219.json):
    python3 tools/case-studies/recall-trees/receipt_filmmap.py \
        docs/refactor/evidence/recall-filmmap-20261219/receipt.json

Why: the mapper inputs, maps and outputs stay in the ignored data root; this pins them by hash
and carries only codes and numbers. It also prints the README's results table from the
receipt, so the README cannot drift from it.
"""

import json
import os
import sys

from common import TUNE, enter_work_dir
from film_map_input import map_dir
from receipt_nodes import sha256

VARIANTS = {"AB": "AB", "A": "A", "B": "B", "scene": "Scene"}


def f2(x):
    return f"{x:.2f}".replace("-0.00", "0.00")


def tables(receipt):
    """Two markdown tables: the observed statistic, and the mapping-error null by tau."""
    rc = receipt["residual_consistency"]
    taus = sorted(rc["AB"]["mapping_null"], key=float)
    shown = taus[:1] + [t for t in taus if float(t) >= 0.3]
    one = [
        "| Extent | Consistency | Shuffle null | Drop one episode | Slopes | Fails at tau (0.01 / 0.05) |",
        "|---|---|---|---|---|---|",
    ]
    two = [
        "| Extent | " + " | ".join(f"tau {float(t):.2f}" for t in shown) + " |",
        "|---|" + "---|" * len(shown),
    ]
    for k, name in VARIANTS.items():
        r = rc[k]
        sl = list(r["slopes"].values())
        be = " / ".join(
            f"{v:.2f}" if v is not None else "not reached"
            for v in (r["break_even_tau_01"], r["break_even_tau"])
        )
        one.append(
            f"| {name} | {r['observed']:.2f} | {f2(r['shuffle']['null_mean'])} "
            f"| {r['drop_one']['min']:.2f}–{r['drop_one']['max']:.2f} "
            f"| {min(sl):.2f}–{max(sl):.2f} | {be} |"
        )
        two.append(
            f"| {name} | "
            + " | ".join(
                f"{f2(r['mapping_null'][t]['null_mean'])} ({r['mapping_null'][t]['p']:.3f})"
                for t in shown
            )
            + " |"
        )
    return "\n".join(one) + "\n\n" + "\n".join(two)


def main():
    out_path = os.path.abspath(sys.argv[1])
    enter_work_dir()
    md = map_dir()
    files = {
        "leaves.json": "leaves.json",
        "p1_codebook.txt": "p1_codebook.txt",
        "p1_labels.txt": "p1_labels.txt",
        "nodes-20261219.json": "nodes-20261219.json",
        "../Sherlock_Segments_1000_NN_2017.tsv": "../Sherlock_Segments_1000_NN_2017.tsv",
    }
    for name in ("input.txt", "A/prompt.txt", "A/map.txt", "B/prompt.txt", "B/map.txt", "filmmap-20261219.json"):
        files[f"../recall-filmmap-20261219/{name}"] = os.path.join(md, name)
    with open(os.path.join(md, "filmmap-20261219.json")) as f:
        res = json.load(f)
    receipt = {
        "note": "Numbers, codes and hashes only; every file named here is in the ignored data root.",
        "work_dir": "<data root>/sherlock/recall-trees-20261218",
        "map_dir": "<data root>/sherlock/recall-filmmap-20261219",
        "tuning_participants": TUNE,
        "sha256": {k: sha256(p) for k, p in files.items()},
        "film_seconds": res["film_seconds"],
        "mapper_agreement": res["agreement"],
        "blind_vs_recall_extent": res["blind_vs_recall_extent"],
        "residual_consistency": res["residual_consistency"],
    }
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(receipt, f, indent=1)
        f.write("\n")
    print("wrote", out_path)
    print(tables(receipt))


if __name__ == "__main__":
    main()
