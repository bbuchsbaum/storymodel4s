#!/usr/bin/env python3
"""Rebuild and independently verify a selected private preview. Never starts a model client."""
import argparse
import contextlib
import hashlib
from html import escape
import json
import os
from pathlib import Path
import sys
import tempfile

import run_study
from run_study import bundle_table
import detail_demo


# Exact single-session packs used for the three-study demonstration. Hash names separately
# so that an extra session, cache entry or redirected path is rejected before content I/O.
STUDIES = {
    "sherlock": (
        "Sherlock", 173,
        "13a3bfc28cfa45c7c51b493255eeccd2db02b31d2c599cb5f1f97fbfc37b3621",
        "a04af9284b187aa9bc9bc863960180c6d2563680d7e5046bf136edfdef7c0760",
    ),
    "filmfestival": (
        "FilmFestival", 325,
        "75b097bb5c8d54ae2066ae57fad395f8850421a26d1f8c79decc0e997b5057d2",
        "4d9039bed4a65128c81df39063f2ed5282c7dc83e5ad88f3d7f60882897cf616",
    ),
}
STAGED = Path("detail-delivery/20261220/studies")


def digest(records):
    return hashlib.sha256(json.dumps(records, separators=(",", ":")).encode()).hexdigest()


class PreviewError(ValueError):
    """Only fixed, non-sensitive refusal messages can reach the console."""


def require(ok, message):
    if not ok:
        raise PreviewError(message)


@contextlib.contextmanager
def scratch(directory):
    # run_study --verify may retain its temporary directory on a failed replay.
    previous = tempfile.tempdir
    try:
        tempfile.tempdir = directory
        yield
    finally:
        tempfile.tempdir = previous


def checked_pack(pack, dataset):
    """Verify the inventory and tuning membership before opening the session or its replies."""
    _, units, names, content = STUDIES[dataset]
    require(pack.resolve() == pack, "redirected pack")
    files = []
    for folder in ("export", "cache"):
        root = pack / folder
        require(root.is_dir() and not root.is_symlink(), "missing or redirected pack directory")
        for path in root.rglob("*"):
            require(not path.is_symlink(), "redirected entry")
            if not path.is_dir():
                require(path.is_file() and path.stat().st_nlink == 1, "non-local entry")
                files.append(path.relative_to(pack).as_posix())
    files.sort()
    require(digest(files) == names, "pack membership changed")
    _, _, entries = detail_demo.make_pack.read_index(str(pack / "export"))
    require(len(entries) == 1, "expected one session")
    cohort = detail_demo.accuracy.load_cohort(
        detail_demo.HERE / "cohorts" / (dataset + "-development.json"))
    require(cohort["dataset"] == dataset, "wrong cohort")
    allowed = detail_demo.accuracy.expected_sessions(cohort, "tuning")
    picked = detail_demo.select(dataset, entries, allowed)
    require(picked.get("units") == units, "different number of units")
    require(digest([[f, run_study.file_sha(pack / f)] for f in files]) == content,
            "different recording or export")
    return picked


def decision(row, field):
    kind = row[field + "_kind"]
    lines = []
    for part in ("film", "scene"):
        value = row[field + "_" + part]
        if value is not None:
            label = row[field + "_" + part + "_label"]
            lines.append(f"{part.title()} {value}" + (f" · {label}" if label else ""))
    if kind not in ("scene", "film") or not lines:
        lines.append(kind or "Unavailable")
    if row[field + "_failure"]:
        lines.append(row[field + "_failure"])
    return "<br>".join(escape(s) for s in lines)


