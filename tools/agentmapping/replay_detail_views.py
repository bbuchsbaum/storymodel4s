#!/usr/bin/env python3
"""One-command offline demonstration for the ferry fixture or the two recorded tuning sessions.

Run from a standalone clone. The local data root must contain the frozen inputs for a real
demonstration. No live client, retries, checking-side selection or reference score is available.
The destination and logs stay private. A failure leaves only a private diagnostic log directory.
"""
import argparse
import json
import os
from pathlib import Path
import tempfile

import detail_demo
import detail_designs
import detail_fixture
import detail_onsets
import detail_views
from detail_account import require, sha, unique
from detail_demo import make_pack, run_study
from detail_views import encoded, publish


FROZEN = Path("detail-delivery/20261220/studies")
PREVIEW = Path("preview/20261210")
PILOTS = {"sherlock": ("run-3", "-"), "filmfestival": ("filmfestival-20261220", "3")}
PROVIDER = "claude-code-cli"


def task(main, *args):
    require(main in {"agentHarnessImport", "agentDetailStudyExport", "agentDetailBinding"},
            "offline tasks only")
    require(not any(c in str(a) for a in args for c in ("\r", "\n", "\0", ";")),
            "unexpected sbt delimiter")
    return run_study.COMMANDS + main + " " + " ".join(run_study.sbt_string(str(x)) for x in args)


def build(log, commands):
    code, _ = run_study.run_sbt("sbt", commands, log)
    require(code == 0, "offline build failed")


def binding(mode, src, scene, manifest, film, model, *targets):
    require(mode in {"export", "replay", "bundle", "onsets"}, "unknown operation")
    return task("agentDetailBinding", mode, scene / "source.csv", scene / "parts.json",
                scene, src / "recordings", PROVIDER, src / "detail-export", manifest,
                film, model, *targets)


def selected(data, dataset):
    """The preview index and tuning policy select the session before opening any session file."""
    _, _, picked = detail_demo.select_from(data / PREVIEW, dataset)
    who, visit = picked["participant"], picked["session"]
    src = data / FROZEN / dataset
    scene = src / "scene/export"
    indexes = []
    for export in (scene, src / "detail-export", src / "binding-export"):
        index = json.loads((export / "index.json").read_bytes(), object_pairs_hook=unique)
        entries = index["sessions"]
        require(len(entries) == 1 and entries[0]["participant"] == who
                and entries[0]["session"] == visit and make_pack.inside(entries[0]["file"]),
                "unexpected or additional participant")
        session = export / entries[0]["file"]
        require(session.is_file() and not session.is_symlink()
                and session.resolve().is_relative_to(export.resolve()), "outside session")
        indexes.append(index)
    require(encoded(indexes[0]["sessions"][0]) == encoded(picked), "wrong scene export")
    names = [p.name for p in (src / "accounts").iterdir() if p.is_file() and not p.is_symlink()]
    require(names == [run_study.name_of(picked) + ".account.json"]
            and len(list((src / "accounts").iterdir())) == 1, "unexpected saved account set")
    require((src / "recordings").is_dir(), "missing recordings")
    return src, scene, who, indexes[-1]["model"]


def report(root, dataset, pairs, timing):
    """Record stable file hashes, excluding build logs and temporary input copies."""
    files = {}
    for name in ("bundles", "tables", "designs", "timing"):
        for path in sorted((root / name).glob("*")):
            require(path.is_file(), "unexpected output")
            files[path.relative_to(root).as_posix()] = sha(path.read_bytes())
    receipt = dict(schema="detail-replay/v1", dataset=dataset,
                   side="synthetic" if dataset == "ferry" else "tuning",
                   accounts=[v["accountSha256"] for _, v in pairs], sessions=len(pairs),
                   inventoryUnits=sum(len(v["recall"]["units"]) for _, v in pairs),
                   admittedAtoms=sum(len(d["bindings"]) for d, _ in pairs),
                   conditionalMembers=sum(len(v["correspondence"]) for _, v in pairs),
                   coveragePolicy=detail_views.POLICY, sourceRows=len(pairs[0][1]["coverage"]["rows"]),
                   durationAllocation=None, timing=timing, modelCalls=0, files=files)
    (root / "receipt.json").write_bytes(encoded(receipt) + b"\n")
    return receipt


