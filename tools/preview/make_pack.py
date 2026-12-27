#!/usr/bin/env python3
"""Make a data pack for run_study.py from a study export and a cache of recorded replies.

Usage:
    make_pack.py EXPORT CACHE PACK [--source FILE] [--parts FILE] [--provider NAME]
                 [--exclude-participant ID]... [--allow-absent-exclusion ID]...

EXPORT is a study export: `index.json` and the session files it names (see run_study.py).
CACHE is a directory of recorded replies, one file per exchange, as
`tools/agentmapping/run_export.py` writes them. It may hold other studies' records beside
this study's. PACK is the directory to make, in the layout `run_study.py` reads:

    PACK/export/            `index.json`, the kept sessions' files, `source.csv` and
                            `parts.json`; and the export's `clock.json` and `manifest.json`
                            when it has them (the manifest only when no session is excluded)
    PACK/cache/             the records the kept sessions' prompts key to, and no other file
    PACK/pack-receipt.json  what the pack was made from and what it holds

The pack holds study text; keep it outside the repository.

The source table and the parts file:

- They are the export's own `source.csv` and `parts.json` when it holds them, as an export
  written by `agentStudyPrepare` or `agentMappingStudyExport` does.
- An export that holds neither, as one written by `tools/filmfestival/ff_export_run.py`, needs
  them given: `--source FILE` and `--parts FILE` are copied in under the two fixed names. An
  option is refused when the export holds that file itself, so a pack never holds a source
  other than the one its export came with.

Excluding participants:

- `--exclude-participant ID` may repeat. A session is excluded when its entry in `index.json`
  names that participant, exactly. Nothing else decides it.
- An excluded ID that no entry names is refused, because a mistyped ID would keep the
  session it meant. An ID that is expected to have no session is given again with
  `--allow-absent-exclusion ID` (it may repeat, and must name an excluded ID); the receipt
  lists such IDs under `absentExclusionsAllowed`.
- An excluded session's file is never opened, read, hashed or copied, and neither is any
  cache record of its prompts: their keys are never computed. The export's `manifest.json`
  describes every session, so with an exclusion it is not opened either, and is left out.
- With no exclusion `index.json` is copied byte for byte. With one, the written index is the
  export's index with the excluded entries taken out of `sessions` and nothing else changed.
  That is still an export the commands take, because nothing in an index or a session file
  binds the set of sessions. The index holds no count of sessions and no hash over their
  list; a session file names no other session and no manifest; and each entry carries its
  own session's prompt hashes. `manifestSha256` is the hash of the manifest the whole study
  was prepared from. The Scala reader copies it into each bundle's provenance and compares
  it with nothing (`StudyExport.parseIndex`, `StudyExecution.prepare`), and `run_study.py`
  compares it with `manifest.json` only when the pack holds that file. It is kept as
  recorded: `bundle_table.py` requires a bundle's manifest hash to be the index's (`SHARED`),
  and a kept session's bundle names the same manifest as it would from the whole export.
  Only `agentStudyExecute`'s run descriptor hashes the list of session files
  (`StudyExecution.run`); `run_study.py` does not use that command.
- A kept entry may not name an excluded session's file, by another spelling, in another
  case, through a symbolic link, by another Unicode normalization or by a hard link: such a
  build is refused. Names are compared resolved and case-folded, and files by their device
  and inode from `os.stat`, which reads metadata and never opens a file.
- The same check is made of every other file the build opens or copies, before it is opened:
  the source table and the parts file, given or the export's own; the clock and the manifest;
  and each cache record a kept prompt keys to, as the walk comes to it. Any of them that is an
  excluded session's file is refused.

The cache:

- Only the records the kept sessions' prompts key to are copied. A prompt's records are found
  by the driver's own walk over its tries (`run_export.run_chunk`, the routine
  `run_study.py` counts recorded prompts with), run with a client version that refuses to be
  asked, so no client is started: the first try's record, and each retry's until a reply the
  replay accepts. No key rule and no retry rule is restated here. The walk runs inside
  `run_study.no_process`, so no process can be started during it.
- CACHE is never listed. A file in it is opened only under a name computed from a kept
  prompt.
- A prompt with a try that is not recorded is counted and does not stop the build: the tries
  that are recorded are still copied, and a later live run asks only for the rest.

Before the pack is given its name it is checked as `run_study.py` checks a pack, with that
command's own functions: its export (`read_export`, `read_source`), its cache (`check_cache`)
and its recorded prompts (`recorded_chunks`). The counts printed and written are that count
of the pack itself.

The receipt (`storymodel4s.preview.pack-receipt/v1`) is written last. It holds counts,
checksums and the study's own names only: the model and condition; the SHA-256 of the
export's `index.json` and how many sessions it lists; the SHA-256 of the pack's `index.json`,
`source.csv`, `parts.json` and `clock.json`, and whether the manifest was copied, left out or
absent; how many sessions were kept and excluded, how many prompts the pack has, how many of
them lack a recording and how many records were copied; per kept session its participant,
session, prompts and prompts without a recording; per excluded ID how many sessions it
excluded; and the excluded IDs that named no session and were allowed to. It holds no path
and no time, so two builds from the same inputs write the same bytes.

Nothing this command prints, and nothing in the receipt, holds prompt, reply or unit text.

Exit status:

    0  the pack was made; prompts without a recording are counted, not refused
    2  a refusal: PACK or `PACK.partial` exists; PACK's parent directory does not; CACHE is
       not a directory; EXPORT is not an export `run_study.py` takes once the excluded
       sessions are out of it; the source table or the parts file is missing, or given
       twice; a cache record a kept prompt keys to is unusable; a path holds a control
       character; an excluded ID names no session and was not allowed to, or an ID allowed
       to be absent is not excluded; a kept session's file, or any other file the build
       would open or copy, is an excluded session's
    3  a failure part-way

The pack is built in the sibling directory `PACK.partial` and renamed to PACK only when
every step has succeeded. On any other exit that directory is removed, so nothing is left.
"""

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import run_study  # noqa: E402

