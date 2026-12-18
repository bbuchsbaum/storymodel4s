"""Where the recall-tree work lives on disk, and which participants each comparison uses.

Why: the inputs, codebooks, labels and trees hold or paraphrase participant recall, so they
stay in the ignored data root; the scripts here find that directory instead of carrying it.
"""

import json
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SUBDIR = os.path.join("sherlock", "recall-trees-20261218")

# The Sherlock tuning side of the mapping-accuracy partition (2026-12-11). The checking side is
# NN04, 08, 11, 15, 17 and the reserved side NN01, 02, 09, 10, 12, 14. S<n> is NN<n>.
TUNE = ["S3", "S5", "S6", "S7", "S13", "S16"]


def work_dir():
    """$RECALL_TREES_DIR, else <data root>/sherlock/recall-trees-20261218."""
    env = os.environ.get("RECALL_TREES_DIR")
    if env:
        return env
    root = subprocess.run(
        ["bash", os.path.join(HERE, "..", "..", "data-root.sh")],
        cwd=HERE,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    return os.path.join(root, SUBDIR)


def enter_work_dir(require_leaves=True):
    wd = work_dir()
    if require_leaves and not os.path.isfile(os.path.join(wd, "leaves.json")):
        raise SystemExit(f"no leaves.json in {wd}: run build_leaves.py first")
    os.makedirs(wd, exist_ok=True)
    os.chdir(wd)
    return wd


def load_leaves():
    with open("leaves.json") as f:
        return json.load(f)
