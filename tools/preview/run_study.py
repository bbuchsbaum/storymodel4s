#!/usr/bin/env python3
"""Take a study's data pack to its bundles and its table of units, in one command.

Usage:
    run_study.py PACK OUT [--offline] [--jobs N] [--sbt CMD] [--provider NAME]
    run_study.py PACK --verify SAVED [--sbt CMD]

By default a missing prompt uses the subscription client. Explicitly selecting
--provider anthropic-messages-v1 uses the separately billed Messages API with
ANTHROPIC_API_KEY. Only use live mode for approved inputs. See docs/guide/messages-api.md.
Status: no live client call has yet been made through this command. Its live path has been
tested only with a stub client and simulated HTTPS responses. The offline path has been
rehearsed on recorded development sessions. Verification infers the provider from the saved run.

A data pack is a directory that holds a study export and the replies recorded for it:

    PACK/export/   a study export (`storymodel4s.agentmapping.study-export/v1` or `/v2`):
                   `index.json` and the session files it names, as `agentStudyPrepare`,
                   `agentMappingStudyExport` or `tools/filmfestival/ff_export_run.py` writes
                   them. Beside them, the timed source the study was prepared against, under
                   two fixed names: `source.csv` and `parts.json` (the two Scala commands
                   already write them there; a FilmFestival export needs its
                   `annotations.csv` copied in as `source.csv`).
    PACK/cache/    the recorded replies, one file per exchange, as
                   `tools/agentmapping/run_export.py` writes them. It may be absent or
                   partial before a live run.

The pack holds study text; keep it, and OUT, outside the repository.

What the command does, in order:

1. Checks the pack and refuses a malformed one. The export must pass the driver's own check
   (`run_export.load_export`: the schema, the system prompt's hash, every prompt's hash) and
   the table's (`bundle_table.read_index`). `source.csv` and `parts.json` must have the hashes
   the index records as `sourceSha256` and `partsSha256`; a `/v1` index records neither, and
   their hashes are then only written to the receipt. A `manifest.json` in the export must
   have the index's `manifestSha256`. Every `*.json` file in the cache must be UTF-8 JSON
   with no `NaN` or `Infinity` and pass `run_export.import_refusal`, which applies each rule
   of the import's `HarnessCacheImport.record` and is stricter where the readers differ.
   A pack whose export has no prompt must still have a cache directory, as the import needs.
2. Counts the export's prompts with and without a recorded reply. The count is the driver's
   own walk over each prompt's tries (`run_export.run_chunk`), run with a client version that
   refuses to be asked: the driver asks for the version only when it is about to make a call,
   so the walk stops at the first exchange that is not recorded and starts no client. No
   process can be started while it walks: a record that vanishes as it is read is not
   recorded, and the client is not started for it. A prompt
   counts as recorded when every reply the replay will read for it is in the cache, its
   retries included.
3. With `--offline`, refuses if any reply is missing: it says how many, and in which sessions.
4. Without `--offline`, runs the driver for the export when a reply is missing. The model is
   the export's, the calls go through the chosen provider, and the driver's
   own refusals apply. New replies are recorded in PACK/cache. When nothing is missing the
   driver is not run and the client is not started, not even for its version.
5. In one sbt session, imports the cache (`agentHarnessImport`) and builds one bundle per
   participant-session with no model call (`agentStudyBundle`).
6. Writes the table of units with `tools/agentmapping/bundle_table.py`.
7. Writes the receipt.

OUT, when the run completes, holds:

    bundles/PARTICIPANT_SESSION.bundle.json   one bundle per participant-session
    units.tsv                                 one row per recall unit (see bundle_table.py)
    sbt.log                                   everything sbt printed
    receipt.json                              what the run was and what it made

The receipt (`storymodel4s.preview.run-study-receipt/v1`) records whether the run was offline;
the model and provider; the export's identity (the SHA-256 of its `index.json`, and of
`source.csv` and `parts.json`); how many prompts the export has, how many were recorded before
the run and how many model calls the run made (0 when offline); the exchanges the replay
reads, and each retried and each failed chunk; per session its bundle's file name and SHA-256;
the table's row count, its unresolved rows by problem and its SHA-256; and the repository's
commit, with `repository.state` saying where the commit was read:

    git                     git names this checkout's commit; `dirty` says whether the
                            working tree differs from it
    git-unreadable          the metadata is there and git cannot name this directory's
                            commit; the commit is null
    commit-file             there is no git metadata, and a `COMMIT` file at the repository
                            root names a commit (40 to 64 lowercase hexadecimal digits);
                            `dirty` is null, as nothing says whether the files still match
    commit-file-unreadable  there is no git metadata, and `COMMIT` names no commit; null
    no-git                  there is no git metadata and no `COMMIT` file; null

A `git archive` export has no git metadata, so the export step should write the file:
`git rev-parse HEAD > EXPORT/COMMIT`. The receipt holds no time of day and no duration. Two
runs of one pack in one unchanged checkout, the second after the first has recorded every
reply, differ only in `offline`, `recordedBefore`, `missingBefore` (at the top and in each
session) and `modelCalls`.

Nothing this command prints, and nothing in the receipt, holds prompt, reply or unit text:
only counts, hashes, file names and the study's own names for its sessions. What sbt prints
goes to `sbt.log` and is never read. The bundles and the table do hold text. `sbt.log` holds
the paths of the run, any reason the Scala commands give for a refusal and any JVM trace;
read it before sharing it.

Exit status:

    0  the run completed: every chunk has a reply that parsed, and no table row is unresolved
    1  the run completed and OUT is whole, but a chunk failed every try (its units are
       `unparsable-chunk` in the bundle) or a table row is unresolved; the receipt and one
       line on standard error say which
    2  a refusal, before anything was started: nothing is written, OUT is not created and no
       client and no sbt is started. OUT exists; `OUT.partial` exists; OUT's parent directory
       does not; the pack is malformed; `--offline` and a reply is missing; the driver refuses
       (a variable that would route calls away from the subscription is set); sbt cannot
       build here; a path holds a control character
    3  a failure part-way: the driver stopped, sbt failed, the import or the bundle command
       refused, a bundle is missing, or the table could not be written. OUT is not written.

A run is built in the sibling directory `OUT.partial` and renamed to OUT only when every step
has succeeded, so an OUT that exists is a complete run. `OUT.partial` is made only once the
replies are all recorded, just before sbt is started. A failure before then (the driver
stopped, or a reply is still not recorded) leaves no `OUT.partial` and nothing else of the
run, only the replies the driver recorded in PACK/cache; the next run asks only for the rest.
A failure from then on leaves `OUT.partial` in place with whatever was built, and the message
says so: `sbt.log`; `work/recordings`, the imported cache, which holds every reply's text,
once the import has written it (it is removed only before the last check, that OUT has not
appeared); `table.log` when the table command refused. Neither `work/recordings` nor
`sbt.log` should be shared as it is. Remove `OUT.partial` before the next run to the same OUT.

Checking a saved run (`--verify SAVED`):

SAVED is an OUT that an earlier run wrote. `--verify` makes the run again from PACK, offline,
in a new temporary directory, and compares what it made with SAVED byte for byte, with
`tools/agentmapping/compare_bundles.py`. It writes nothing in SAVED or in PACK. The pack must
be named: the receipt identifies the pack's export by checksums, not by where it is.

1. SAVED must hold a receipt (`storymodel4s.preview.run-study-receipt/v1`), a `bundles/`
   directory and `units.tsv`, so a run that did not complete is refused. The pack is
   checked as a run checks it (step 1 above), and its export must be the one the receipt
   names: the model, the provider, the export's schema and condition, and the checksums of
   `index.json`, `source.csv` and `parts.json`. Every reply the replay reads must be
   recorded, as with `--offline`. Otherwise it refuses, says
   what differs, and starts nothing.
2. The run is made as `PACK OUT --offline` makes it, into the temporary directory, so no
   client is started, not even for its version, and none needs to be on the search path.
3. Every bundle and the table must be byte-identical to SAVED's. A bundle or a table that
   only one side has is a difference. The receipts must agree but for the fields that differ
   between two runs of one pack (above): `offline`, `recordedBefore`, `missingBefore` (at the
   top and in each session) and `modelCalls`, and also `repository`, as a run may be checked
   from another checkout or commit; the two commits are printed. The v1 receipt holds no
   checksum of the replies: a reply that was changed shows as the bundle, the table and the
   receipt it changes.
4. A difference is said on standard error, one line each, by session and, where it is in a
   unit, by unit number, with the names of the fields or columns that differ. A field or
   column is named only when it is one the bundle, the table or the receipt is known to
   have; any other is said as "unnamed". No text and no value is quoted.

What it reproduces is the saved run, findings included: a SAVED whose run exited 1 (a chunk
with no reply that parsed, or an unresolved table row) is reproduced with exit 0, and the
regenerated run's `finding:` lines still appear on standard error. The regenerated run's own
lines are printed as a run prints them, but for its last (`done: ...`); its `sbt: log` line
names a file in the temporary directory. That directory is removed, unless the run failed
part-way: then it is kept, the message names it, and it holds `sbt.log` and the imported
replies (see above). `--offline` and `--jobs` are refused with `--verify`. Exit status of
`--verify`: 0 SAVED is reproduced; 1 a difference; 2 a refusal (as above, and SAVED is not a
completed run, or the pack is not the one its receipt names); 3 a failure part-way.

sbt:

- The commands are run as `sbt -batch 'pipeline/runMain ...' 'pipeline/runMain ...'` from the
  repository root, so the import and the bundle step share one sbt start. Every path is
  absolute and is passed as one quoted argument. The run is judged by sbt's exit status and
  by the recordings and bundles existing, never by reading its output.
- sbt cannot load this build in a linked git worktree, where `.git` is a file (jgit raises
  `NoWorkTreeException`). The command refuses there. Run it from a normal clone or from a
  `git archive` export, or name an sbt that does work with `--sbt`.
- `--sbt CMD` runs the executable CMD in place of `sbt` and skips the checks of the checkout.
  CMD is looked up as the shell would, from the directory the command is run in, and run by
  the absolute path found.
- The first sbt start in a checkout compiles the library, and it resolves the build's
  dependencies: Maven artifacts, and the pinned grakern revision, which sbt clones unless
  `STORYMODEL4S_GRAKERN_BUILD` names a local checkout (see AGENTS.md, "Overrides"). Once
  those are on the machine a run needs no network. The command prints how long sbt took.
"""

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools", "agentmapping"))