driver, client = run_study.driver, run_study.client
Refusal, Unrecorded = run_study.Refusal, run_study.Unrecorded

RECEIPT_SCHEMA = "storymodel4s.preview.pack-receipt/v1"
# What PACK holds, and the directory that is built in before it is renamed to PACK.
EXPORT, CACHE, RECEIPT, PARTIAL = "export", "cache", "pack-receipt.json", ".partial"
INDEX, SOURCE, PARTS = "index.json", "source.csv", "parts.json"
MANIFEST, CLOCK = "manifest.json", "clock.json"
FIXED = (INDEX, SOURCE, PARTS, MANIFEST, CLOCK)
COPIED, LEFT_OUT, ABSENT = "copied", "left-out", "absent"
BUILT, REFUSED, FAILED = 0, 2, 3


class Failure(Exception):
    """A step failed part-way: PACK is not created."""


def say(line):
    print(line, flush=True)


def warn(line):
    print(line, file=sys.stderr, flush=True)


def read_index(export):
    """(index.json's bytes, the index, its session entries), or a refusal.

    Only what deciding the kept sessions needs is checked here: each entry must name its
    participant, session and file. An entry that does not is a refusal, never a kept
    session. Everything else about the export is checked by `run_study.read_export`, on the
    pack's own export, once the excluded sessions are out of it.
    """
    try:
        with open(os.path.join(export, INDEX), "rb") as handle:
            raw = handle.read()
    except OSError:
        raise Refusal("EXPORT has no readable index.json") from None
    try:
        index = json.loads(raw)
    except ValueError:
        raise Refusal("EXPORT's index.json is not JSON") from None
    entries = index.get("sessions") if isinstance(index, dict) else None
    named = isinstance(entries, list) and all(
        isinstance(entry, dict)
        and all(
            isinstance(entry.get(key), str)
            for key in ("participant", "session", "file")
        )
        for entry in entries
    )
    if not named:
        raise Refusal(
            "EXPORT's index.json does not name each session's participant, session and file"
        )
    return raw, index, entries


def inside(name):
    """Whether a session file's name is a plain path under the export, and not a fixed name.

    An absolute name starts with `/`, so its first part is empty and it is not plain: no
    separate check for one is needed.
    """
    plain = all(part not in ("", ".", "..") for part in name.split("/"))
    return plain and name.casefold() not in FIXED


def resolved(export, name):
    """A session file's name as it is compared: where it leads, with symbolic links followed.

    Two spellings of one path, or of one case, or a link and the file it leads to, are one.
    Following a link reads the link, never the file it leads to, so an excluded session's
    file is not opened by this.
    """
    return os.path.realpath(os.path.join(export, name)).casefold()


def identity(export, name):
    """(device, inode) of the file a session's name leads to, or None if there is none.

    `os.stat` reads the file's metadata and never opens it. Two names with one identity are
    one file whatever their spelling: a hard link, or another Unicode normalization of a name
    the file system takes as the same.
    """
    try:
        held = os.stat(os.path.join(export, name))
    except (OSError, ValueError):
        return None
    return held.st_dev, held.st_ino


