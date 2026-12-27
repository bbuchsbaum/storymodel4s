# Preview quickstart: from install to a verified result

This guide takes you from a fresh clone to a table of mapped recall units and a check that the
table reproduces. First on a small invented study that ships with the repository, offline, with
no model call. For a prepared study, choose a subscription or the [API-key
transport](messages-api.md). For the prebuilt ZIP, start with the
[installation guide](install-preview.md). The source instructions below use sbt.

> This is pre-release development software. APIs, semantics, and package boundaries may change.
> No stable support or binary-compatibility promise should be inferred unless the package
> explicitly states one.

The example under [`examples/agent-study/`](../../examples/agent-study/) is synthetic: an
invented six-row story about a ferry and a crate of pears, and three invented retellings of it
by participants `demo01`, `demo02` and `demo03`. Its recorded replies are hand-written stubs, not
model output. Its [`ADMISSION.txt`](../../examples/agent-study/ADMISSION.txt) records where every
file came from. A result on it shows that the software runs, not that a mapping is accurate.

For an experimental reader that separates the opening from the main referent and compares
competing scenes, see [Try the same mapper on an annotated film or collection](cross-film-mapping.md).

The [owner walkthrough](owner-preview.md) uses the private Sherlock and FilmFestival packs
for the fresh-checkout usability test.

## Install

- **A JDK**, 17 or newer. Hosted CI uses JDK 17 and 21. Every run needs it, because sbt runs
  the Scala commands. The repository's `.jvmopts` gives sbt `-Xmx6g`, so leave it that much
  memory.
- **sbt**, any launcher. It reads `project/build.properties` and fetches sbt 1.12.14 itself.
- **Python 3**, 3.10 or newer. The tools use the standard library only.
- **git**, to clone.
- **The Claude Code client, `claude`, logged in to a subscription**, only for live
  subscription runs. The API route uses an environment key. Offline runs need neither.

Check them:

```sh
java -version
sbt --script-version
python3 --version
claude --version    # subscription runs only
```

Clone the repository and work from its root:

```sh
git clone https://github.com/bbuchsbaum/storymodel4s.git
cd storymodel4s
```

Use a normal clone. sbt cannot load this build in a linked git worktree, and `run_study.py`
refuses to start there.

The first sbt start in a clone needs the network: it downloads the build's dependencies and
clones the pinned `grakern` revision (see the README, "Build and verify"). It then compiles the
library, which takes minutes, not seconds. After that a run needs no network.

## The offline path, on the example

Every command below runs from the repository root and writes only under a new temporary
directory, `$work`. Run them in one shell, in order, so that `$work` is still set.

### 1. Make a data pack

```sh quickstart
work="$(mktemp -d)"
python3 tools/preview/make_pack.py \
  examples/agent-study/export examples/agent-study/cache "$work/pack"
```

`make_pack.py` copies the study export and the recorded replies its prompts need into one
directory, checks it as the run will, and prints its counts:

```text
pack: sessions=3 excluded=0 prompts=8 unrecorded=0 records=8
```

### 2. Run it offline

```sh quickstart
python3 tools/preview/run_study.py "$work/pack" "$work/run" --offline
```

`--offline` makes no model call: it refuses to start if any reply is not recorded. The command
starts sbt once, imports the recorded replies, builds one bundle per participant-session and
writes the table. It ends with:

```text
table: rows=14 unresolved=0
done: bundles=3 rows=14 calls=0 offline=yes out=...
```

### 3. Read the table

```sh quickstart
cut -f 1,3,8,10,11,16,17 "$work/run/units.tsv"
```

This shows, for each recall unit, the participant, the unit number, its text, and the scene the
reply assigned it as narrative and as referent, with the scenes' labels. `demo02` unit 4 ("I
don't remember how it started.") and `demo03` unit 5 have no scene: the stub reply answered
null for both, which the table shows as an empty cell, not a failure.

`units.tsv` has one header line and one line per recall unit, tab-separated. Its columns are
described at the top of
[`tools/agentmapping/bundle_table.py`](../../tools/agentmapping/bundle_table.py). To read one
bundle unit by unit:

