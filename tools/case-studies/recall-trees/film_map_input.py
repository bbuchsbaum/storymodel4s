"""Build the input for the recall-blind film mapping of scaffold episodes.

Run: python3 tools/case-studies/recall-trees/film_map_input.py

Why: PR #44 could not test whether people agree on which episodes they tell at more or less
length than the film gives them, because every film extent it had was chosen from recall, and
that choice puts the same error into everyone's residual. Here each episode is placed in the
film from its codebook line and the film annotation alone, so no person's recall sets the
length anyone is scored against.

The input holds only the P1 codebook's act and episode lines (no header, no X) and, per Musz &
Chen segment, its number, scene label, description, location and characters. It is written to
<data root>/sherlock/recall-filmmap-20261219/input.txt; mappers write to A/ and B/ beside it.
"""

import csv
import os

from common import work_dir
from nodes import CODE

TABLE = "Sherlock_Segments_1000_NN_2017.tsv"
COLUMNS = ("Segment Number", "Scene Segments", "Scene Details - A Level", "Location", "Name - All")


def codebook_lines(lines):
    """Act and episode lines, codebook order, without comments or the X line."""
    return [l.rstrip() for l in lines if CODE.match(l) and not l.startswith("X")]


def segment_lines(rows):
    head = [h.strip() for h in rows[0]]
    idx = [head.index(c) for c in COLUMNS]
    out = ["\t".join(COLUMNS)]
    for r in rows[1:]:
        out.append("\t".join(" ".join(r[i].split()) for i in idx))
    return out


def map_dir():
    return os.path.join(os.path.dirname(work_dir()), "recall-filmmap-20261219")


def main():
    src = work_dir()
    with open(os.path.join(src, "p1_codebook.txt")) as f:
        book = codebook_lines(f.read().splitlines())
    with open(os.path.join(os.path.dirname(src), TABLE), newline="") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    out = map_dir()
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "input.txt"), "w") as f:
        f.write("# EPISODES (act lines have a bare letter; episode lines have letter+digit)\n")
        f.write("\n".join(book) + "\n\n# FILM SEGMENTS\n")
        f.write("\n".join(segment_lines(rows)) + "\n")
    print(f"{len(book)} codebook lines, {len(rows) - 1} segments -> {out}/input.txt")


if __name__ == "__main__":
    main()