class Barred:
    """The excluded sessions' files, by resolved name and by identity, to test a path against.

    Testing a path follows its links and reads its metadata, and never opens it.
    """

    def __init__(self, export, dropped):
        self.names = {resolved(export, entry["file"]) for entry in dropped}
        self.ids = {identity(export, entry["file"]) for entry in dropped} - {None}

    def holds(self, path):
        """Whether the path leads to an excluded session's file, by any name or link."""
        if not self.names:
            return False
        return resolved("", path) in self.names or identity("", path) in self.ids


@contextlib.contextmanager
def barring(barred, provider=driver.PROVIDER):
    """While inside, a cache record that is an excluded session's file is refused unopened.

    The client's own `call` opens a record; it is wrapped, and the record's path is made by the
    client's own `cache_key`, so no key rule is restated here.
    """
    selected = driver.transport(provider)
    call = selected.call

    def checked(model, prompt, system, cache_dir, version, **settings):
        path = os.path.join(cache_dir, selected.cache_key(model, system, prompt) + ".json")
        if barred.holds(path):
            raise Refusal("a cache record a kept prompt keys to is an excluded session's file")
        return call(model, prompt, system, cache_dir, version, **settings)

    selected.call = checked
    try:
        yield
    finally:
        selected.call = call


def decide(export, entries, excluded, absent_allowed):
    """(the kept entries, {excluded ID: the sessions it excludes}, the `Barred` files).

    Every excluded ID must name a session, unless it was also given as an ID allowed to be
    absent: a mistyped ID would otherwise exclude nothing and keep the session it meant.
    """
    stray = sorted(absent_allowed - excluded)
    if stray:
        raise Refusal(
            "--allow-absent-exclusion names an ID that is not excluded: "
            + ", ".join(stray)
        )
    named = {entry["participant"] for entry in entries}
    unmatched = sorted(
        ident for ident in excluded - named if ident not in absent_allowed
    )
    if unmatched:
        raise Refusal(
            "an excluded ID names no session in the index: "
            + ", ".join(unmatched)
            + "; give it also with --allow-absent-exclusion if that is expected"
        )
    kept = [entry for entry in entries if entry["participant"] not in excluded]
    dropped = [entry for entry in entries if entry["participant"] in excluded]
    if not all(inside(entry["file"]) for entry in kept):
        raise Refusal(
            "the index names a session file that is not a path inside EXPORT, or that has "
            "a name the pack fixes"
        )
    # A file an excluded session names is not opened, whoever else names it, by any
    # spelling or through a symbolic link; and by identity, for what a name cannot show: a
    # hard link, another normalization.
    barred = Barred(export, dropped)
    if any(barred.holds(os.path.join(export, entry["file"])) for entry in kept):
        raise Refusal("a kept session and an excluded one name the same file")
    counts = {
        ident: sum(1 for entry in dropped if entry["participant"] == ident)
        for ident in sorted(excluded)
    }
    return kept, counts, barred


def source_files(export, given):
    """{name in the pack: the file to copy} for the source table and the parts file."""
    chosen = {}
    for name, option in ((SOURCE, "--source"), (PARTS, "--parts")):
        own, other = os.path.join(export, name), given[name]
        if other is None and not os.path.isfile(own):
            raise Refusal(f"EXPORT has no {name} and none was given with {option}")
        if other is not None and os.path.lexists(own):
            raise Refusal(
                f"EXPORT holds its own {name}; {option} is for an export that has none"
            )
        if other is not None and not os.path.isfile(other):
            raise Refusal(f"the file given with {option} is not a file")
        chosen[name] = own if other is None else other
    return chosen


def written_index(raw, index, entries, kept):
    """The pack's index.json: the export's bytes, or its index without the excluded entries."""
    if len(kept) == len(entries):
        return raw
    return (json.dumps(dict(index, sessions=kept), indent=1) + "\n").encode("utf-8")


