# From recorded detail accounts to analysis tables

A reference to an episode can cover many annotation rows. It does not establish separate
recall of every row. This walkthrough shows how to inspect that distinction in one small
example, then reproduce the same analysis on two development sessions.

## Run the public example

Use a standalone checkout with the [preview prerequisites](preview-quickstart.md) installed.
Run from the repository root. Choose a new destination under the ignored data directory.
The example prepares the [admitted ferry study](../../examples/agent-study/ADMISSION.txt),
writes scripted replies and replays them. It needs no credentials.

```sh
python3 tools/agentmapping/replay_detail_views.py ferry data/ferry-views
```

Expect 3 sessions, 14 units, 17 admitted details, 18 hypotheses and 6 source rows.
The script checks every row and conditional grade against an
[independent hand calculation](../../tools/agentmapping/check_detail_fixture.py). To inspect
the source table, read `data/ferry-views/tables/source.jsonl`. One JSON object occupies each
line. For example, this prints the people with definite support and the individual decisions.

```sh
python3 - <<'PY'
from pathlib import Path
import json
for line in Path("data/ferry-views/tables/source.jsonl").read_bytes().splitlines():
    r = json.loads(line)
    print(r["row"], r["present"], [s["state"] for s in r["sessions"]])
PY
```

On rows 5 and 6, the first speaker offers alternatives. Neither gets automatic credit. The
second speaker makes one supported joint reference and gets credit on both. Row 4 has a
supported claim, a contradiction and a session with no citation. Only the first session
supplies support. The [receipt](../refactor/evidence/dl4-coverage-20261220/README.md) has the
complete comparison.

## Replay the two private examples

These commands require the owner's local data root, including the recorded sessions. A new
clone supplies the code. Set `DATA` to the absolute path of the existing ignored directory
that holds the [DL3 recordings](../refactor/evidence/dl3-binding-20261220/README.md). Use a
fresh output path for each invocation. On macOS the owner's data root is under the primary
checkout. In a checkout with its own staged inputs the following default works.

```sh
DATA="$PWD/data"
python3 tools/agentmapping/replay_detail_views.py sherlock "$DATA/sherlock-views" --data "$DATA"
python3 tools/agentmapping/replay_detail_views.py filmfestival "$DATA/filmfestival-views" --data "$DATA"
```

The program reads the session index of `preview/20261210` and selects the first eligible
tuning pair under the committed split. It requires that single session in all three private
exports. It reads the existing `detail-delivery/20261220/studies/<dataset>` directories
and the DL2 manifests `source-cast/run-3/inputs.json` for Sherlock and
`source-cast/filmfestival-20261220/inputs.json` for FilmFestival film 3. Each dataset uses
the same Scala writer and Python reader. Neither command starts a model client.

Keep the accounts, bundles, tables, timing, staging area and adjacent `.logs` directory
private. The bundle includes text, identifiers and evidence. A failed check stops publication.
The log directory can contain diagnostics and paths. For a second run, choose a new output
name. Compare the resulting `receipt.json` files to check identities and file hashes.
The receipt hashes the deliverables and excludes the variable build logs.

## What the three views mean

Each `bundles/*.detail.json` has schema `storymodel4s.detail-bundle/v1`. It contains the
unchanged [account](detail-account.md) and a separate `views` object. The parent hash
covers the exact account bytes including the final newline. The Scala command verifies the
complete saved account directory against offline reconstruction before writing a bundle.
The Python reader starts from those same account bytes, checks the source and recall joins
and independently recomputes every field in the views. It refuses any disagreement, including
a changed selection rule, a duplicated session or an extra member. For a readback without sbt
after running the ferry example, use a new table directory.

```sh
python3 tools/agentmapping/detail_views.py data/ferry-views/bundles data/ferry-readback \
  --accounts data/ferry-views/work/accounts
python3 tools/agentmapping/check_detail_fixture.py data/ferry-readback
```

| Output in `tables/` | Grain and use |
|---|---|
| `recall.jsonl` | One line per recall unit. Nested atoms carry their own target, UTF-16 span, kind, address, discourse and both count classifications. |
| `correspondence.jsonl` | One line per recorded hypothesis or processing outcome. A joint or broad hypothesis keeps its full row list. Zero-based `binding` and `member` locate its reason in the original account. |
| `source.jsonl` | One line per source row. Session entries keep the evidence and grade counts. The participant lists count a person at most once per row and grade across visits. |
| `receipt.json` | The ordered accounts, counting denominators, assessment totals, selection rule, cohort sizes and hashes of all three tables. |

The common keys include the packet digest, ordered input-set digest, producer digest and
policy. The producer section of the receipt names the scene condition, segmentation, study
manifest, protocols, models, instructions and search rule. Its hash uses compact UTF-8 JSON
with sorted keys. The reader refuses to pool accounts that differ on any of these fields,
even for the same annotation packet. This keeps whole-recall and content-local estimates
separate under [ADR 0031](../adr/0031-reference-measures-and-held-level-projection.md).

