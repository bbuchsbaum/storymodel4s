# Prepare Friends development inputs

The [adapter](../../tools/agentmapping/friends_study.py) reads the two admitted workbooks in
[private storage](../data/friends/README.md). It produces the same timed CSV, parts descriptor
and ordinary transcript manifest as [other studies](ordinary-transcripts.md). It also writes
the annotation, labels and manifest for the existing DL2 cast reader. There is no Friends
bundle format.

Run in a standalone checkout at the recorded revision. Set `DATA` to the absolute path of the
local ignored `data` directory containing the pinned workbooks. Use a new output directory.
The default takes the first development sheet in lexical order. To prepare a different
development sheet locally, supply `--participant SHEET` to the adapter. There is no switch
for a final opening.

```sh
umask 077
DATA="${DATA:-$PWD/data}"
OUT="$DATA/friends-delivery/my-run"
python3 -B tools/agentmapping/friends_study.py --data "$DATA" "$OUT/inputs"
I="$OUT/inputs"
MAIN='pipeline/runMain storymodel4s.pipeline.agentmapping.'
sbt "${MAIN}agentStudyPrepare $I/source.csv $I/parts.json $I/manifest.json $OUT/scene" \
    "pipeline/runMain storymodel4s.pipeline.SourceCastCli build $I/inputs.json $OUT/cast.json"
```

Preparation makes no provider calls. The [guard](../../tools/recall-study/friends_guard.py)
checks the exact requested sheet before either workbook is accessed. Whole-file digest checks
cover the entire archives. The reader decodes the XLSX shared string table and selects only
the authorized participant worksheet. No other recall worksheet is opened. The split and
source manifest must match the checkout. Do not commit the exports, logs or replies.

To replay an existing scene recording for exactly these prompts, set `RECORDINGS` to the
private imported recording directory and run the ordinary bundle command.

```sh
S="$OUT/scene"
sbt "${MAIN}agentStudyBundle $S/source.csv $S/parts.json $S $RECORDINGS claude-code-cli $OUT/bundles"
python3 tools/agentmapping/read_bundle.py "$OUT"/bundles/*.bundle.json
```

## What the numbers identify

The 52 events of `FriendsNarrComb` cover one edited clip in 30 scenes. `Time` gives the
onsets. The next onset ends each event and the sentinel closes the last at second 2515.
`TimeOrig` resets at the broadcast episode boundary. The 56-event sheet ends at 2519 and
does not supply the clip duration.

The [crosswalk](../plans/2026-09-17-friends-hill-climb-and-normalization.md#3-the-event-scale-crosswalk-solved-and-it-must-become-a-contract)
takes the unique nearest start within five seconds. It checks the independent edit list,
episode, scene and equal signed discrepancy on both clocks. It requires every canonical
event exactly once, in order. It never redirects a missing event to a neighbour.

| Raw event on FriendsMoreEMs | Canonical event on FriendsNarrComb |
|---|---|
| 1–18 | 1–18 |
| 19, 37, 39, 48 | Unmapped |
| 20–36 | 19–35 |
| 38 | 36 |
| 40–47 | 37–44 |
| 49–56 | 45–52 |

Starts agree exactly for 49 pairs. The three remaining pairs are 146 to 147, 763 to 766,
and 2005 to 2007 seconds. Any new discrepancy stops preparation. These links refer to the
storyboard alone. No participant's event codes enter the mapping.

## How to trace a row

- In `inputs/evidence.json`, the two event arrays give the physical Excel rows, clocks and
  scene numbers. The canonical ordinal joins `source.csv` and `annotation.tsv`. Both use
  trimmed `Explanation`. The cast cells come from nonempty `Character1` through `Character7`
  in that order. `nameCells` gives one attesting event and slot for each of 12 personal names
  on this workbook digest. Eight other labels stay local to their rows. The adapter makes
  no speaker or dialogue claims.
- The transcript uses only `Transcript` and `SecondsOfRecall`. Each exact repetition on
  consecutive physical rows and consecutive seconds contributes one copy. Changed labels
  never split a run. Blanks, gaps and revisits preserve separate occurrences. A single
  space joins runs. `runs` gives inclusive physical rows and original second labels,
  and half-open UTF-16 offsets in the **raw** reconstructed transcript. Raw time strings
  and scoring fields remain addressable in the pinned workbook. The run spans do not time
  individual words and provide no scan alignment.
- The ordinary Scala segmenter determines the recall units. Their canonical offsets in the
  bundle are distinct from those raw run offsets. Never join by matching quoted phrases,
  unit number or recall order to an event number.

See the [development evidence](../refactor/evidence/friends-adapter-20261220/README.md).
