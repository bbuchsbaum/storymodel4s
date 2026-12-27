#!/usr/bin/env python3
"""One-command offline demonstration for the ferry fixture or three recorded development sessions.

Run from a standalone clone. The local data root must contain the frozen inputs for a real
demonstration. No live client, retries, checking-side selection or reference score is available.
The destination and logs stay private. A failure leaves only a private diagnostic log directory.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import tempfile

import detail_demo
import detail_designs
import detail_fixture
import detail_onsets
import detail_views
import friends_study
from detail_account import require, sha, unique
from detail_demo import make_pack, run_study
from detail_views import encoded, publish


FROZEN = Path("detail-delivery/20261220/studies")
PREVIEW = Path("preview/20261210")
FRIENDS = Path("friends-delivery/20261220/study")
PILOTS = {"sherlock": ("run-3", "-"), "filmfestival": ("filmfestival-20261220", "3")}
PROVIDER = "claude-code-cli"
DATASETS = ("ferry", *PILOTS, "friends")


def task(main, *args):
    require(main in {"agentHarnessImport", "agentStudyPrepare", "agentDetailStudyExport",
                     "agentDetailBinding"},
            "offline tasks only")
    require(not any(c in str(a) for a in args for c in ("\r", "\n", "\0", ";")),
            "unexpected sbt delimiter")
    return run_study.COMMANDS + main + " " + " ".join(run_study.sbt_string(str(x)) for x in args)


def build(log, commands):
    code, _ = run_study.run_sbt(run_study.installation() or "sbt", commands, log)
    require(code == 0, "offline build failed")


def binding(mode, src, scene, manifest, film, model, *targets, inventory=None):
    require(mode in {"export", "replay", "bundle", "onsets"}, "unknown operation")
    return task("agentDetailBinding", mode, scene / "source.csv", scene / "parts.json",
                scene, src / "recordings", PROVIDER, inventory or src / "detail-export", manifest,
                film, model, *targets)


def selected(data, dataset):
    """Select from committed membership before looking at saved prompts or responses."""
    data = data.resolve()
    if dataset == "friends":
        who = friends_study.selected()
        picked = dict(participant=who, session="recall")
        src = data / FRIENDS
        scene = src / "scene"
    else:
        _, _, picked = detail_demo.select_from(data / PREVIEW, dataset)
        src = data / FROZEN / dataset
        scene = src / "scene/export"
    who, visit = picked["participant"], picked["session"]
    indexes = []
    for export in (scene, src / "detail-export", src / "binding-export"):
        path = export / "index.json"
        require(path.resolve() == path, "redirected export")
        index = json.loads(path.read_bytes(), object_pairs_hook=unique)
        entries = index["sessions"]
        require(len(entries) == 1 and entries[0]["participant"] == who
                and entries[0]["session"] == visit and make_pack.inside(entries[0]["file"]),
                "unexpected or additional participant")
        session = export / entries[0]["file"]
        require(session.is_file() and session.resolve() == session, "outside session")
        indexes.append(index)
    if dataset != "friends":
        require(encoded(indexes[0]["sessions"][0]) == encoded(picked), "wrong scene export")
    accounts, recordings = src / "accounts", src / "recordings"
    require(accounts.resolve() == accounts and recordings.resolve() == recordings,
            "redirected account or recording directory")
    names = [p.name for p in accounts.iterdir() if p.is_file() and not p.is_symlink()]
    require(names == [run_study.name_of(picked) + ".account.json"]
            and len(list(accounts.iterdir())) == 1, "unexpected saved account set")
    require(recordings.is_dir() and all(p.is_file() and not p.is_symlink()
                                        for p in recordings.iterdir()), "invalid recordings")
    return src, scene, who, indexes[-1]["model"]


def same_export(rebuilt, saved):
    """Compare file sets first. Never open an unselected extra session to compare its contents."""
    def inventory(root):
        # Preview packs keep their supplied units in a sessions/ subdirectory.
        require(root.resolve() == root, "redirected directory")
        files, directories = set(), set()
        for parent, dirs, names in os.walk(root, onerror=fail):
            for name in dirs:
                d = Path(parent) / name
                require(not d.is_symlink(), "redirected directory")
                directories.add(d.relative_to(root))
            files.update((Path(parent) / name).relative_to(root) for name in names)
        return files, directories

    def fail(error):
        raise error

    names, folders = inventory(rebuilt)
    require((names, folders) == inventory(saved), "different export file set")
    for name in sorted(names):
        old, new = saved / name, rebuilt / name
        require(old.is_file() and not old.is_symlink() and new.is_file() and not new.is_symlink()
                and new.read_bytes() == old.read_bytes(), "regenerated export differs")


def availability(dataset, pair, clock):
    """Count published observations and gaps separately at each level of the account."""
    doc, views = pair
    study, packet = doc["study"], doc["packet"]
    record, rows = packet["record"], packet["record"]["rows"]
    units, coverage = views["recall"], views["coverage"]
    links = views["correspondence"]
    actors = Counter(m["actor"]["role"] if isinstance(m["actor"], dict) else m["actor"]
                     for m in links)
    timing = None
    gaps = {
        "duration": "No verified word extents for duration allocation.",
        "audiovisual": "The packet cites annotations only. No speech or frame verification.",
        "accuracy": "Development replay with no independent reference scoring.",
    }
    if clock is not None:
        timing = dict(authority=clock["authority"], secondsPerBin=clock["secondsPerBin"])
        for layer in ("units", "atoms"):
            bins = clock[layer]["bins"]
            timing[layer] = dict(bins=len(bins), linked=sum(bool(b["links"]) for b in bins),
                                 noSample=sum(b["absence"] == "NoSample" for b in bins),
                                 uncoveredOnly=sum(b["absence"] == "UncoveredOnly" for b in bins))
    else:
        gaps["matrix"] = ("Repeated second labels have no verified word-to-scan link."
                          if dataset == "friends" else "No verified word-to-scan link.")
    if "recall" not in study:
        gaps["rawTranscript"] = "The scene study supplied units. Offsets describe those units."
    if dataset == "friends":
        gaps["speakers"] = "Storyboard character slots indicate presence only."
    if dataset == "filmfestival":
        gaps["otherFilms"] = "Only the selected film has a source packet in this run."
    if record["refusals"]:
        gaps["sourceRows"] = "Untimed annotation rows have no verified source interval."
    return dict(
        recall=dict(rows=len(units["units"]), unitStates=units["unitStates"],
                    segmentation=study["provenance"]["segmentation"]["recipe"],
                    canonicalTranscript="recall" in study, admittedAtoms=len(doc["bindings"]),
                    countingPolicies=units["policies"]),
        correspondence=dict(rows=len(links), referenceStatus=coverage["referenceStatus"],
                            assessmentStatus=coverage["assessmentStatus"],
                            membersByGrade=dict(Counter(detail_views.grade_key(m) for m in links)),
                            actors=dict(actors)),
        source=dict(rows=len(coverage["rows"]), eligible=coverage["eligible"],
                    assessable=coverage["assessable"], states=coverage["states"],
                    available=len(rows), refused=len(record["refusals"]),
                    castMembers=len(record["cast"]),
                    rowsWithCast=sum(any("cast" in t for t in r["participants"]) for r in rows),
                    rowsWithSpeaker=sum(bool(r["speakers"]) for r in rows),
                    rowsWithCastSpeaker=sum(any("cast" in t for t in r["speakers"]) for r in rows)),
        recallTimeMatrix=timing, unavailable=gaps)


def report(root, dataset, pairs, timing, available=None):
    """Record stable file hashes, excluding build logs and temporary input copies."""
    files = {}
    for name in ("accounts", "bundles", "tables", "designs", "timing"):
        for path in sorted((root / name).glob("*")):
            require(path.is_file(), "unexpected output")
            files[path.relative_to(root).as_posix()] = sha(path.read_bytes())
    receipt = dict(schema="detail-replay/v1", dataset=dataset,
                   side={"ferry": "synthetic", "friends": "development"}.get(dataset, "tuning"),
                   accounts=[v["accountSha256"] for _, v in pairs], sessions=len(pairs),
                   inventoryUnits=sum(len(v["recall"]["units"]) for _, v in pairs),
                   admittedAtoms=sum(len(d["bindings"]) for d, _ in pairs),
                   conditionalMembers=sum(len(v["correspondence"]) for _, v in pairs),
                   coveragePolicy=detail_views.POLICY, sourceRows=len(pairs[0][1]["coverage"]["rows"]),
                   durationAllocation=None, timing=timing, modelCalls=0, files=files)
    if available is not None:
        receipt["availability"] = available
    (root / "receipt.json").write_bytes(encoded(receipt) + b"\n")
    return receipt


def finish(root, original):
    pairs = detail_views.load_set(root / "bundles", original)
    files = detail_views.tables(pairs)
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
    src, saved, who, model = selected(data, dataset)
    accounts = root / "accounts"
    commands = []
    clock = None
    timing = "unavailable-no-verified-word-to-scan-link"
    with tempfile.TemporaryDirectory(dir=root, prefix=".inputs-") as tmp:
        work = Path(tmp)
        if dataset == "friends":
            require(data.name == "data", "expected the private data directory")
            inputs, scene = work / "inputs", work / "scene"
            publish(inputs, friends_study.adapt(data, who))
            same_export(inputs, src / "inputs")
            film, manifest = "-", inputs / "inputs.json"
            commands.append(task("agentStudyPrepare", inputs / "source.csv", inputs / "parts.json",
                                 inputs / "manifest.json", scene))
        else:
            # Re-isolate from the preview sources. make_pack excludes every other participant
            # before reading session files and disables process creation during the cache walk.
            detail_demo.prepare(data / PREVIEW, dataset, work / "selected")
            scene = work / "selected/scene/export"
            packet, film = PILOTS[dataset]
            manifest = data / "source-cast" / packet / "inputs.json"

        def command(mode, *targets):
            return binding(mode, src, scene, manifest, film, model, *targets,
                           inventory=work / "detail-export")

        commands.extend([
            task("agentDetailStudyExport", scene, model, 10, work / "detail-export"),
            command("export", work / "binding-export"),
            command("replay", accounts),
            command("bundle", src / "accounts", root / "bundles"),
        ])
        if dataset == "sherlock":
            files, mapping = detail_onsets.inputs(data, who)
            publish(root / "clock", files)
            commands.append(command("onsets", accounts, root / "clock", root / "timing"))
        build(logs / (dataset + ".log"), commands)
        same_export(scene, saved)
        for name in ("detail-export", "binding-export"):
            same_export(work / name, src / name)

    # Scala has checked the frozen accounts against the reconstructed recordings. The independent
    # reader now checks the embedded accounts against the newly written account files as well.
    pairs, _ = finish(root, accounts)
    require(len(pairs) == 1 and pairs[0][1]["identity"]["participant"] == who, "wrong session")
    if dataset == "sherlock":
        clock = detail_onsets.verify(root / "timing", files, mapping, *pairs[0])
        timing = "published-release-onsets-only"
    return report(root, dataset, pairs, timing, availability(dataset, pairs[0], clock))


def run(dataset, data, out):
    require(dataset in DATASETS, "unsupported demonstration")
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
    parser.add_argument("dataset", choices=DATASETS)
    parser.add_argument("out", type=Path)
    parser.add_argument("--data", type=Path, default=detail_onsets.REPO / "data")
    args = parser.parse_args(argv)
    os.umask(0o077)
    if args.dataset != "ferry" and (detail_onsets.REPO / "PREVIEW.json").exists():
        parser.error("private replays require the matching Git checkout. See the install guide")
    try:
        r = run(args.dataset, args.data, args.out)
    except detail_views.ERRORS + (run_study.Failure, run_study.Refusal, make_pack.Failure,
                                  friends_study.friends_guard.GuardRefusal, friends_study.BadZipFile):
        parser.error("refused inputs, existing destination or failed offline check. "
                     "Check the inputs and private OUT.logs directory.")
    print("verified dataset=%s sessions=%d units=%d atoms=%d members=%d rows=%d modelCalls=0" %
          (args.dataset, r["sessions"], r["inventoryUnits"], r["admittedAtoms"],
           r["conditionalMembers"], r["sourceRows"]))


if __name__ == "__main__":
    main()