def finish(root, original):
    pairs = detail_views.load_set(root / "bundles", original)
    files = detail_views.tables([v for _, v in pairs])
    publish(root / "tables", files)
    return pairs, files


def ferry(root, logs):
    src = root / "work"
    src.mkdir()
    detail_fixture.prepare(src)
    scene = src / "scene"
    model = detail_fixture.MODEL

    def ingest(phase):
        return task("agentHarnessImport", src / (phase + "-cache"), src / "recordings")

    def command(mode, *targets):
        return binding(mode, src, scene, src / "inputs.json", "-", model, *targets)

    build(logs / "prepare.log", [task("agentDetailStudyExport", scene, model, 10,
                                      src / "detail-export"), ingest("scene")])
    detail_fixture.source(src)
    detail_fixture.record(src, "detail")
    build(logs / "inventory.log", [ingest("detail"), command("export", src / "binding-export")])
    detail_fixture.record(src, "binding")
    build(logs / "binding.log", [ingest("binding"), command("replay", src / "accounts"),
                                 command("bundle", src / "accounts", root / "bundles")])
    pairs, files = finish(root, src / "accounts")
    external = detail_designs.example_inputs(pairs)
    designs = detail_designs.design(pairs, files, external)
    publish(root / "designs", designs)
    return report(root, "ferry", pairs, "synthetic-example-only")


def pilot(root, logs, data, dataset):
    src, scene, who, model = selected(data, dataset)
    packet, film = PILOTS[dataset]
    manifest = data / "source-cast" / packet / "inputs.json"
    original = src / "accounts"
    commands = [binding("bundle", src, scene, manifest, film, model, original, root / "bundles")]
    timing = "unavailable-no-verified-word-to-scan-link"
    if dataset == "sherlock":
        clock = root / "clock"
        files, rows = detail_onsets.inputs(data, who)
        publish(clock, files)
        commands.append(binding("onsets", src, scene, manifest, film, model,
                                original, clock, root / "timing"))
    build(logs / (dataset + ".log"), commands)
    pairs, _ = finish(root, original)
    require(len(pairs) == 1 and pairs[0][1]["identity"]["participant"] == who, "wrong session")
    if dataset == "sherlock":
        detail_onsets.verify(root / "timing", files, rows, *pairs[0])
        timing = "published-release-onsets-only"
    return report(root, dataset, pairs, timing)


def run(dataset, data, out):
    require(dataset in {"ferry", *PILOTS}, "unsupported demonstration")
    require(not out.is_symlink() and not out.exists(), "destination exists")
    data, out = data.resolve(), out.resolve()
    require(data != out and data in out.parents, "keep the demonstration under the data directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    logs = out.with_name(out.name + ".logs")
    require(not logs.exists() and not logs.is_symlink(), "log directory exists")
    logs.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".detail-run-") as stage:
        root = Path(stage)
        if dataset == "ferry":
            receipt = ferry(root, logs)
        else:
            receipt = pilot(root, logs, data, dataset)
        require(not out.is_symlink() and not out.exists(), "destination exists")
        root.rename(out)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=["ferry", *PILOTS])
    parser.add_argument("out", type=Path)
    parser.add_argument("--data", type=Path, default=detail_onsets.REPO / "data")
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        r = run(args.dataset, args.data, args.out)
    except detail_views.ERRORS + (run_study.Failure, run_study.Refusal, make_pack.Failure):
        parser.error("refused inputs, existing destination or failed offline check. "
                     "Check the inputs and private OUT.logs directory.")
    print("verified dataset=%s sessions=%d units=%d atoms=%d members=%d rows=%d modelCalls=0" %
          (args.dataset, r["sessions"], r["inventoryUnits"], r["admittedAtoms"],
           r["conditionalMembers"], r["sourceRows"]))


if __name__ == "__main__":
    main()
