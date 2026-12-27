# Install the StoryModel4s study preview

This local candidate runs on macOS or Linux with Java 17 or newer, Python 3.10 or newer,
`unzip` and `shasum`. The ZIP includes the Scala runtime and library notices, the study
tools and a scripted ferry example. The examples require no sbt, model client, credentials
or private data. You can run them without a network connection.

## Unpack and check

Put the ZIP and matching `.zip.sha256` file in a directory by themselves. Open a terminal
there. Compare the checksum with the one supplied by the builder. Use a new installation
directory. Stop on any error.

```sh
java -version
python3 --version
set -- storymodel4s-preview-*.zip
test "$#" -eq 1 && shasum -a 256 -c "$1.sha256" &&
  unzip -q "$1" && cd "${1%.zip}" &&
  python3 -B tools/preview/installed_runtime.py
```

Expect `OK`, followed by a verified source revision and file count. The revision is also
in `COMMIT`. The internal manifest detects missing and changed files. Get the outer checksum
through a trusted channel before running any downloaded code. Do not use a colon in the
installation path.

## Run the example in this directory

Keep the terminal open. These commands use one new working directory for both exercises.

```sh
umask 077
work="$(mktemp -d)"
python3 -B tools/preview/make_pack.py examples/agent-study/export examples/agent-study/cache "$work/pack"
python3 -B tools/preview/run_study.py "$work/pack" "$work/run" --offline
python3 -B tools/preview/run_study.py "$work/pack" --verify "$work/run"
```

Expect three identical bundles, 14 rows, no unresolved rows and no model calls. Open
`$work/run/units.tsv` to inspect each recall unit and its source assignments.

```sh
python3 -B tools/agentmapping/replay_detail_views.py ferry "$work/views" --data "$work"
python3 -B tools/agentmapping/check_detail_fixture.py "$work/views/tables"
```

The three sessions contain 17 details and 18 correspondence rows. The independent reader
checks the saved accounts and derives the three tables again. Inspect `recall.jsonl`,
`correspondence.jsonl` and `source.jsonl` in `$work/views/tables`. The [guide to the
views](https://github.com/bbuchsbaum/storymodel4s/blob/main/docs/guide/detail-views.md)
explains what each table measures. These scripted answers check the software. They give no evidence about accuracy.

## Prepare your own study

Use the [transcript format](https://github.com/bbuchsbaum/storymodel4s/blob/main/docs/guide/ordinary-transcripts.md).
Choose an unused private output location and supply your source table, parts and manifest.
This preparation step makes no model call.

```sh
sh runtime/bin/storymodel4s agentStudyPrepare SOURCE.csv PARTS.json MANIFEST.json EXPORT
```

The [API-key guide](https://github.com/bbuchsbaum/storymodel4s/blob/main/docs/guide/messages-api.md)
covers the billed transport, the exact model ID, provider selection and offline replay.
The [subscription guide](https://github.com/bbuchsbaum/storymodel4s/blob/main/docs/guide/preview-quickstart.md)
describes the default client. Never send participant text without authorization. The ZIP
does not supply or authorize any data or account.

## Reproduce the private demonstrations

Sherlock, FilmFestival and Friends require separate, authorized recordings and a matching
clean Git checkout. The committed split and timing checks stay in that checkout. No cohort
file, workbook or private recording is distributed in the ZIP. The installation can supply
the Java runtime class path for all three. From the unpacked directory, use the same terminal
and set `DATA` to the private directory named `data`.

```sh
export STORYMODEL4S_PREVIEW_HOME="$PWD"
revision=$(cat COMMIT)
(
  set -eu
  test -d "$DATA"
  clones="$HOME/code/scala/storymodel4s-worktrees"
  mkdir -p "$clones"
  checkout="$(mktemp -d "$clones/$(date +%Y%m%d)-preview-XXXXXX")"
  git clone https://github.com/bbuchsbaum/storymodel4s.git "$checkout"
  cd "$checkout"
  git switch --detach "$revision"
  OUT="$(mktemp -d "$DATA/preview-XXXXXX")"
  for study in sherlock filmfestival friends; do
    python3 -B tools/agentmapping/replay_detail_views.py "$study" "$OUT/$study" --data "$DATA"
  done
  printf 'Results in %s\n' "$OUT"
)
unset STORYMODEL4S_PREVIEW_HOME
```

Use the [three-study guide](https://github.com/bbuchsbaum/storymodel4s/blob/main/docs/guide/detail-views.md#replay-one-session-from-each-study)
for the exact private inputs and the limits of each analysis. Each command verifies one
previously selected development session. The owner's separate [usability
test](https://github.com/bbuchsbaum/storymodel4s/blob/main/docs/guide/owner-preview.md) starts
in a fresh source checkout with its written instructions.
