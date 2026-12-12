#!/usr/bin/env python3
"""Run an annotated-film study, or rebuild and verify it without a model.

PACK/input holds source.csv, parts.json, manifest.json and any ordinary transcript files.
Only --live can call the subscription client. --demo builds a synthetic pack from
the admitted quickstart example. A fresh output and a separate cache prevent a
failed invocation from looking like a successful replay.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "agentmapping")]
import run_study as preview  # noqa: E402
import bundle_table as table  # noqa: E402
import crossfilm_demo as demo  # noqa: E402
import crossfilm_run as driver  # noqa: E402

FAIL = driver.ERROR
POLICIES = ("first", "uncertain", "full")


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def require(ok, msg):
    if not ok:
        raise FAIL(msg)


def stage(program, operations, log):
    commands = []
    for operation in operations:
        args = [str(x) for x in operation]
        require(
            all(not any(ord(c) < 32 for c in x) for x in args),
            "control character in path",
        )
        commands.append(
            preview.COMMANDS
            + "agentCrossFilm "
            + " ".join(map(preview.sbt_string, args))
        )
    code, _ = preview.run_sbt(program, commands, log)
    require(code == 0, "Scala preparation or replay failed. See the private log.")


def phrase(text, span):
    if span is None:
        return ""
    data = text.encode("utf-16-le")
    lo, hi = span["start"], span["endExclusive"]
    require(
        table.is_int(lo) and table.is_int(hi) and 0 <= lo < hi <= len(data) // 2,
        "invalid evidence range",
    )
    try:
        return data[lo * 2 : hi * 2].decode("utf-16-le")
    except UnicodeDecodeError as error:
        raise FAIL("evidence splits a character") from error


def write_tables(study, out):
    manifest = driver.read(study / "manifest.json")
    receipt = driver.read(out / "receipt.json")
    require(
        receipt["manifestSha256"] == sha(study / "manifest.json")
        and receipt["recipe"] == driver.RECIPE
        and receipt["model"] == manifest["model"]
        and receipt["modelCalls"] == 0,
        "manifest changed during replay",
    )
    rows = []
    audit = []
    flagged = 0
    require(
        len(manifest["sessions"]) == len(receipt["sessions"]),
        "wrong number of sessions",
    )
    for session, log in zip(manifest["sessions"], receipt["sessions"]):
        p, s = session["participant"], session["session"]
        name = f"{p}_{s}.bundle.json"
        path = out / "bundles" / name
        require(
            (p, s) == (log["participant"], log["session"])
            and sha(path) == log["bundleSha256"],
            "wrong session or bundle digest",
        )
        loaded, _ = table.read_bundle(str(path), name)
        require(loaded is not None, "bundle did not pass the independent Python reader")
        bundle, lookup = loaded
        meta = bundle["provenance"]
        require(
            meta["protocol"] == driver.RECIPE
            and meta["model"] == manifest["model"]
            and meta["manifestSha256"] == receipt["manifestSha256"]
            and meta["condition"] == "cross-film-" + receipt["policy"]
            and (meta["participant"], meta["session"]) == (p, s),
            "unexpected bundle provenance",
        )
        index = dict(
            model=meta["model"], condition=meta["condition"], extras=["conf", "alts"]
        )
        units = table.session_rows(index, p, s, session.get("units"), loaded, [])
        require(len(units) == len(log["units"]) and len(units) > 0, "incomplete replay")
        for row, decision in zip(units, log["units"]):
            require(
                row["text"] is not None
                and (row["u"], row["row"]) == (decision["u"], decision["row"]),
                "review entry does not match the original unit",
            )
            if row["processing"] == "answered":
                require(
                    row["extras_other"].get("crossFilm") == decision,
                    "review audit differs from the bundle",
                )
            rows.append(row)
            flagged += decision["review"]
            if row["processing"] != "answered" or any(
                row[f + "_failure"] for f in table.FIELDS
            ):
                if row["status"] == "ok":
                    row.update(status="unresolved", problems=["mapping-failure"])
            for field in table.FIELDS:
                result = decision["fields"][field]
                original = result["initial"] or {}
                evidence = result["evidence"] or {}
                winner = lookup["rows"].get(evidence.get("row"), {})
                rival = lookup["rows"].get(evidence.get("rivalRow"), {})
                audit.append(
                    (
                        p,
                        s,
                        row["u"],
                        field,
                        decision["review"],
                        result["reason"],
                        original.get("kind", "invalid"),
                        original.get("film"),
                        original.get("scene"),
                        original.get("row"),
                        original.get("confidence"),
                        row[field + "_kind"],
                        row[field + "_film"],
                        row[field + "_scene"],
                        phrase(row["text"], decision["opening"]),
                        phrase(row["text"], evidence.get("span")),
                        evidence.get("scene"),
                        winner.get("row"),
                        winner.get("text"),
                        evidence.get("rival"),
                        rival.get("row"),
                        rival.get("text"),
                        evidence.get("contrast"),
                    )
                )
    (out / "units.tsv").write_text(table.to_tsv(rows), encoding="utf-8")
    require(
        table.read_table(out / "units.tsv") == rows, "unit table changed on readback"
    )
    with (out / "review.tsv").open("x", encoding="utf-8", newline="") as target:
        writer = csv.writer(target, **table.DIALECT)
        writer.writerow(
            (
                "participant",
                "session",
                "u",
                "field",
                "review",
                "decision",
                "initial_kind",
                "initial_film",
                "initial_scene",
                "initial_row",
                "initial_confidence",
                "final_kind",
                "final_film",
                "final_scene",
                "opening",
                "cited_phrase",
                "chosen_scene",
                "chosen_row",
                "chosen_text",
                "rival_scene",
                "rival_row",
                "rival_text",
                "contrast",
            )
        )
        for cells in audit:
            writer.writerow(
                [table.escape(x) if isinstance(x, str) else x for x in cells]
            )
    return {
        "units": len(rows),
        "unresolved": sum(r["status"] != "ok" for r in rows),
        "review": flagged,
    }


def execute(pack, out, policy, *, mode="offline", jobs=1, resume=False, sbt=None):
    require(policy in POLICIES, "unknown mapping policy")
    require(
        not out.exists() and not out.is_symlink() and out.parent.is_dir(),
        "output must be new with an existing parent",
    )
    require(mode in ("offline", "live", "supplied", "automatic"), "unknown mode")
    require(not resume or mode == "live", "resume requires --live")
    program = preview.sbt_program(sbt)
    study = pack / "input"
    if mode in ("supplied", "automatic"):
        require(not pack.exists(), "demo needs a new pack")
        demo.prepare(study, mode == "automatic")
    require((study / "manifest.json").is_file(), "missing study manifest")
    require(
        mode != "live" or driver.read(study / "manifest.json")["model"] != demo.MODEL,
        "refuse live calls for stub inputs",
    )
    cache = pack / "cache"
    # A failed run retains its private diagnostics. Resume gets a new staging
    # directory and can reuse only recordings bound to this exact input.
    partial = Path(tempfile.mkdtemp(dir=out.parent, prefix=f".{out.name}.partial-"))
    staged = partial / "result"
    passes = ("first",) if policy == "first" else ("first", "second")
    operations = [
        (
            "prepare" if name == "first" else "rivals",
            study,
            cache,
            policy,
            partial / f"{name}.json",
        )
        for name in passes
    ]
    replay = ("replay", study, cache, policy, staged)
    if mode == "offline":
        stage(program, [*operations, replay], partial / "offline.log")
    summary = {}
    for name, operation in zip(passes, operations):
        requests = partial / f"{name}.json"
        if mode != "offline":
            stage(program, [operation], partial / f"{name}.log")
        if mode in ("automatic", "supplied"):
            demo.stub(requests, cache / name, name == "second")
        result = driver.run(
            requests,
            cache / name,
            live=mode == "live",
            jobs=jobs,
            resume=resume and (cache / name).exists(),
        )
        summary[name] = {
            k: v
            for k, v in result.items()
            if k not in ("mode", "elapsed_seconds", "resumed")
        }
    if mode != "offline":
        stage(program, [replay], partial / "replay.log")
    counts = write_tables(study, staged)
    artifacts = {
        str(f.relative_to(staged)): sha(f)
        for f in sorted(staged.rglob("*"))
        if f.is_file()
    }
    proof = dict(
        schema="storymodel4s.preview.cross-film/v1",
        policy=policy,
        passes=summary,
        files=artifacts,
        **counts,
    )
    driver.write(staged / "preview.json", proof)
    require(
        not out.exists() and not out.is_symlink(), "output appeared during execution"
    )
    staged.rename(out)
    # Only generated prompts and build logs remain, all attributable to this new output.
    for name in (*passes, "replay", "offline"):
        for suffix in (".json", ".log"):
            (partial / (name + suffix)).unlink(missing_ok=True)
    partial.rmdir()
    return proof


def compare(saved, fresh):
    def digests(folder):
        # Walk explicitly so inaccessible directories, dangling links, and extra
        # subtrees cannot disappear from one side of the comparison.
        require(folder.is_dir() and not folder.is_symlink(), "expected saved directory")
        pending = [folder]
        files = {}
        while pending:
            for p in pending.pop().iterdir():
                name = str(p.relative_to(folder))
                require(not p.is_symlink(), "unexpected link in result")
                if p.is_dir():
                    files[name] = None
                    pending.append(p)
                else:
                    require(p.is_file(), "unexpected non-file in result")
                    files[name] = sha(p)
        return files

    require(
        digests(saved) == digests(fresh), "saved run differs from regenerated artifacts"
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pack", type=Path)
    p.add_argument("out", type=Path, nargs="?")
    p.add_argument("--policy", choices=POLICIES)
    p.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    p.add_argument("--resume", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--demo", choices=("supplied", "automatic"))
    mode.add_argument("--verify", type=Path)
    args = p.parse_args(argv)
    if (args.out is None) == (args.verify is None) or (args.resume and not args.live):
        p.error("give either OUT or --verify SAVED. Only --live can resume.")
    try:
        pack = args.pack.resolve()
        if args.verify:
            saved = args.verify.absolute()
            proof_file = saved / "preview.json"
            require(
                not saved.is_symlink()
                and not proof_file.is_symlink()
                and proof_file.is_file(),
                "expected a regular preview receipt",
            )
            policy = driver.read(proof_file)["policy"]
            require(args.policy in (None, policy), "saved policy differs")
            with tempfile.TemporaryDirectory(dir=saved.parent) as folder:
                fresh = Path(folder) / "regenerated"
                proof = execute(pack, fresh, policy)
                compare(saved, fresh)
            print("Verified by offline replay.")
        else:
            chosen = args.demo or ("live" if args.live else "offline")
            proof = execute(
                pack,
                args.out.absolute(),
                args.policy or "full",
                mode=chosen,
                jobs=args.jobs,
                resume=args.resume,
            )
        print(
            json.dumps(
                {k: proof[k] for k in ("units", "unresolved", "review", "policy")}
            )
        )
        return 0 if not proof["unresolved"] else 1
    except Exception as e:
        print(
            "Refused. "
            + (
                str(e)
                if isinstance(e, (FAIL, preview.Refusal, preview.Failure))
                else type(e).__name__
            ),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