import installed_runtime  # noqa: E402
import bundle_table  # noqa: E402
import compare_bundles  # noqa: E402
import run_export as driver  # noqa: E402

client = driver.client

RECEIPT_SCHEMA = "storymodel4s.preview.run-study-receipt/v1"
COMMANDS = "pipeline/runMain storymodel4s.pipeline.agentmapping."
# What OUT holds, and the directory that is built in before it is renamed to OUT.
BUNDLES, TABLE, LOG, RECEIPT, PARTIAL = (
    "bundles",
    "units.tsv",
    "sbt.log",
    "receipt.json",
    ".partial",
)
COMPLETE, FINDINGS, REFUSED, FAILED = 0, 1, 2, 3


class Refusal(Exception):
    """Nothing was started and nothing was written."""


class Failure(Exception):
    """A step failed part-way: OUT is not created."""


class Unrecorded(Exception):
    """Raised where the driver would start the client: the exchange it reached is not recorded."""


def refuse_to_be_asked():
    raise Unrecorded


def say(line):
    print(line, flush=True)


def warn(line):
    print(line, file=sys.stderr, flush=True)


def file_sha(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def name_of(entry):
    """A participant-session as its bundle is named."""
    return f'{entry["participant"]}_{entry["session"]}'


def read_export(export):
    """The export as the driver and the table both take it, or a refusal.

    (index, SHA-256 of index.json, sessions, tries in all, the suffix a retry adds.)
    """
    try:
        index, index_sha, sessions = driver.load_export(export)
        attempts, suffix, _ = driver.retry_rule(index)
        # A retry must be text that can be sent, as each prompt must.
        client.sha(suffix)
        bundle_table.read_index(export)
    except (driver.ExportError, bundle_table.TableError) as error:
        raise Refusal(f"the pack's export cannot be run: {error}") from None
    except UnicodeError:
        raise Refusal(
            "the pack's export holds text that is not valid Unicode"
        ) from None
    if not sessions:
        raise Refusal("the pack's export lists no sessions")
    return index, index_sha, sessions, attempts, suffix


def read_source(export, index):
    """{file name: SHA-256} of the source table and parts file, checked against the index."""
    hashes = {}
    for name, key in (("source.csv", "sourceSha256"), ("parts.json", "partsSha256")):
        try:
            hashes[name] = file_sha(os.path.join(export, name))
        except OSError:
            raise Refusal(f"the pack's export has no readable {name}") from None
        if key in index and index[key] != hashes[name]:
            raise Refusal(f"{name} does not have the hash the index records")
    manifest = os.path.join(export, "manifest.json")
    if os.path.lexists(manifest):
        try:
            same = file_sha(manifest) == index.get("manifestSha256")
        except OSError:
            raise Refusal("the pack's manifest.json cannot be read") from None
        if not same:
            raise Refusal("manifest.json does not have the hash the index records")
    return hashes


def refuse_constant(name):
    """`NaN` and `Infinity` are not JSON, and the import's reader refuses them."""
    raise ValueError(f"{name} is not JSON")


def check_cache(cache, provider=driver.PROVIDER):
    """Refuse a cache the import would refuse: every `*.json` file in it must be a record.

    The import reads every file whose name ends in `.json`, as UTF-8, and refuses them all if
    it refuses one. Bytes that are not UTF-8 are refused here; the import would read them with
    replacement characters.
    """
    if not os.path.lexists(cache):
        return
    if not os.path.isdir(cache):
        raise Refusal("the pack's cache is not a directory")
    for name in sorted(os.listdir(cache)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(cache, name), encoding="utf-8") as handle:
                record = json.load(handle, parse_constant=refuse_constant,
                                   object_pairs_hook=driver.messages_api.distinct)
        except (OSError, ValueError, RecursionError):
            raise Refusal(f"the cache file {name} cannot be read as JSON") from None
        why = driver.import_refusal(record, provider)
        if why is None and provider == driver.messages_api.PROVIDER:
            key = driver.messages_api.key_from_hashes(
                record["model"], record["systemSha"], record["promptSha"])
            if name != key + ".json":
                why = "its file name differs from the exchange identity"
        if why is not None:
            raise Refusal(
                f"the cache file {name} is not a record the import takes: {why}"
            )


@contextlib.contextmanager
def no_process():
    """While it is entered, starting any process raises `Unrecorded`.

    The walk reads only what is recorded. A record that vanishes between the driver's check that
    it exists and its reading would otherwise send the driver on to start the client; here it
    is a reply that is not recorded.
    """

    def refuse(*args, **kwargs):
        raise Unrecorded

    names = ("system", "posix_spawn", "posix_spawnp", "fork", "forkpty")
    names += ("execv", "execve", "execvp", "execvpe", "execl", "execle", "execlp")
    entries = [(subprocess, "Popen")]
    entries += [(os, name) for name in names if hasattr(os, name)]
    saved = [(owner, name, getattr(owner, name)) for owner, name in entries]
    for owner, name, _ in saved:
        setattr(owner, name, refuse)
    try:
        yield
    finally:
        for owner, name, value in saved:
            setattr(owner, name, value)


def recorded_chunks(index, sessions, attempts, suffix, cache, provider=driver.PROVIDER):
    """Per session, per chunk: (tries the replay reads, whether one was accepted), or None.

    None is a chunk with a reply the cache does not hold. This is the driver's own walk over a
    chunk's tries, its own keys and its own reading of a record and of a reply, with nothing
    restated here: a reply is accepted by the driver's rule for the export's protocol
    (`run_export.acceptance`), so a detail export is counted as the driver runs it. The driver
    asks for the client's version only when it is about to make a call, so a version that
    refuses to be asked stops the walk at the first exchange that is not recorded, before any
    client is started. No process can be started during the walk.
    """
    with no_process():
        return walk(index, sessions, attempts, suffix, cache, provider)


def walk(index, sessions, attempts, suffix, cache, provider=driver.PROVIDER):
    turns = driver.Turns()
    found = []
    for _, chunks in sessions:
        row = []
        for chunk in chunks:
            try:
                keys, accepted, _ = driver.run_chunk(
                    index["model"],
                    index["system"],
                    chunk["prompt"],
                    attempts,
                    suffix,
                    cache,
                    refuse_to_be_asked,
                    turns,
                    driver.acceptance(index, chunk),
                    provider,
                )
                row.append((len(keys), accepted))
            except Unrecorded:
                row.append(None)
            except client.ProtocolFailure as error:
                raise Refusal(f"the pack's cache cannot be used: {error}") from None
            except OSError as error:
                kind = type(error).__name__
                raise Refusal(f"a cache record cannot be read ({kind})") from None
        found.append(row)
    return found


def installation():
    """The bundled JVM, or an explicitly selected installation for this exact checkout."""
    try:
        return installed_runtime.discover(ROOT, repository)
    except installed_runtime.INVALID:
        raise Refusal("check the preview checksum, installation path and checkout revision") from None


def sbt_program(given):
    """The sbt to run, or a refusal where sbt cannot build this checkout."""
    if given is None:
        installed = installation()
        if installed is not None:
            if shutil.which("java") is None and not os.environ.get("JAVA_HOME"):
                raise Refusal("the installed preview requires Java 17 or newer")
            return installed
        if os.path.isfile(os.path.join(ROOT, ".git")):
            raise Refusal(
                "this checkout is a linked git worktree (its .git is a file), where sbt "
                "cannot load the build (jgit raises NoWorkTreeException); run from a normal "
                "clone or a `git archive` export, or name an sbt that works here with --sbt"
            )
        if not os.path.isfile(os.path.join(ROOT, "build.sbt")):
            raise Refusal(
                "there is no build.sbt two directories above this script; run it from its "
                "storymodel4s checkout"
            )
    program = "sbt" if given is None else given
    found = shutil.which(program)
    if found is None:
        raise Refusal(f"cannot find the executable {program}")
    # sbt is run from the repository root: a path relative to here must not be read from there.
    return os.path.abspath(found)


def commit_file():
    """The commit a `COMMIT` file at the repository root names, for a checkout with no git.

    The file is written by whoever made the export (`git rev-parse HEAD > EXPORT/COMMIT`); it
    says which commit the export was made from, not whether the files still match it.
    """
    path = os.path.join(ROOT, "COMMIT")
    if not os.path.lexists(path):
        return {"commit": None, "dirty": None, "state": "no-git"}
    try:
        with open(path, encoding="ascii") as handle:
            text = handle.read().strip()
    except (OSError, ValueError):
        text = ""
    if not re.fullmatch(r"[0-9a-f]{40,64}", text):
        return {"commit": None, "dirty": None, "state": "commit-file-unreadable"}
    return {"commit": text, "dirty": None, "state": "commit-file"}


def repository():
    """The checkout's commit: read from git, or else from a `COMMIT` file (`commit_file`).

    A checkout with no git metadata of its own is not asked: git would answer for whatever
    repository encloses it. The commit is given only when git names this directory as the
    top of its working tree. A `COMMIT` file is read only where there is no git metadata.
    """
    if not os.path.lexists(os.path.join(ROOT, ".git")):
        return commit_file()

    def git(*args):
        try:
            done = subprocess.run(
                ["git", "-C", ROOT, *args],
                env=client.child_environment(os.environ),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=300,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        return done.stdout.strip() if done.returncode == 0 else None

    top, commit = (
        git("rev-parse", "--show-toplevel"),
        git("rev-parse", "--verify", "HEAD"),
    )
    changed = git("status", "--porcelain")
    named = (
        None not in (top, commit, changed)
        and os.path.realpath(top) == os.path.realpath(ROOT)
        and re.fullmatch(r"[0-9a-f]{40,64}", commit)
    )
    if not named:
        return {"commit": None, "dirty": None, "state": "git-unreadable"}
    return {"commit": commit, "dirty": bool(changed), "state": "git"}


def drive(export, cache, model, jobs, provider=driver.PROVIDER):
    """Run the driver for the export: the model calls it made. Its own lines are passed on.

    The driver's lines hold no prompt or reply text (its `NothingQuoted` tests). Its receipt
    goes to a temporary file that is removed, so a refusal leaves nothing behind.
    """
    out, err = io.StringIO(), io.StringIO()
    with tempfile.TemporaryDirectory(prefix="run-study-") as scratch:
        path = os.path.join(scratch, "driver-receipt.json")
        argv = [export, cache, "--model", model, "--jobs", str(jobs), "--receipt", path]
        if provider != driver.PROVIDER:
            argv.extend(["--provider", provider])
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = driver.main(argv)
        for line in out.getvalue().splitlines():
            say(f"driver: {line}")
        for line in err.getvalue().splitlines():
            warn(f"driver: {line}")
        if code == 2:
            raise Refusal("the driver refused to start; no call was made")
        if code != 0:
            raise Failure(
                f"the driver stopped (exit {code}); the replies it recorded are kept in "
                "the pack's cache, and the next run asks only for the rest"
            )
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)["newCalls"]


def sbt_string(argument):
    """An argument as sbt's command parser reads one string, whatever it holds.

    sbt splits a command's arguments at spaces unless one is a double-quoted string, in which
    a backslash escapes a backslash or a quote (`StringEscapable` in sbt's parsers).
    """
    return '"' + argument.replace("\\", "\\\\").replace('"', '\\"') + '"'


def sbt_commands(cache, recordings, export, bundles, provider=driver.PROVIDER):
    """The two commands of one sbt session: import the cache, then build the bundles."""
    if provider not in driver.PROVIDERS:
        raise Refusal("unknown study provider")
    source, parts = (
        os.path.join(export, name) for name in ("source.csv", "parts.json")
    )
    importing = [cache, recordings]
    bundling = [source, parts, export, recordings]
    return [
        COMMANDS + "agentHarnessImport " + " ".join(map(sbt_string, importing)),
        COMMANDS
        + "agentStudyBundle "
        + " ".join(map(sbt_string, bundling))
        + f" {provider} {sbt_string(bundles)}",
    ]


def run_sbt(program, commands, log):
    """(sbt's exit status, the seconds it took). Everything it prints goes to `log`."""
    started = time.monotonic()
    with open(log, "wb") as handle:
        try:
            if isinstance(program, installed_runtime.Runtime):
                code = program.run(commands, handle, client.child_environment(os.environ))
                return code, time.monotonic() - started
            done = subprocess.run(
                [program, "-batch", *commands],
                env=client.child_environment(os.environ),
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=handle,
                stderr=subprocess.STDOUT,
            )
        except OSError as error:
            kind = type(error).__name__
            raise Failure(f"cannot start {program} ({kind})") from None
    return done.returncode, time.monotonic() - started


def write_table(bundles, export, table, said):
    """Write the table with bundle_table.py: (rows, unresolved rows, {problem: rows}).

    What the table command prints is kept out of this command's output: on a refusal it goes
    to the file `said`. The counts are read back from the table it wrote.
    """
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = bundle_table.main([bundles, table, "--export", export])
    if code not in (0, 1) or not os.path.isfile(table):
        with open(said, "w", encoding="utf-8") as handle:
            handle.write(out.getvalue())
        raise Failure(
            f"bundle_table.py wrote no table (exit {code}); what it said is in {said}"
        )
    try:
        rows = bundle_table.read_table(table)
    except bundle_table.TableError:
        raise Failure("the table that was written cannot be read back") from None
    problems = {}
    for row in rows:
        # A problem is `code` or `code: detail` (bundle_table's `problems` column).
        for code in sorted({problem.split(": ")[0] for problem in row["problems"]}):
            problems[code] = problems.get(code, 0) + 1
    unresolved = sum(1 for row in rows if row["status"] != "ok")
    return len(rows), unresolved, dict(sorted(problems.items()))


def chunk_notes(chunks, row, wanted):
    """The chunks of one session that `wanted` picks, as the driver's receipt names a chunk."""
    return [
        {"chunk": i, "lo": chunk["lo"], "hi": chunk["hi"], "attempts": tries}
        for i, (chunk, (tries, accepted)) in enumerate(zip(chunks, row))
        if wanted(tries, accepted)
    ]


def build(args, state):
    """Every step; returns the exit status of a run that completed."""
    pack, out = os.path.abspath(args.pack), os.path.abspath(args.out)
    stage = out + PARTIAL
    if any(ord(c) < 32 or ord(c) == 127 for c in pack + out):
        raise Refusal("a path holds a control character")
    if os.path.lexists(out):
        raise Refusal("OUT exists; a run is never written over another")
    if os.path.lexists(stage):
        raise Refusal(
            f"{stage} exists, left by a run that failed; remove it, or name another OUT"
        )
    if not os.path.isdir(os.path.dirname(out)):
        raise Refusal("the directory OUT is to be made in does not exist")
    export, cache = os.path.join(pack, "export"), os.path.join(pack, "cache")
    index, index_sha, sessions, attempts, suffix = read_export(export)
    source = read_source(export, index)
    provider = getattr(args, "provider", None) or driver.PROVIDER
    check_pack_provider(pack, provider)
    check_cache(cache, provider)
    program = sbt_program(args.sbt)
    model = index["model"]

    before = recorded_chunks(index, sessions, attempts, suffix, cache, provider)
    prompts = sum(len(row) for row in before)
    lacking = [sum(1 for found in row if found is None) for row in before]
    missing = sum(lacking)
    say(
        f"pack: sessions={len(sessions)} prompts={prompts} recorded={prompts - missing} "
        f"missing={missing} model={model}"
    )
    if not missing and not os.path.isdir(cache):
        # An export with no prompt asks for nothing, and the import refuses a missing cache.
        raise Refusal("the pack has no cache directory, and the import needs one")
    calls, after = 0, before
    if missing and args.offline:
        names = [name_of(entry) for (entry, _), n in zip(sessions, lacking) if n]
        raise Refusal(
            f"prompts with no recorded reply: {missing} of {prompts}, in {len(names)} of "
            f"{len(sessions)} sessions ({', '.join(names)}); run without --offline to ask "
            "for them"
        )
    if missing:
        calls = drive(export, cache, model, args.jobs, provider)
        check_cache(cache, provider)
        after = recorded_chunks(index, sessions, attempts, suffix, cache, provider)
        if any(found is None for row in after for found in row):
            raise Failure("the driver finished and a reply is still not recorded")

    os.mkdir(stage)
    state["stage"] = stage
    work = os.path.join(stage, "work")
    os.mkdir(work)
    recordings, bundles = os.path.join(work, "recordings"), os.path.join(stage, BUNDLES)
    log = os.path.join(stage, LOG)
    checkout = repository()
    backend = "JVM" if isinstance(program, installed_runtime.Runtime) else "sbt"
    say(f"{backend}: importing the cache and building bundles, sessions={len(sessions)}")
    say(f"{backend}: log {log}")
    status, seconds = run_sbt(
        program, sbt_commands(cache, recordings, export, bundles, provider), log
    )
    say(f"{backend}: exit {status} after {seconds:.1f} s")
    if status != 0:
        raise Failure(f"{backend} exited {status}; {log} says why")
    if not os.path.isdir(recordings):
        raise Failure(f"{backend} exited 0 and imported no recordings")
    names = [name_of(entry) + ".bundle.json" for entry, _ in sessions]
    absent = [n for n in names if not os.path.isfile(os.path.join(bundles, n))]
    if absent:
        raise Failure(
            f"{backend} exited 0 and wrote {len(names) - len(absent)} of {len(names)} bundles; "
            f"none for {', '.join(n[: -len('.bundle.json')] for n in absent)}"
        )

    table = os.path.join(stage, TABLE)
    rows, unresolved, problems = write_table(
        bundles, export, table, os.path.join(stage, "table.log")
    )
    say(f"table: rows={rows} unresolved={unresolved}")

    retried = [
        chunk_notes(c, r, lambda t, ok: t > 1) for (_, c), r in zip(sessions, after)
    ]
    failed = [
        chunk_notes(c, r, lambda t, ok: not ok) for (_, c), r in zip(sessions, after)
    ]
    receipt = {
        "schema": RECEIPT_SCHEMA,
        "offline": args.offline,
        "model": model,
        "provider": provider,
        "export": {
            "schema": index["schema"],
            "condition": index["condition"],
            "indexSha256": index_sha,
            "sourceSha256": source["source.csv"],
            "partsSha256": source["parts.json"],
        },
        "prompts": prompts,
        "recordedBefore": prompts - missing,
        "missingBefore": missing,
        "modelCalls": calls,
        "exchanges": sum(tries for row in after for tries, _ in row),
        "retriedChunks": sum(len(notes) for notes in retried),
        "failedChunks": sum(len(notes) for notes in failed),
        "sessions": [
            {
                "participant": entry["participant"],
                "session": entry["session"],
                "prompts": len(chunks),
                "missingBefore": lacked,
                "retried": again,
                "failed": lost,
                "bundle": {
                    "file": f"{BUNDLES}/{name}",
                    "sha256": file_sha(os.path.join(bundles, name)),
                },
            }
            for (entry, chunks), lacked, again, lost, name in zip(
                sessions, lacking, retried, failed, names
            )
        ],
        "table": {
            "file": TABLE,
            "sha256": file_sha(table),
            "rows": rows,
            "unresolvedRows": unresolved,
            "problems": problems,
        },
        "repository": checkout,
    }
    # The imported recordings are the cache again in another form; the pack keeps the cache.
    shutil.rmtree(work)
    if os.path.lexists(out):
        raise Failure("OUT appeared during the run")
    # The receipt is written last, so that only a run whose every step succeeded has one.
    with open(os.path.join(stage, RECEIPT), "w", encoding="utf-8") as handle:
        handle.write(json.dumps(receipt, indent=1) + "\n")
    os.rename(stage, out)
    state["stage"] = None

    if not getattr(args, "verifying", False):
        say(
            f"done: bundles={len(names)} rows={rows} calls={calls} "
            f"offline={'yes' if args.offline else 'no'} out={out}"
        )
    if receipt["failedChunks"]:
        where = "; ".join(
            f'{name_of(entry)} chunk {note["chunk"]}, units {note["lo"]}-{note["hi"]}'
            for (entry, _), notes in zip(sessions, failed)
            for note in notes
        )
        count = receipt["failedChunks"]
        warn(f"finding: chunks with no reply that parsed: {count} ({where})")
    if unresolved:
        codes = ", ".join(f"{code}={count}" for code, count in problems.items())
        warn(f"finding: unresolved table rows: {unresolved} of {rows} ({codes})")
    return FINDINGS if receipt["failedChunks"] or unresolved else COMPLETE


# The receipt's fields that differ between two runs of one pack (see the module's text), at
# the top and in each session, and what is printed rather than compared.
VARYING = ("offline", "recordedBefore", "missingBefore", "modelCalls", "repository")
VARYING_IN_SESSION = ("missingBefore",)
# The names a receipt difference may give: the receipt's own fields, at the top, in a session
# and of its checkout. Any other key is said as `unnamed`.
RECEIPT_FIELDS = frozenset(
    "schema offline model provider export prompts recordedBefore missingBefore modelCalls "
    "exchanges retriedChunks failedChunks sessions table repository".split()
)
SESSION_FIELDS = frozenset(
    "participant session prompts missingBefore retried failed bundle".split()
)
STATES = frozenset(
    "git git-unreadable commit-file commit-file-unreadable no-git".split()
)
SIDES = ("SAVED", "the regenerated run")


def read_saved(saved):
    """The saved run's receipt, or a refusal: SAVED must be an OUT a run completed."""
    if not os.path.isdir(saved):
        raise Refusal("SAVED is not a directory")
    receipt = os.path.join(saved, RECEIPT)
    try:
        with open(receipt, encoding="utf-8") as handle:
            doc = json.load(handle, parse_constant=refuse_constant)
    except OSError:
        raise Refusal(
            "SAVED holds no readable receipt.json: it is not a completed run"
        ) from None
    except (ValueError, RecursionError):
        raise Refusal("SAVED's receipt.json cannot be read as JSON") from None
    if not isinstance(doc, dict) or doc.get("schema") != RECEIPT_SCHEMA:
        raise Refusal(f"SAVED's receipt.json is not a {RECEIPT_SCHEMA} receipt")
    return doc


def check_pack_provider(pack, provider):
    """Never switch a pack created for the API back to the subscription on a miss."""
    path = os.path.join(pack, "pack-receipt.json")
    if os.path.lexists(path):
        try:
            with open(path, encoding="utf-8") as handle:
                doc = json.load(handle, object_pairs_hook=driver.messages_api.distinct)
        except (OSError, ValueError, RecursionError):
            raise Refusal("unreadable pack receipt") from None
        if not isinstance(doc, dict) or doc.get("provider", provider) != provider:
            raise Refusal("select the provider named in pack-receipt.json with --provider")


def check_pack_against(saved, pack, provider=driver.PROVIDER):
    """Refuse a pack that is not the one the saved receipt names, or that lacks a reply."""
    export, cache = os.path.join(pack, "export"), os.path.join(pack, "cache")
    index, index_sha, sessions, attempts, suffix = read_export(export)
    source = read_source(export, index)
    check_pack_provider(pack, provider)
    check_cache(cache, provider)
    recorded = saved.get("export") if isinstance(saved.get("export"), dict) else {}
    found = {
        "model": (saved.get("model"), index["model"]),
        "provider": (saved.get("provider"), provider),
        "export schema": (recorded.get("schema"), index["schema"]),
        "export condition": (recorded.get("condition"), index["condition"]),
        "index.json": (recorded.get("indexSha256"), index_sha),
        "source.csv": (recorded.get("sourceSha256"), source["source.csv"]),
        "parts.json": (recorded.get("partsSha256"), source["parts.json"]),
    }
    differ = [name for name, (was, now) in found.items() if not compare_bundles.same(was, now)]
    if differ:
        raise Refusal(
            "the pack is not the one SAVED's receipt names; these differ from the "
            f"receipt: {', '.join(differ)}"
        )
    walked = recorded_chunks(index, sessions, attempts, suffix, cache, provider)
    lacking = [
        name_of(entry) for (entry, _), row in zip(sessions, walked) if None in row
    ]
    if lacking:
        missing = sum(1 for row in walked for found in row if found is None)
        raise Refusal(
            f"prompts with no recorded reply: {missing}, in {len(lacking)} of "
            f"{len(sessions)} sessions ({', '.join(lacking)}); a saved run cannot be "
            "checked offline without them"
        )


def receipt_differences(saved, made):
    """Where two receipts differ, but for the fields two runs of one pack may differ in.

    Values are compared kind for kind (`compare_bundles.same`): `true` is not `1`, and a field
    one receipt lacks is not one that holds `null`.
    """
    same, absent = compare_bundles.same, compare_bundles.ABSENT
    found = []
    for key in sorted(set(saved) | set(made)):
        if key in VARYING or key == "sessions":
            continue
        if not same(saved.get(key, absent), made.get(key, absent)):
            name = compare_bundles.field_name(key, RECEIPT_FIELDS)
            found.append(
                compare_bundles.difference("-", f"receipt field {name} differs")
            )
    old, new = saved.get("sessions"), made.get("sessions")
    if not isinstance(old, list) or len(old) != len(new):
        found.append(
            compare_bundles.difference("-", "receipt sessions differ in number")
        )
        return found
    for was, now in zip(old, new):
        session = name_of(now)
        if not isinstance(was, dict):
            found.append(compare_bundles.difference(session, "receipt session differs"))
            continue
        keys = set(was) | set(now)
        fields = sorted(
            {
                compare_bundles.field_name(k, SESSION_FIELDS)
                for k in keys
                if k not in VARYING_IN_SESSION
                and not same(was.get(k, absent), now.get(k, absent))
            }
        )
        if fields:
            found.append(
                compare_bundles.difference(
                    session, "receipt session differs", None, fields
                )
            )
    return found


def commit_said(receipt):
    """The commit a receipt names, as it may be printed: hexadecimal digits, or its state."""
    checkout = receipt.get("repository")
    checkout = checkout if isinstance(checkout, dict) else {}
    commit, state = checkout.get("commit"), checkout.get("state")
    state = compare_bundles.field_name(state, STATES) if state is not None else "none"
    if isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40,64}", commit):
        dirty = " (dirty)" if checkout.get("dirty") else ""
        return f"{commit}{dirty}"
    return f"no commit ({state})"


