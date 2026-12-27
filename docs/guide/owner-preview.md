# Owner walkthrough for Sherlock and FilmFestival

Run this test from the written instructions alone. It covers every scene assignment in one
recorded development session per study. Only the owner records the usability result. The
[public example](preview-quickstart.md) works without private data.

## Start in a fresh clone

Use a terminal on the Mac with the private packs. You need Git, Python 3.10 or newer, a JDK
17 or newer and sbt on your path. Allow 6 GB of memory and several GB of free disk. The first
build may download dependencies. Replay uses recorded replies and never asks a model. You
need no provider login or key. Keep the results, including logs and HTML, private.

Use a single terminal for the steps below. The first line points to the existing ignored
`data` directory. Adjust only that line if the directory moved. Leave the inputs there.
The two `scene` directories under `detail-delivery/20261220/studies` must still hold the
original single-session packs.

```sh
DATA="$HOME/code/scala/storymodel4s/data"
umask 077
test -d "$DATA/detail-delivery/20261220/studies/sherlock/scene" &&
  test -d "$DATA/detail-delivery/20261220/studies/filmfestival/scene" &&
  echo "Both private inputs located"
java -version
sbt --script-version
python3 --version
```

If a check fails, stop and record which one failed. Otherwise make a new clone of
`main` next to the current project. The clone contains no private inputs.

```sh
mkdir -p "$HOME/code/scala/storymodel4s-worktrees"
CHECKOUT=$(mktemp -d "$HOME/code/scala/storymodel4s-worktrees/$(date +%Y%m%d)-owner-XXXXXX")
git clone --branch main --single-branch https://github.com/bbuchsbaum/storymodel4s.git "$CHECKOUT" &&
  cd "$CHECKOUT" && git rev-parse HEAD
OUT=$(mktemp -d "$DATA/owner-preview-XXXXXX")
echo "$OUT"
```

Keep the printed commit and output path. Stop if the clone failed. Do not use a linked Git
worktree for this test.

## Run each study once

Each command builds the saved analysis with `run_study.py --offline`, rebuilds it in a separate
directory with `--verify`, compares the bundles, table and stable receipt fields, and writes a
local inspection page. The first build can be quiet for several minutes.

```sh
python3 -B tools/preview/owner_preview.py sherlock "$OUT/sherlock" --data "$DATA"
python3 -B tools/preview/owner_preview.py filmfestival "$OUT/filmfestival" --data "$DATA"
```

Both commands should exit successfully and print these counts.

```text
verified sherlock rows=173 unresolved=0 failedChunks=0 modelCalls=0
verified filmfestival rows=325 unresolved=0 failedChunks=0 modelCalls=0
```

A refusal means the run did not pass. Keep the message. An existing output needs a new
`OUT` from the setup step. A missing, changed or redirected pack needs the original inputs.
Do not widen the selection or fetch new replies to fill a gap. If a build or verification
fails, look for a new `sherlock-diagnostics-*` or `filmfestival-diagnostics-*` directory in
`$OUT`. The runner and any build logs there can contain private text. Keep them local.

## Inspect all assignments

```sh
open "$OUT/sherlock/assignments.html"
open "$OUT/filmfestival/assignments.html"
```

Read both pages from the first unit to the last. Sherlock uses 0–172. FilmFestival uses
1–325. Compare the recall with both decisions on each row. Narrative tracks the scene the
person is telling. Referent tracks what the words refer to, which can be a different scene.
A film alone is a coarser choice. A deliberate `none` assigns no source. The last column
shows whether the reply was processed and the table row resolved. A row can say
`answered · ok` and still have a questionable interpretation.

Each study directory contains `units.tsv`, `bundles/`, `receipt.json`, `sbt.log` and
`assignments.html`. The bundle and table are the saved analysis. The HTML is a reading aid.
To check a saved result again later, from this clone with the same `DATA` and `OUT`, run

```sh
for study in sherlock filmfestival; do
  python3 -B tools/preview/run_study.py "$DATA/detail-delivery/20261220/studies/$study/scene" \
    --verify "$OUT/$study"
done
```

## Record the outcome

Report the commit, whether each command reproduced its analysis and whether you could
inspect every assignment from this guide alone. Record the first missing step or confusing
instruction for any failure. An undocumented step counts as a usability failure. Give unit
numbers for any examples that need attention. Keep participant text out of the report.
This test does not measure mapping accuracy.