Unit, atom and row targets occupy separate address spaces. Within a session, use the atom
identifier and member index to join a row citation to its correspondence and its recall unit.
Join sessions by participant **and** session or by account digest. Source ordinals are the
study's numbers. The one-based position in the packet gives the local film row.

**Recall.** The two [counting policies](../adr/0030-detail-account-and-derived-analysis.md)
count each admitted atom once, even on a partial unit. The denominator is internal plus
external. An empty denominator has no fraction. A refusal stays with its unit. A missing
inventory has a null admitted count. An answered unit with no details has a count of zero.
Changing evidence about a scene cannot change these counts.

**Correspondence.** The referent reading uses annotation rows. It preserves processing
status separately from assessment and grade. The film search scope never becomes a citation.
All recorded alternatives survive without weights or a confidence threshold. Their grades
apply to the corresponding hypothesis. The grain gives no authority to invent a probability,
split a joint reference, or sum repeated links.

**Coverage.** `supported-definite-row/v1` fixes the entire packet before inspecting recall.
A separator stays visible as `excluded` and leaves the eligible denominator. Among eligible rows
the first applicable rule wins.

1. A supported definite single or joint reference makes the row `present`.
2. Missing source evidence, an incomplete assessment of a cited member, an unverifiable grade
   or a reviewer misread makes it `not-assessable`. A session with no attempted binding has
   no assessable rows.
3. A broad or competing hypothesis supplies only `uncertain` evidence.
4. Otherwise the row is `not-evidenced-as-recalled`. This describes the record. It cannot
   establish a person's omission.

Both severities of gist error remain visible and receive no default credit. Contradictions
and inferences give no credit. A processing failure without a row stays in the reference totals.
It is never assigned to an arbitrary row. `broadOnly`, `alternativeOnly` and `unbound`
describe citation patterns independently of the final decision. `citedByGrade` includes
candidate citations. `present` lists only people with definite support in at least one visit.

The eligible denominator includes unavailable rows. The assessable denominator leaves them
and other `not-assessable` cases out. It retains uncertainty. The reported share of definite
support uses this latter denominator, with a null result if it is empty. Every visit contributes
its own row decisions to that rate. In contrast, the participant lists count a person once
across visits. The receipt labels these rules separately. The binary design below omits
uncertainty from its outcome and keeps the row with a null value.

## Speech time

The Sherlock output adds `timing/onsets.json`. The [release declaration](../refactor/evidence/recall-volumes-20261013/README.md)
pins the source CSV and the 716 stored volumes. The adjacent private `clock/` directory
preserves the job, its three evidence files and the selected word table. The reader also checks
the matching `study/recall-to-video/development-20260923/A` unit boundaries. It uses the first and
last Princeton onsets and the complete unit words to identify the span. Only the **OpenNeuro**
column supplies scan times. Scala independently segments the whole word transcript and requires
the same ordered unit texts before translating the support offsets.

Units and atoms have separate matrices. Bins are half open, start at the first stored sample
and last 1.5 seconds. All overlapping supports contribute. Each bin takes the set of unit
states or content kinds observed at word onsets. Links identify the original estimates.
Same-span claims share a support and retain all their identifiers. A bin with no onset has
`NoSample`. A bin with only unlinked onsets has `UncoveredOnly`. Both have null labels.
The ledgers count covered words, other words inside a unit and words outside units.
No duration, lag, haemodynamic response or memory onset is inferred.

The adapter admits one recording. It hashes a compact UTF-8 JSON array containing the job
digest, participant, session and supplied-unit artifact, in that order, with SHA-256. It separately checks the recording and
scanner binding. The release definition does not independently verify acquisition triggers.

The [FilmFestival conversion](../../tools/corpus/filmfest_recall.py) interpolates words
within utterances. The separate measured word files lack a documented participant crosswalk.
The receipt marks this matrix unavailable. No estimated timestamp fills the gap.

## Three synthetic designs

The ferry command writes `designs/inputs.json` with the named external inputs. It uses the
six ten-second source intervals, five two-second encoding volumes per interval and a separate
synthetic recall clock with word onsets every half second. Neither clock is empirical.

- `reinstatement.jsonl` keeps one row per hypothesis, with its recall bins and the source
  intervals' encoding memberships. External and unresolved hypotheses retain a null source.
- `subsequent-memory.jsonl` keeps all 18 row-session opportunities. Definite support is one,
  no qualifying evidence on an assessable row is zero, and uncertainty or unavailability is null.
- `recall-encoding.jsonl` attaches distinct unit and atom links and observed categories to 36
  recall bins. A repeated word link cannot create another estimate.
- `interval-control.json` shows a separate calculation on a five-second measured interval
  supplied by the fixture. One amount contributes one fifth per second. A level of four
  remains four. The [held-interval specification](../adr/0031-reference-measures-and-held-level-projection.md)
  requires real intervals before applying this rule to study data.

These are design inputs for later analysis. No brain response was fitted or scientific
accuracy evaluated.