def verify(args, state):
    """Make the run again offline in a temporary directory and compare it with SAVED."""
    saved, pack = os.path.abspath(args.verify), os.path.abspath(args.pack)
    if any(ord(c) < 32 or ord(c) == 127 for c in pack + saved):
        raise Refusal("a path holds a control character")
    receipt = read_saved(saved)
    if not os.path.isdir(os.path.join(saved, BUNDLES)):
        raise Refusal(f"SAVED holds no {BUNDLES} directory: it is not a completed run")
    if not os.path.isfile(os.path.join(saved, TABLE)):
        raise Refusal(f"SAVED holds no {TABLE}: it is not a completed run")
    provider = args.provider or receipt.get("provider")
    if provider not in driver.PROVIDERS:
        raise Refusal("the pack is not the one SAVED's receipt names; these differ from the receipt: provider")
    check_pack_against(receipt, pack, provider)
    sbt_program(args.sbt)
    scratch = tempfile.mkdtemp(prefix="run-study-verify-")
    keep = False
    try:
        out = os.path.join(scratch, "run")
        again = argparse.Namespace(
            pack=pack, out=out, offline=True, jobs=1, sbt=args.sbt, verifying=True,
            provider=provider,
        )
        try:
            build(again, state)
        except Refusal:
            raise
        except BaseException:
            # A failure part-way keeps what was built, as a run does, and says where it is.
            keep = state["stage"] is not None
            raise
        with open(os.path.join(out, RECEIPT), encoding="utf-8") as handle:
            made = json.load(handle)
        # SAVED's bundles and table, named here: neither is ever left out of the comparison.
        found = compare_bundles.compare_runs(saved, out)
        found += receipt_differences(receipt, made)
        say(f"verify: SAVED was made at {commit_said(receipt)}")
        say(f"verify: this run was made at {commit_said(made)}")
        for entry in found:
            warn(f"difference: {compare_bundles.describe(entry, SIDES)}")
        if found:
            warn(f"verify: SAVED is not reproduced: {len(found)} differences")
            return FINDINGS
        say(
            f"verify: SAVED is reproduced: bundles={len(made['sessions'])} identical, "
            f"table identical, rows={made['table']['rows']}"
        )
        return COMPLETE
    finally:
        if not keep:
            shutil.rmtree(scratch)


