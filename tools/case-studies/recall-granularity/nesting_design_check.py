#!/usr/bin/env python3
"""How the nesting rule behaves on invented spans whose answer is known.

Ticket bd-01MA5GM131DV0MX7XCFXJ8XBVF. Reads no record: spans are invented here, crowded into
a few stretches of two parts the size of Sherlock's, and each control of nesting.py is built
from them and judged by the rule against the flat reference.

    python3 tools/case-studies/recall-granularity/nesting_design_check.py SPANS [DATASETS REPS]

SPANS is the number of invented spans per participant and part. Prints, per control, the
rule's outcomes over DATASETS simulated datasets (default 20, each with REPS draws, default
100) and the mean number of participants passing each measure.
"""

from __future__ import annotations

import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import nesting  # noqa: E402

SIZES = (482, 518)
PEOPLE = 6
CENTRES = 12


def invented(rng: random.Random, per: int) -> dict:
    parts = {}
    for index, rows in enumerate(SIZES):
        middles = [rng.randrange(20, rows - 20) for _ in range(CENTRES)]
        by = {}
        for person in range(PEOPLE):
            spans = []
            for _ in range(per):
                length = 2
                while rng.random() < 0.72 and length < 80:
                    length += 1
                lo = middles[rng.randrange(CENTRES)] + rng.randrange(-12, 13)
                lo = min(max(lo, 0), rows - length)
                spans.append((lo, lo + length - 1))
            by[f"P{person}"] = spans
        parts[f"part-{index}"] = (rows, by)
    return parts


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    per = int(args[0])
    datasets = int(args[1]) if len(args) > 1 else 20
    reps = int(args[2]) if len(args) > 2 else 100
    base = invented(random.Random(7), per)
    described = nesting.description(base)
    print(
        f"{per} invented spans per participant and part; {described['total']} enter, "
        f"mean length {described['meanLength']:.2f}"
    )
    results = nesting.controls(base, datasets, reps, "design-check")
    for kind, entry in results.items():
        passing = entry["meanParticipantsPassing"]
        print(
            f"{kind:15s} {entry['outcomes']} | mean N1 {entry['meanN1']:.2f}, "
            f"N2 {entry['meanN2']:.2f} | participants passing N1 {passing['n1']:.2f}, "
            f"N2 {passing['n2']:.2f}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