def page(title, rows):
    """A local, script-free rendering. All study fields are text, including error details."""
    content = []
    for row in rows:
        issues = [row["processing"] or "unavailable", row["status"] or "unavailable"]
        issues.extend(row["problems"] or [])
        content.append(
            '<tr><th scope="row">' + escape(str(row["u"])) + "</th><td>"
            + escape(row["text"] or "Text unavailable") + "</td><td>"
            + decision(row, "narrative") + "</td><td>" + decision(row, "referent")
            + "</td><td>" + escape(" · ".join(issues)) + "</td></tr>")
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{escape(title)} · Assignments</title>
<style>
body{{max-width:1100px;margin:3rem auto;padding:0 1.5rem;color:#192f38;font:16px/1.5 system-ui}}
h1{{font:2.2rem Georgia,serif;margin:.4em 0}}p{{max-width:68ch}}small{{color:#24615d}}
table{{border-spacing:0;line-height:1.45;text-align:left;width:100%;font-size:.92rem}}
th,td{{padding:.75rem;vertical-align:top;border-bottom:1px solid #c6d8d6;overflow-wrap:anywhere}}
thead th{{background:#184c50;color:white;position:sticky;top:0;vertical-align:bottom}}
td:first-of-type{{width:40%;white-space:pre-wrap}}tbody tr:nth-child(even){{background:#f2f7f6}}
tbody tr:hover{{background:#fff2cb}}@media print{{thead th{{position:static;color:black}}
tr{{break-inside:avoid}}}}
</style>
<main><small>PRIVATE &nbsp; / &nbsp; RECORDED DEVELOPMENT SESSION</small>
<h1>{escape(title)} · {len(rows)} recall units</h1>
<p>Read in recall order. Narrative is the scene the person is telling.
Referent is the scene the content belongs to. A choice of “none” assigns no source.
An omitted or invalid answer leaves the question open.</p>
<p>The saved bundle and table reproduced byte for byte. This verifies replay.
It does not tell us whether an assignment is correct.</p>
<table><thead><tr><th>Unit</th><th>Recall</th><th>Narrative</th><th>Referent</th>
<th>Processing and table status</th></tr></thead><tbody>
{chr(10).join(content)}
</tbody></table></main></html>
"""


@contextlib.contextmanager
def diagnostics(tmp, out):
    """Retain only private runner and build logs after a failed build or replay."""
    try:
        with ((Path(tmp) / "runner.log").open("x", encoding="utf-8") as log,
              contextlib.redirect_stdout(log), contextlib.redirect_stderr(log)):
            yield
    except Exception:
        folder = Path(tempfile.mkdtemp(prefix=out.name + "-diagnostics-", dir=out.parent))
        for index, path in enumerate(sorted(Path(tmp).rglob("*.log"))):
            if path.is_file() and not path.is_symlink():
                path.rename(folder / f"{index}-{path.name}")
        raise


def run(dataset, data, out):
    require(not out.is_symlink() and not out.exists(), "output exists")
    data, out = data.resolve(), out.resolve()
    require(data.name == "data" and data in out.parents, "use a private data directory")
    require(not any(c in str(out) for c in "\n\r\0;"), "invalid path")
    title, count, _, _ = STUDIES[dataset]
    pack = data / STAGED / dataset / "scene"
    require(data / STAGED not in out.parents, "output inside frozen inputs")
    entry = checked_pack(pack, dataset)
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".owner-") as tmp:
        root = Path(tmp) / "result"
        # The generic runner can print paths and session names. Keep the console count-only.
        with scratch(tmp), diagnostics(tmp, out):
            status = run_study.main([str(pack), str(root), "--offline"])
            require(status in (run_study.COMPLETE, run_study.FINDINGS), "offline run failed")
            require(run_study.main([str(pack), "--verify", str(root)]) == run_study.COMPLETE,
                    "verification failed")
        receipt = run_study.read_saved(root)
        require(receipt["offline"] is True and receipt["modelCalls"] == 0, "not offline")
        rows = bundle_table.read_table(root / run_study.TABLE)
        require(len(rows) == count == receipt["table"]["rows"]
                and [r["u"] for r in rows] == list(range(rows[0]["u"], rows[0]["u"] + count))
                and all(r[k] == entry[k] for r in rows for k in ("participant", "session")),
                "table identity or size differs")
        (root / "assignments.html").write_text(page(title, rows), encoding="utf-8")
        require(not out.exists() and not out.is_symlink(), "output exists")
        root.rename(out)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=STUDIES)
    parser.add_argument("out", type=Path)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        receipt = run(args.dataset, args.data, args.out)
    except PreviewError as exc:
        parser.error(f"{exc}. See the owner guide.")
    except (ValueError, OSError, KeyError, TypeError, IndexError, RecursionError,
            run_study.Refusal, run_study.Failure):
        parser.error("could not verify this preview. Check the frozen pack, prerequisites "
                     "and unused output path under data. See the owner guide.")
    table = receipt["table"]
    print(f"verified {args.dataset} rows={table['rows']} unresolved={table['unresolvedRows']} "
          f"failedChunks={receipt['failedChunks']} modelCalls=0")


if __name__ == "__main__":
    main()