def copy(origin, target):
    """Copy one file's bytes, making the directories above the target."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(origin, target)


def recorded_tries(index, chunk, attempts, suffix, cache, turns, provider=driver.PROVIDER):
    """(the cache keys of a prompt's recorded tries, whether the replay has all it reads).

    The keys and the tries are the driver's (`run_export.run_chunk`): the walk is run for one
    try, then two, and so on, each time with a client version that refuses to be asked. The
    walk that reaches a try with no record stops there, and the keys are those of the walk
    before it. The walk that ends, by an accepted reply or by the last try, has every record
    the replay reads. A reply is accepted by the driver's rule for the export's protocol
    (`run_export.acceptance`), as the replay and the driver judge it.
    """
    keys = []
    for tries in range(1, attempts + 1):
        try:
            keys, accepted, _ = driver.run_chunk(
                index["model"],
                index["system"],
                chunk["prompt"],
                tries,
                suffix,
                cache,
                run_study.refuse_to_be_asked,
                turns,
                driver.acceptance(index, chunk),
                provider,
            )
        except Unrecorded:
            return keys, False
        except client.ProtocolFailure as error:
            raise Refusal(f"CACHE cannot be used: {error}") from None
        except OSError as error:
            kind = type(error).__name__
            raise Refusal(f"a cache record cannot be read ({kind})") from None
        if accepted:
            break
    return keys, True


def checked_cache(index, sessions, attempts, suffix, packed, found, provider=driver.PROVIDER):
    """Per session, the prompts of the pack that lack a recording, as run_study.py counts.

    The pack's own cache is checked and walked by `run_study.py`'s functions, and the walk
    must find what was found in CACHE: the same prompts recorded, by the same number of
    tries. Otherwise a record that was found was not packed, and the build fails.
    """
    try:
        run_study.check_cache(packed, provider)
        counted = run_study.recorded_chunks(index, sessions, attempts, suffix, packed, provider)
    except Refusal as refusal:
        raise Failure(
            f"the cache that was packed is not one run_study.py takes: {refusal}"
        ) from None
    walked = [[len(keys) if whole else None for keys, whole in row] for row in found]
    if walked != [[c if c is None else c[0] for c in row] for row in counted]:
        raise Failure(
            "the cache that was packed does not hold the tries found recorded"
        )
    return [sum(1 for c in row if c is None) for row in counted]


def build(args, state):
    """Every step; returns the exit status of a build that completed."""
    export, cache, pack = (
        os.path.abspath(path) for path in (args.export, args.cache, args.pack)
    )
    given = {SOURCE: args.source, PARTS: args.parts}
    stage = pack + PARTIAL
    paths = [export, cache, pack] + [path for path in given.values() if path]
    if any(ord(c) < 32 or ord(c) == 127 for path in paths for c in path):
        raise Refusal("a path holds a control character")
    if os.path.lexists(pack):
        raise Refusal("PACK exists; a pack is never written over another")
    if os.path.lexists(stage):
        raise Refusal(
            f"{stage} exists, left by a build that was stopped; remove it, or name "
            "another PACK"
        )
    if not os.path.isdir(os.path.dirname(pack)):
        raise Refusal("the directory PACK is to be made in does not exist")
    if not os.path.isdir(cache):
        raise Refusal("CACHE is not a directory")
    raw, listed, entries = read_index(export)
    absent_allowed = set(args.allow_absent_exclusion)
    kept, excluded, barred = decide(
        export, entries, set(args.exclude_participant), absent_allowed
    )
    files = source_files(export, given)
    whole = len(kept) == len(entries)
    manifest = ABSENT
    if os.path.lexists(os.path.join(export, MANIFEST)):
        manifest = COPIED if whole else LEFT_OUT
    for name, wanted in ((MANIFEST, manifest == COPIED), (CLOCK, True)):
        if wanted and os.path.lexists(os.path.join(export, name)):
            files[name] = os.path.join(export, name)
    files.update({entry["file"]: os.path.join(export, entry["file"]) for entry in kept})
    # Every file to be copied, tested before any is opened: none may be an excluded session's.
    for name, origin in files.items():
        if barred.holds(origin):
            raise Refusal(f"{name} would be copied from an excluded session's file")

    os.mkdir(stage)
    state["stage"] = stage
    staged, packed = os.path.join(stage, EXPORT), os.path.join(stage, CACHE)
    os.mkdir(staged)
    with open(os.path.join(staged, INDEX), "wb") as handle:
        handle.write(written_index(raw, listed, entries, kept))
    for name, origin in files.items():
        try:
            copy(origin, os.path.join(staged, name))
        except OSError as error:
            kind = type(error).__name__
            raise Refusal(f"cannot copy {name} into the pack ({kind})") from None
    # From here the export that is read is the pack's own: it names no excluded session.
    index, index_sha, sessions, attempts, suffix = run_study.read_export(staged)
    source = run_study.read_source(staged, index)

    turns = driver.Turns()
    # No process can be started during the walk: a record that vanishes between the driver's
    # check that it exists and its reading is then a try that is not recorded, never a call.
    provider = args.provider
    with run_study.no_process(), barring(barred, provider):
        found = [
            [
                recorded_tries(index, chunk, attempts, suffix, cache, turns, provider)
                for chunk in chunks
            ]
            for _, chunks in sessions
        ]
    records = sorted(
        {key + ".json" for row in found for keys, _ in row for key in keys}
    )
    os.mkdir(packed)
    for name in records:
        copy(os.path.join(cache, name), os.path.join(packed, name))
    lacking = checked_cache(index, sessions, attempts, suffix, packed, found, provider)

    clock = os.path.join(staged, CLOCK)
    prompts = sum(len(chunks) for _, chunks in sessions)
    receipt = {
        "schema": RECEIPT_SCHEMA,
        "model": index["model"],
        "condition": index["condition"],
        "from": {
            "schema": index["schema"],
            "indexSha256": hashlib.sha256(raw).hexdigest(),
            "sessions": len(entries),
        },
        "export": {
            "indexSha256": index_sha,
            "sourceSha256": source[SOURCE],
            "partsSha256": source[PARTS],
            "clockSha256": run_study.file_sha(clock) if os.path.isfile(clock) else None,
            "manifest": manifest,
        },
        "sessions": len(sessions),
        "excludedSessions": len(entries) - len(sessions),
        "prompts": prompts,
        "promptsWithoutRecording": sum(lacking),
        "recordsCopied": len(records),
        "kept": [
            {
                "participant": entry["participant"],
                "session": entry["session"],
                "prompts": len(chunks),
                "promptsWithoutRecording": lacked,
            }
            for (entry, chunks), lacked in zip(sessions, lacking)
        ],
        "excluded": [
            {"participant": ident, "sessions": count}
            for ident, count in excluded.items()
        ],
        "absentExclusionsAllowed": [
            ident for ident, count in excluded.items() if count == 0
        ],
    }
    if os.path.lexists(pack):
        raise Failure("PACK appeared during the build")
    if provider != driver.PROVIDER:
        receipt["provider"] = provider
    # The receipt is written last, so that only a pack whose every step succeeded has one.
    text = json.dumps(receipt, indent=1) + "\n"
    with open(os.path.join(stage, RECEIPT), "w", encoding="utf-8") as handle:
        handle.write(text)
    os.rename(stage, pack)
    state["stage"] = None

    say(
        f"pack: sessions={len(sessions)} excluded={len(entries) - len(sessions)} "
        f"prompts={prompts} unrecorded={sum(lacking)} records={len(records)}"
    )
    if excluded:
        # The IDs are the ones typed at the command, never a name read from a file.
        counts = " ".join(f"{ident}={count}" for ident, count in excluded.items())
        say(f"excluded: {counts}")
    say(f"receipt: sha256={hashlib.sha256(text.encode('utf-8')).hexdigest()}")
    say(f"done: pack={pack}")
    return BUILT


def arguments(argv):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("export", metavar="EXPORT", help="the study export directory")
    parser.add_argument(
        "cache", metavar="CACHE", help="the directory of recorded replies"
    )
    parser.add_argument(
        "pack", metavar="PACK", help="the directory to make; refused if it exists"
    )
    parser.add_argument(
        "--source",
        metavar="FILE",
        help="the source table, for an export that holds no source.csv",
    )
    parser.add_argument(
        "--parts",
        metavar="FILE",
        help="the parts file, for an export that holds no parts.json",
    )
    parser.add_argument(
        "--exclude-participant",
        metavar="ID",
        action="append",
        default=[],
        help="leave out every session of this participant; may repeat",
    )
    parser.add_argument(
        "--allow-absent-exclusion",
        metavar="ID",
        action="append",
        default=[],
        help="an excluded ID that may name no session; may repeat",
    )
    parser.add_argument("--provider", choices=driver.PROVIDERS, default=driver.PROVIDER,
                        help="only copy records from this provider. This makes no calls")
    return parser.parse_args(argv)


def main(argv=None):
    args = arguments(argv)
    state = {"stage": None}
    try:
        return build(args, state)
    except Refusal as refusal:
        warn(f"refused: {refusal}")
        return REFUSED
    except Failure as failure:
        warn(f"failed: {failure}")
    except KeyboardInterrupt:
        warn("failed: interrupted")
    except Exception as error:
        # An error's message could quote what it failed on, so only its kind and place are said.
        frame = traceback.extract_tb(error.__traceback__)[-1]
        place = f"{os.path.basename(frame.filename)}:{frame.lineno}"
        warn(f"failed: an unexpected {type(error).__name__} at {place}")
    finally:
        # Only a directory this build made is removed: `stage` is set once it was made.
        if state["stage"] is not None:
            shutil.rmtree(state["stage"], ignore_errors=True)
            if os.path.lexists(state["stage"]):
                warn(f"left: {state['stage']} could not be removed")
    return FAILED


if __name__ == "__main__":
    sys.exit(main())