def arguments(argv):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "pack", metavar="PACK", help="the data pack: PACK/export and PACK/cache"
    )
    parser.add_argument(
        "out",
        metavar="OUT",
        nargs="?",
        help="the directory to make; refused if it exists",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="make no model call: refuse if a reply is not recorded",
    )
    parser.add_argument(
        "--jobs", type=int, default=None, help="prompts asked at once (default 4)"
    )
    parser.add_argument(
        "--sbt", metavar="CMD", help="the executable to run in place of sbt"
    )
    parser.add_argument(
        "--verify",
        metavar="SAVED",
        help="make the run SAVED holds again, offline, and compare it byte for byte",
    )
    parser.add_argument("--provider", choices=driver.PROVIDERS,
                        help="select the billed API explicitly or use the default subscription")
    args = parser.parse_args(argv)
    if args.jobs is not None and args.jobs <= 0:
        parser.error("--jobs must be positive")
    if (args.out is None) == (args.verify is None):
        parser.error("name either OUT or --verify SAVED")
    if args.verify is not None and args.offline:
        parser.error("--verify is always offline; --offline is not needed")
    if args.verify is not None and args.jobs is not None:
        parser.error("--verify asks for nothing; --jobs does not apply")
    if args.jobs is None:
        args.jobs = 4
    return args


def main(argv=None):
    args = arguments(argv)
    state = {"stage": None}

    def left():
        """What a failure after the build began leaves, said so that it is not mistaken."""
        if state["stage"] is None:
            return ""
        return f"; OUT was not written, and what was built is in {state['stage']}"

    try:
        return verify(args, state) if args.verify is not None else build(args, state)
    except Refusal as refusal:
        warn(f"refused: {refusal}")
        return REFUSED
    except Failure as failure:
        warn(f"failed: {failure}{left()}")
    except KeyboardInterrupt:
        warn(f"failed: interrupted{left()}")
    except Exception as error:
        # An error's message could quote what it failed on, so only its kind and place are said.
        frame = traceback.extract_tb(error.__traceback__)[-1]
        place = f"{os.path.basename(frame.filename)}:{frame.lineno}"
        warn(f"failed: an unexpected {type(error).__name__} at {place}{left()}")
    return FAILED


if __name__ == "__main__":
    sys.exit(main())