```sh quickstart
python3 tools/agentmapping/read_bundle.py "$work/run/bundles/demo02_recall.bundle.json" --unit 4
```

### 4. Verify it

```sh quickstart
python3 tools/preview/run_study.py "$work/pack" --verify "$work/run"
```

`--verify` makes the run again from the pack, offline, in a new temporary directory, and
compares every bundle and the table with the saved run byte for byte. It exits 0 and ends with:

```text
verify: SAVED is reproduced: bundles=3 identical, table identical, rows=14
```

A changed reply in the pack changes a bundle, and verify then exits 1 and names each difference
by session, unit and field, without quoting any text.

## What each output is

- `$work/pack/export/`: the study export, that is `index.json`, one session file per
  participant-session, `source.csv` and `parts.json`.
- `$work/pack/cache/`: the recorded replies the export's prompts need, one JSON file per
  exchange.
- `$work/pack/pack-receipt.json`: what the pack was made from and what it holds, as counts and
  checksums, with no text.
- `$work/run/bundles/`: one bundle per participant-session, `PARTICIPANT_SESSION.bundle.json`.
- `$work/run/units.tsv`: one row per recall unit of every session.
- `$work/run/receipt.json`: whether the run was offline, the model, the export's checksums, the
  model calls made, each bundle's and the table's SHA-256, and the commit.
- `$work/run/sbt.log`: everything sbt printed. It holds paths, so read it before sharing it.

The pack, the bundles and the table hold study text. For your own study, keep them outside the
repository.

## The live path, on your own study

This path makes model calls through the `claude` client on your subscription. It needs the
client installed and logged in.

Choose a private directory for the study's files, outside the repository, and set `study` to
its absolute path, with no spaces in it. For example:

```sh
study="$HOME/studies/my-study"
mkdir -p "$study"
```

1. Prepare the export into `$study/export` (it must not exist yet) from your transcripts, timed
   source and parts file with `agentStudyPrepare`, as
   [Prepare ordinary recall transcripts](ordinary-transcripts.md) describes. From the repository
   root:

   ```sh
   prepare=storymodel4s.pipeline.agentmapping.agentStudyPrepare
   sbt "pipeline/runMain $prepare SOURCE.csv PARTS.json MANIFEST.json $study/export"
   ```

   Replace `SOURCE.csv`, `PARTS.json` and `MANIFEST.json` with your files' absolute paths. The
   manifest's `model` is the model every call asks for. Name it as the client reports it: a
   reply is recorded only when the client reports exactly that model, and the first call is made
   alone, so a mismatch costs one call.
2. Make a pack with an empty reply directory. Prompts without a recording are counted, not
   refused:

   ```sh
   mkdir "$study/cache"
   python3 tools/preview/make_pack.py "$study/export" "$study/cache" "$study/pack"
   ```

3. Run without `--offline`. Every prompt that has no recorded reply is sent to `claude -p`, and
   each reply is recorded in `$study/pack/cache` as it arrives:

   ```sh
   python3 tools/preview/run_study.py "$study/pack" "$study/run"
   ```

4. Verify the saved run, offline:

   ```sh
   python3 tools/preview/run_study.py "$study/pack" --verify "$study/run"
   ```

The command refuses to start while `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`,
`CLAUDE_CODE_USE_BEDROCK` or `CLAUDE_CODE_USE_VERTEX` is set, because calls would then not use
the subscription, and it removes `ANTHROPIC_API_KEY` from the client's environment. A run that
stops part-way keeps the replies already recorded; the next run asks only for the rest.

The offline run has also been rehearsed on recorded development sessions. The live paths
through this command have been checked with simulated clients. See the [API-key
guide](messages-api.md) for the separate billing and recovery rules on that route.

### Cost and run time

- **Calls.** One call per chunk of `chunkSize` units, per session. A reply that does not parse is
  asked for again, up to the export's `attempts` (3 in an export `agentStudyPrepare` writes).
  Inside each of those, the client is started up to three times: after a call that reports an
  error or exits nonzero it waits 10, 20 and then 30 seconds, the wait after the last failure
  included, and a reply that is not JSON is tried again with no wait. `--jobs N` sets how many
  chunks are asked at once (default 4).
