"""Prepare just one tuning session from a local preview pack. Makes no model calls.

Exclusion precedes reading any session. The chosen session is the first eligible pair in
lexical order, before reading outcomes. This demonstration is separate from accuracy scoring.
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import accuracy
from compare_sherlock import short_name
import run_export

sys.path.insert(0, str(HERE.parent / "preview"))
import make_pack
import run_study

PACKS = {"sherlock": "sherlock", "filmfestival": "filmfestival-annotation-opus"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def select(dataset, entries, allowed):
    """Return one session or refuse, including when a participant-only filter would leak."""
    candidates = {}
    for e in entries:
        p, s = e["participant"], e["session"]
        normalized = short_name(p) if dataset == "sherlock" else p
        if s in allowed.get(normalized, ()):
            require((normalized, s) not in candidates, "ambiguous participant/session")
            candidates[normalized, s] = e
    require(candidates, "no eligible tuning session")
    chosen = candidates[min(candidates)]
    require(sum(e["participant"] == chosen["participant"] for e in entries) == 1,
            "the chosen participant has more than one session in this pack")
    return chosen


def select_from(preview, dataset):
    cohort = accuracy.load_cohort(HERE / "cohorts" / (dataset + "-development.json"))
    require(cohort["dataset"] == dataset, "cohort dataset mismatch")
    pack = preview / "packs" / PACKS[dataset]
    _, _, entries = make_pack.read_index(str(pack / "export"))
    return pack, entries, select(dataset, entries, accuracy.expected_sessions(cohort, "tuning"))


def prepare(preview, dataset, out):
    pack, entries, chosen = select_from(preview, dataset)
    args = [str(pack / "export"), str(pack / "cache"), str(out / "scene")]
    for p in sorted({e["participant"] for e in entries} - {chosen["participant"]}):
        args.extend(["--exclude-participant", p])
    out.mkdir(mode=0o700)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = make_pack.main(args)
    require(rc == 0, "could not isolate session")
    _, _, kept = make_pack.read_index(str(out / "scene/export"))
    require(kept == [chosen], "unexpected session after packing")
    return {"study": dataset, "side": "tuning", "sessions": 1,
            "units": chosen["units"], "indexSha256": hashlib.sha256(
                (out / "scene/export/index.json").read_bytes()).hexdigest()}


def reuse(preview, out):
    """Copy only the Sherlock detail tries that the regenerated single-session export requests."""
    _, _, chosen = select_from(preview, "sherlock")
    index, _, sessions = run_export.load_export(str(out / "detail-export"))
    require(run_export.detail(index) and len(sessions) == 1, "not one detail session")
    entry, chunks = sessions[0]
    require(all(entry[k] == chosen[k] for k in ("participant", "session")),
            "the detail export is for a different session")
    attempts, suffix, _ = run_export.retry_rule(index)
    cache = preview / "detail-sherlock/detail-cache"
    turns = run_export.Turns()
    with run_study.no_process():
        found = [make_pack.recorded_tries(index, chunk, attempts, suffix, str(cache), turns)
                 for chunk in chunks]
    require(found and all(ok for _, ok in found), "a Sherlock recording is missing")
    keys = {key + ".json" for group, _ in found for key in group}
    dest = out / "detail-cache"
    dest.mkdir(mode=0o700)
    for name in sorted(keys):
        shutil.copyfile(cache / name, dest / name)
    return {"study": "sherlock", "sessions": 1, "records": len(keys), "newCalls": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("prepare", "reuse-sherlock"))
    parser.add_argument("preview", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    if args.operation == "prepare":
        args.work.mkdir(mode=0o700)
        for key in PACKS:
            print(json.dumps(prepare(args.preview, key, args.work / key)))
    else:
        print(json.dumps(reuse(args.preview, args.work / "sherlock")))


if __name__ == "__main__":
    main()
