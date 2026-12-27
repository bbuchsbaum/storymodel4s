# From a recorded recall to a detail account

The account joins a checked scene study, its recall details, the cast and annotation rows of
one film, and the evidence for each proposed binding. The [decision](../adr/0030-detail-account-and-derived-analysis.md)
defines what the evidence permits. No step below invokes a model.

For the complete offline demonstration, including source coverage and an independent
recalculation of the three tables, use the [detail views guide](detail-views.md).

## Replay the synthetic example

Use a standalone clone and run from its root. Use a fresh output path without spaces. The
script takes the source and the three sets of unit strings from the
[admitted study](../../examples/agent-study/ADMISSION.txt). It creates a new pre-segmented
study. Its offsets refer to that study's canonical text. The original transcript segmentation
and recordings are untouched. Both the scene and detail replies here are scripted.

```sh
umask 077
OUT="$PWD/data/ferry-detail"
mkdir -p "$OUT"
SRC="$OUT/scene"
MAIN="pipeline/runMain storymodel4s.pipeline.agentmapping."
MODEL=stub-model-no-calls
python3 tools/agentmapping/detail_fixture.py prepare "$OUT"
sbt -batch \
  "${MAIN}agentDetailStudyExport $SRC $MODEL 10 $OUT/detail-export" \
  "${MAIN}agentHarnessImport $OUT/scene-cache $OUT/recordings"
python3 tools/agentmapping/detail_fixture.py detail "$OUT"
INPUTS="$SRC/source.csv $SRC/parts.json $SRC $OUT/recordings claude-code-cli $OUT/detail-export $OUT/inputs.json - $MODEL"
sbt -batch \
  "${MAIN}agentHarnessImport $OUT/detail-cache $OUT/recordings" \
  "${MAIN}agentDetailBinding export $INPUTS $OUT/binding-export"
python3 tools/agentmapping/detail_fixture.py binding "$OUT"
sbt -batch \
  "${MAIN}agentHarnessImport $OUT/binding-cache $OUT/recordings" \
  "${MAIN}agentDetailBinding replay $INPUTS $OUT/accounts" \
  "${MAIN}agentDetailBinding verify $INPUTS $OUT/accounts"
python3 tools/agentmapping/detail_account.py "$OUT/accounts"
```

The expected three files have 7, 4 and 6 atoms. The first has eight hypotheses because
one detail has two alternative meanings. The second has a pending assessment and a joint
reference. The third retains a judgement of reviewer error and an unavailable assessment.
[The receipt](../refactor/evidence/dl3-binding-20261220/README.md) gives the hashes and controls.

## Use a recorded study

Both supplied units and [ordinary transcripts](ordinary-transcripts.md#extract-details-without-changing-offsets)
can provide the scene study. Keep the full scene export, including source and parts.
The inventory uses the scene study's own coordinates. A v2 transcript must retain its raw
identity and segmentation. Joining the units with newlines would give a different study.
The [Friends input guide](friends-study.md) shows the workbook adapter.

`agentDetailBinding` takes a mode followed by the paths to the study CSV, its parts, the scene
export, the combined recordings, the provider name, the detail export and the DL2 inputs
manifest. Its last three arguments are the film ordinal (`-` for a single-film study), binding
model alias and output directory. Use absolute paths. The JVM command runs from the pipeline
module. Keep every export, cache, recording and account under ignored `data/`. The files
contain text and participant identifiers. The example uses an invented model alias that
must never be passed to a live driver.

- `export` reconstructs the original DL1 inventory and the DL2 record. A changed input hash,
  action, row count, part assignment or time refuses the join. Action matching trims ASCII
  spaces and control characters at the cell edges. It preserves nonbreaking spaces. The
  source times must match exactly on each part's clock.
- `replay` regenerates each prompt and reads its exact exchange. A missing recording stops
  the run before publication. With a recorded but unreadable answer, every affected atom has
  a failed reference and a refused assessment. A malformed member refuses its atom, leaving
  other answers intact. The script `run_export.py` reports chunk framing only. The binder
  makes each admission decision.
- `verify` rebuilds against the pinned inputs and compares every byte and filename. Use it
  before analysis. The independent Python reader checks the nested study and packet hashes,
  eligible universe, row identities, search bounds, citations and assessment grammar.
  It cannot establish agreement with the original recordings on its own.

### Reading the evidence

Each `*.account.json` preserves the checked `study` object and its serialized hash, including
all omitted and partial units. The `packet` holds the complete DL2 record. Its `rows` pair each
study ordinal with a source-row identifier, eligibility and evidence availability. Their
one-based positions are the local annotation row numbers. Cast tags cite their participant or
speaker cells. A role label supplies no identity. An actor on a binding must match a cited
row in that role or remain unresolved. For a detail with no applicable actor, `none` is explicit.

The policy `referent-scene-or-small-film/v1` shows only eligible, available rows of the existing
referent scene. If there is no scene, the policy shows the whole selected film only when it
has at most 120 available target rows. Otherwise it shows no rows. The driver never sees
another film's rows as candidates. In a collection, an atom without the selected referent film
stays in the account as not attempted. A hash of the original study binds its session without
putting a participant name in the question. The protocol groups up to 12 details, makes one
attempt and requires a plain JSON object with ordered answers. Each answer can cite only its
own allowed rows, even if another question in that group shows additional rows.

A binding lists one or more `members`. Multiple members are competing hypotheses. Separate
rows within a joint member are all required. A broad member refers to the interval as a
whole. Each member has its own grade and reason. A failed search, an unresolved outcome,
external commentary and a grade of unverifiable answer different questions. This packet
supports observations about annotated actions including the act of speaking. It cannot
establish the truth of a reported claim or prove that something never happened.
The grades are recorded proposals that passed the deterministic checks. Establishing their
accuracy requires independent human coding.

## Select instructions for a new binding experiment

The original commands above still use the exact instructions for the frozen three-study
demonstration. Keep these commands for its recorded replies. To prepare a **new** experiment,
insert `--recipe detail-binding-prompt/v2` immediately after `agentDetailBinding` in every
command for that experiment. For example, after the inventory step above, use a new export
directory.

```sh
sbt -batch "${MAIN}agentDetailBinding --recipe detail-binding-prompt/v2 export $INPUTS $OUT/new-binding-export"
```

The flag also applies to `replay`, `verify`, `bundle` and `onsets`. Export alone makes no model
calls. Replaying it needs new recordings under the new system prompt. Do not relabel old
answers. The [synthetic rehearsal](../refactor/evidence/detail-binding-prompt-20261227/README.md)
exercises this path without any model.

The reply grammar remains `detail-binding/v1`. The new instructions enumerate the exact
context tokens and the row rules for each destination. An observed act of speaking is one
claim. What the speaker asserts is another. With evidence only of the report, the example
leaves its content unresolved in the Speech context. The resolver still checks every
citation and refuses an invalid answer on its own atom. A model can still misinterpret
the claim. The recorded prompt name and system digest distinguish the two experiments.