- **Size of a call.** Every prompt holds the whole source dictionary and the whole transcript, so
  a study's tokens grow with the number of chunks times the size of the source and transcript. A
  larger `chunkSize` means fewer calls.
- **Cost.** On a subscription plan the calls draw on the plan's usage allowance; there is no
  per-call bill, and any dollar figure the client reports is notional. Each recorded reply holds
  its token counts (`usage`) and its duration (`seconds`), so a finished run's cache says what it
  took. This guide gives no cost figure for a live run because none has been measured through
  this command.
- **Run time, offline.** Measured on the example on one machine (macOS, Apple silicon, JDK 25),
  with the library already compiled: `make_pack.py` under a second, `run_study.py --offline`
  about 12 s, `--verify` about 13 s, almost all of it sbt. In a fresh copy of the repository,
  where the first sbt start also compiles the library, the four marked commands together took
  66 s (`tools/test_preview_quickstart.py`), with the build's dependencies already downloaded
  on that machine. Downloading them the first time adds what your network takes.
- **Run time, live.** Not measured through this command. Each call may take up to the client
  timeout of 30 minutes before it counts as failed.

## Exit status

- `make_pack.py`: 0 the pack was made; 2 refused, nothing written; 3 failed part-way, nothing
  left.
- `run_study.py`: 0 complete; 1 complete, with a chunk that had no reply that parsed or an
  unresolved table row (a `finding:` line says which); 2 refused, nothing started and nothing
  written; 3 failed part-way, OUT not written.
- `run_study.py --verify`: 0 reproduced; 1 a difference; 2 refused; 3 failed part-way.

## Troubleshooting

Each message below is printed by the tools themselves.

- `refused: this checkout is a linked git worktree ...`

  Run from a normal clone or a `git archive` export.

- `refused: cannot find the executable sbt`

  Install sbt and put it on `PATH`.

- `failed: sbt exited N; .../sbt.log says why`

  Read `sbt.log` in the `OUT.partial` directory the message names. A first start without
  network cannot fetch the build's dependencies.

- `refused: OUT exists; a run is never written over another`

  Name a new OUT. A pack is likewise never written over (`refused: PACK exists ...`).

- `refused: ....partial exists, left by a run that failed; remove it, or name another OUT`

  Remove that directory after reading its `sbt.log`, or name another OUT.

- `refused: prompts with no recorded reply: N of M, ...; run without --offline to ask for them`

  The pack lacks replies. Run without `--offline` (live), or use a pack whose replies are all
  recorded.

- `driver: refused: ANTHROPIC_BASE_URL is set; calls must use the subscription`, then
  `refused: the driver refused to start; no call was made`

  Unset the variable it names.

- `driver: failed: cannot run the client or write the cache (...)` or
  `driver: failed: cannot read the CLI version`, then `failed: the driver stopped (exit 1); ...`

  `claude` is not on `PATH` or does not run; install it and log in.

- `driver: failed: the CLI reported models [...], not MODEL`

  The export's model is not what the client answers as. Prepare the export again with the model
  named as the client reports it.

- `finding: chunks with no reply that parsed: ...` (exit 1)

  The run is complete; those units are `unparsable-chunk` in the bundle and the table.

- `finding: unresolved table rows: ...` (exit 1)

  The run is complete; the `problems` column says what could not be resolved.

- `refused: the pack is not the one SAVED's receipt names; ...`

  Verify with the pack the saved run was made from.

- `verify: SAVED is not reproduced: N differences` (exit 1)

  Each `difference:` line above it names a session, unit and field.

## For maintainers

The fenced blocks marked `sh quickstart` above are run verbatim, in order, in one shell, by
[`tools/test_preview_quickstart.py`](../../tools/test_preview_quickstart.py). Run
`python3 tools/test_preview_quickstart.py` before changing them; it needs a JDK and sbt, and the
tracked files must match HEAD. Only that command is a passing gate: it exits 1 if any test is
skipped. `python3 -m unittest tools/test_preview_quickstart.py` skips the run with sbt unless
`STORYMODEL4S_QUICKSTART=1` is set, and a unittest run counts only when it reports `skipped=0`.
