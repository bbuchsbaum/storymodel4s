"""Build the leaves (numbered utterances) and the coders' input files from Musz & Chen (2022).

Run: uv run --with openpyxl python tools/case-studies/recall-trees/build_leaves.py

Reads <data root>/sherlock/musz-chen-2022/raw/sherlock_subject_utterance_labels.xlsx and
writes, in the work directory (all ignored; they hold recall text):
- leaves.json: per participant, each utterance's index, movie start/end segment, text, recall
  type and recall start/end time;
- leaves.txt and p2/input.txt: every recall, numbered, for the pooled coder;
- indep/<S><a|b>/input.txt: one tuning recall each, for the isolated coders.
"""

import collections
import json
import os

from common import TUNE, enter_work_dir

SRC = os.path.join(
    "..", "musz-chen-2022", "raw", "sherlock_subject_utterance_labels.xlsx"
)


def minutes(t):
    """Recall time in minutes. The sheet stores min:sec in an h:m field."""
    if t is None or isinstance(t, str):
        return None
    if hasattr(t, "hour"):
        return t.hour * 60 + t.minute
    return round(t.total_seconds() / 60, 2)


def main():
    import openpyxl

    enter_work_dir(require_leaves=False)
    ws = openpyxl.load_workbook(SRC, read_only=True).worksheets[0]
    subs = collections.OrderedDict()
    for r in list(ws.iter_rows(values_only=True))[1:]:
        if r[1] is None:
            continue
        us = subs.setdefault(r[1], [])
        us.append(
            dict(
                i=len(us) + 1,
                order=r[2],
                ms=r[3],
                me=r[4],
                text=str(r[5]).strip(),
                type=r[6],
                rs=minutes(r[7]),
                re=minutes(r[8]),
            )
        )
    with open("leaves.json", "w") as f:
        json.dump(subs, f, indent=0, ensure_ascii=False)
    pooled = "".join(
        f"### {s} ({len(us)} utterances)\n"
        + "".join(f"{u['i']}. {u['text']}\n" for u in us)
        + "\n"
        for s, us in subs.items()
    )
    os.makedirs("p2", exist_ok=True)
    for path in ("leaves.txt", "p2/input.txt"):
        with open(path, "w") as f:
            f.write(pooled)
    for s in TUNE:
        us = subs[s]
        text = (
            f"# One participant's spoken free recall of a TV episode, {len(us)} numbered utterances.\n"
            + "".join(f"{u['i']}. {u['text']}\n" for u in us)
        )
        for run in "ab":
            os.makedirs(f"indep/{s}{run}", exist_ok=True)
            with open(f"indep/{s}{run}/input.txt", "w") as f:
                f.write(text)
    for s, us in subs.items():
        types = collections.Counter(u["type"] for u in us)
        in_order = [u["order"] for u in us] == list(range(1, len(us) + 1))
        print(
            s,
            len(us),
            sum(len(u["text"].split()) for u in us),
            dict(types),
            "order_ok",
            in_order,
        )


if __name__ == "__main__":
    main()
