"""Coverage of a source-cast record (ADR 0030, DL2) against recognizer words.

Reads a source-cast-record/v1 file and one recognizer word table per annotation part, and
reports:

- the share of rows with at least one cast participant, and with any participant;
- the empty rows (the annotation's explicit "nobody" marker);
- dialogue rows, the rows whose interval overlaps at least one recognizer word on that part's
  clock, and the share of them that carry a speaker tag;
- rows with a speaker tag but no recognizer word.

It also writes the evidence for the clock it used. The annotation's seconds are taken to be the
part's media seconds (the recorded crosswalk in docs/data/sherlock/timebase-repair.json is the
identity). The script does not assume that: for each part it scans a range of offsets added to
the annotation times and reports, at each one, how well "has a speaker tag" agrees with "has a
recognizer word", and the word density inside speaker rows and inside other rows.

Usage:

    python3 tools/source_cast/coverage.py --record RECORD --words 1=WORDS1 --words 2=WORDS2 \
        --out OUT

Standard library only. The output is deterministic: sorted keys, rounded shares.
"""

import argparse
import csv
import hashlib
import json
import sys

SCHEMA = "source-cast-coverage/v1"
RECORD_SCHEMA = "source-cast-record/v1"
OFFSETS = [x / 2 for x in range(-20, 21)]  # -10 s to +10 s in 0.5 s steps


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def share(n, d):
    """A share rounded to 4 places, or None when the denominator is zero."""
    return None if d == 0 else round(n / d, 4)


def read_words(path):
    """Word intervals (start, end) in seconds, from a tab-separated table with a header that
    names start_seconds and end_seconds. A word with end before start is refused."""
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        words = []
        for i, row in enumerate(reader):
            start, end = float(row["start_seconds"]), float(row["end_seconds"])
            if end < start:
                raise ValueError(f"{path}: word {i} ends before it starts")
            words.append((start, end))
    return sorted(words)


def overlaps(start, end, words):
    """Whether [start, end) overlaps any word; a zero-length row is an instant inside a word."""
    if start == end:
        return any(ws <= start < we for ws, we in words)
    return any(ws < end and we > start for ws, we in words)


def words_inside(start, end, words):
    """Number of words whose midpoint lies in [start, end)."""
    return sum(1 for ws, we in words if start <= (ws + we) / 2 < end)


def load_record(path):
    with open(path, encoding="utf-8") as f:
        record = json.load(f)
    if record.get("schemaVersion") != RECORD_SCHEMA:
        raise ValueError(f"{path} is not a {RECORD_SCHEMA} record")
    return record


def alignment(rows, words, offset):
    """Agreement and density for one part's rows at one offset (added to annotation times)."""
    agree = 0
    spk_words = spk_secs = other_words = other_secs = 0.0
    for r in rows:
        s, e = float(r["startSeconds"]) + offset, float(r["endSeconds"]) + offset
        speaker = bool(r["speakers"])
        agree += speaker == overlaps(s, e, words)
        n = words_inside(s, e, words)
        if speaker:
            spk_words += n
            spk_secs += e - s
        else:
            other_words += n
            other_secs += e - s
    return {
        "offsetSeconds": offset,
        "agreement": share(agree, len(rows)),
        "wordsPerSecondInSpeakerRows": share(spk_words, spk_secs),
        "wordsPerSecondInOtherRows": share(other_words, other_secs),
    }


def coverage(record, words_by_part):
    rows = record["rows"]
    parts = sorted({r["part"] for r in rows})
    missing = [p for p in parts if p not in words_by_part]
    if missing:
        raise ValueError(f"no word table for part(s) {missing}")

    def has_cast(r):
        return any("cast" in t for t in r["participants"])

    dialogue = [
        r
        for r in rows
        if overlaps(
            float(r["startSeconds"]), float(r["endSeconds"]), words_by_part[r["part"]]
        )
    ]
    dialogue_ids = {r["row"] for r in dialogue}
    speaker_rows = [r for r in rows if r["speakers"]]
    per_part = {}
    for p in parts:
        prows = [r for r in rows if r["part"] == p]
        words = words_by_part[p]
        scan = [alignment(prows, words, o) for o in OFFSETS]
        best = max(scan, key=lambda a: (a["agreement"] or 0, -abs(a["offsetSeconds"])))
        last_row_end = max(float(r["endSeconds"]) for r in prows)
        per_part[str(p)] = {
            "rows": len(prows),
            "words": len(words),
            "wordsAfterLastRowEnd": sum(1 for ws, _ in words if ws >= last_row_end),
            "atZero": next(a for a in scan if a["offsetSeconds"] == 0),
            "bestOffsetSeconds": best["offsetSeconds"],
            "bestAgreement": best["agreement"],
            "scan": scan,
        }
    n = len(rows)
    return {
        "schemaVersion": SCHEMA,
        "annotationSha256": record["annotationSha256"],
        "rows": n,
        "rowsWithCastParticipant": sum(1 for r in rows if has_cast(r)),
        "shareWithCastParticipant": share(sum(1 for r in rows if has_cast(r)), n),
        "rowsWithAnyParticipant": sum(1 for r in rows if r["participants"]),
        "shareWithAnyParticipant": share(sum(1 for r in rows if r["participants"]), n),
        "emptyRows": sum(1 for r in rows if r["empty"]),
        "zeroLengthRows": sum(
            1 for r in rows if float(r["startSeconds"]) == float(r["endSeconds"])
        ),
        "dialogueRows": len(dialogue),
        "dialogueRowsWithSpeaker": sum(1 for r in dialogue if r["speakers"]),
        "shareOfDialogueRowsWithSpeaker": share(
            sum(1 for r in dialogue if r["speakers"]), len(dialogue)
        ),
        "rowsWithSpeaker": len(speaker_rows),
        "rowsWithSpeakerNoAsrWord": sum(
            1 for r in speaker_rows if r["row"] not in dialogue_ids
        ),
        "clockAlignment": per_part,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--record", required=True)
    ap.add_argument("--words", action="append", required=True, metavar="PART=PATH")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    words_by_part, word_hashes = {}, {}
    for spec in args.words:
        part, _, path = spec.partition("=")
        if not part.isdigit() or not path:
            ap.error(f"--words wants PART=PATH, got {spec!r}")
        words_by_part[int(part)] = read_words(path)
        word_hashes[part] = sha256(path)
    result = coverage(load_record(args.record), words_by_part)
    result["inputs"] = {"recordSha256": sha256(args.record), "wordsSha256": word_hashes}
    with open(args.out, "x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
