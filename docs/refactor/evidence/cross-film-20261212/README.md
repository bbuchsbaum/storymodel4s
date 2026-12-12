# Comparing one scene reader across movies

[Plan](../../../plans/2026-12-12-cross-film-mapping.md) ·
[Detailed counts and hashes](diagnostics.md) ·
[Try it offline](../../../guide/cross-film-mapping.md) · 2026-12-12

**Keep the existing milestone 1 mapper and preview packs.** Averaging over people,
the common two-pass reader gained 2.63 percentage points on Sherlock and lost
1.20 on FilmFestival. It lost on nine of the ten short films. None of the three
policies qualified. The checking comparison remains unused.

This is a development result on two familiar studies. We used only their scored
tuning sessions. We did not use checking participants, reserved Sherlock recall
or Friends. No new film was tested and no reference label changed.

## What was compared

The same reader ran unchanged on a single film and a collection. It records the
scene at the opening, the event most directly described and any later changes of
event. A second reader compares an isolated unit against shuffled scenes without
seeing the first choice or its confidence. It can change either field independently.
To count as a change, the answer has to cite an exact recall phrase, two distinct
candidate scenes and a matching row from each, with a contrast and a unique winner.
These checks establish the links. They cannot establish what the speaker meant.

- **Current** uses the previous study-specific instructions on the same input as the
  challenger. Each batch contains at most 30 targets, the entire session and the
  complete source inventory. Both use `claude-opus-5-5` and allow two formatting retries.
- **First** uses the common reader alone. **Uncertain** adds a second reading when
  either confidence is missing or below 0.8. **Full** adds reported event changes and
  different opening and referent answers. Fewer than two candidates means no call.
  Both variants reuse the same first answers and the same second answer on shared units.
- Sherlock scores the **opening**. FilmFestival scores a **referent**, with any scene
  in the reference set earning credit. Only the first session counts for selection.
  **Return** shows the three repeat sessions separately. Neither study supplies the
  other field's reference.

## Agreement with the reference

The person mean gives each participant equal weight. The pooled rate gives each
scored unit equal weight. Changes are in percentage points from Current, calculated
before rounding. Fixed counts errors corrected. Lost counts correct answers broken.
The final column counts people improving, unchanged and declining.

| Tuning set and reader | Exact | Pooled | Person mean | Δ pp | Fixed/lost | People +/=/− |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sherlock · Current | 595/728 | 81.73% | 77.55% | — | — | — |
| Sherlock · First | 597/728 | 82.01% | 79.75% | +2.20 | 36/34 | 3/0/2 |
| Sherlock · Uncertain | 598/728 | 82.14% | 80.18% | +2.63 | 38/35 | 3/0/2 |
| Sherlock · Full | 598/728 | 82.14% | 80.18% | +2.63 | 38/35 | 3/0/2 |
| FilmFestival · Current | 1282/1483 | 86.45% | 85.80% | — | — | — |
| FilmFestival · First | 1256/1483 | 84.69% | 83.79% | -2.01 | 15/41 | 0/1/7 |
| FilmFestival · Uncertain | 1265/1483 | 85.30% | 84.59% | -1.20 | 24/41 | 1/2/5 |
| FilmFestival · Full | 1265/1483 | 85.30% | 84.59% | -1.20 | 24/41 | 1/2/5 |
| Return · Current | 280/323 | 86.69% | 86.09% | — | — | — |
| Return · First | 285/323 | 88.24% | 87.89% | +1.80 | 11/6 | 3/0/0 |
| Return · Uncertain | 284/323 | 87.93% | 87.12% | +1.03 | 14/10 | 2/1/0 |
| Return · Full | 284/323 | 87.93% | 87.12% | +1.03 | 14/10 | 2/1/0 |

These are fresh matched comparisons. The older saved runs used different packets and
batching. On those recordings the scorer reproduced 602/728 exact openings on Sherlock
and 1,276/1,483 exact referents on FilmFestival. It reproduced 38/86 correct openings
with 77/86 in the reference span, and 147 adjacent FilmFestival errors including 109
below 0.8 raw confidence. The earlier [duration result](../accuracy-onset-20261211/README.md)
of 621/728 on Sherlock never entered this selection.

## What the second reading changed

Here the comparison is against **First**. These are scored units only. A miss without
a candidate match could not be fixed by choosing from that list. Correct answers at
risk are those the second reader also saw.

| Second pass | Sent | Misses not sent | Misses sent | No candidate match | Correct at risk | Fixed | Lost | Still wrong, changed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Sherlock · Uncertain | 262 | 53 | 78 | 7 | 184 | 12 | 11 | 3 |
| Sherlock · Full | 265 | 52 | 79 | 7 | 186 | 12 | 11 | 3 |
| FilmFestival · Uncertain | 719 | 53 | 174 | 8 | 545 | 32 | 23 | 13 |
| FilmFestival · Full | 751 | 51 | 176 | 8 | 575 | 32 | 23 | 13 |
| Return · Uncertain | 161 | 4 | 34 | 2 | 127 | 8 | 9 | 3 |
| Return · Full | 164 | 4 | 34 | 2 | 130 | 8 | 9 | 3 |

**The hardest step was choosing between scenes already on the list.** Full included
an acceptable target for 72 of the 79 Sherlock mistakes it reviewed and 168 of 176
on FilmFestival. It confirmed the original wrong choice in 54 and 108 of those cases
respectively. On FilmFestival the right scene was available for all 124 adjacent
mistakes sent back. The reader fixed 24, but also turned 16 correct answers into
adjacent mistakes. Compared with Uncertain, Full made 38 additional requests across
all sessions. Every one confirmed both field choices.

**The Sherlock gain came at a cost.** On the 86 units spanning several reference
scenes, correct openings rose from 37 to 65. On the 642 single-scene units they
fell from 558 to 533. Those changes netted three extra correct openings. Among the
24 single-scene units where the reader reported a change of event, correct answers
fell from 21 to four. A reported transition and a change of reference label can
disagree. In the disputed cluster, fixed by the fresh incumbent or reference,
correct answers fell from 47 to 45 of 83. This cluster differs from the one fixed
by the older saved predictions. The local blinded pilot uses those older predictions.

**FilmFestival exposed a second cost.** On 131 utterances coded at film level alone,
Current gave 11 false scenes, First nine and Full 21. No arm assigned a scene on the
53 nonfilm controls. Across all submitted primary units Full flagged 33/802 on
Sherlock and 105/1,687 on FilmFestival for optional review. At 80% coverage, standard
ranking lost six exact hits on Sherlock and 46 on FilmFestival. The latter ranking
uses narrative weights for a referent question. Ranking Full by its own referent
weights recovered 47 hits at that cutoff. Current has no comparable referent weights.

The move, distance and decision breakdowns are descriptive follow-ups to the first
aggregate readings. They did not enter the selection rule. See the
[paired changes, coverage, controls and costs](diagnostics.md).

## Dependence on titles and people

To qualify, a policy must improve the person mean in each study and improve the
equal-film mean after removing the best film. Among survivors the larger gain on
the weaker study wins. Ties favour fewer second readings and then table order.
Reads here count scored primary units only. The [cost table](diagnostics.md#review-load-and-cost)
includes excluded and repeat units and retries.

| Policy | Sherlock | FilmFestival | Film mean | Drop best film | Films +/=/− | Worst film | Reads | Eligible |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First | +2.20 | -2.01 | -1.88 | -2.17 | 1/0/9 | -5.62 | 0 | no |
| Uncertain | +2.63 | -1.20 | -0.92 | -1.13 | 1/0/9 | -3.12 | 981 | no |
| Full | +2.63 | -1.20 | -0.92 | -1.13 | 1/0/9 | -3.12 | 1016 | no |

In each row below, only the reference labels for that film were left out when
choosing a policy. All scenes remained possible answers. Each film's change is
the mean of paired changes for people with units in that film. The last column is
the result on the omitted film using the rule chosen on the other nine plus Sherlock.

| Film | Units | People | First | Uncertain | Full | Choice when omitted | Omitted Δ pp |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 170 | 8 | -5.62 | -3.12 | -3.12 | Current | +0.00 |
| 2 | 123 | 8 | -1.68 | -0.38 | -0.38 | Current | +0.00 |
| 3 | 309 | 8 | -0.63 | -1.40 | -1.40 | Current | +0.00 |
| 4 | 98 | 7 | +0.73 | -0.03 | -0.03 | Current | +0.00 |
| 5 | 241 | 8 | -3.35 | -0.25 | -0.25 | Current | +0.00 |
| 6 | 141 | 6 | -1.04 | -2.52 | -2.52 | Current | +0.00 |
| 7 | 125 | 7 | -3.85 | +0.96 | +0.96 | Current | +0.00 |
| 8 | 86 | 5 | -1.18 | -1.18 | -1.18 | Current | +0.00 |
| 9 | 59 | 5 | -1.18 | -1.18 | -1.18 | Current | +0.00 |
| 10 | 131 | 4 | -1.03 | -0.10 | -0.10 | Current | +0.00 |

There were 66 nonempty person-film cells out of 80. The 14 empty cells had no
eligible utterances and no assigned rate. Full's worst loss was 3.12 points on
film 1. The selector chose Current in all ten folds. Its mean omitted-film gain was
therefore zero, below the requirement of a strictly positive gain. This zero describes
the selection rule. It does not mean the competing readers tied.

The same exercise left out each person in turn from the indicated study. No repeat
session was available to the selector. The other study remained intact. The mean
and worst columns refer to the omitted people's changes.

| Study | Folds | Choice changed | + / = / − | Mean Δ pp | Worst Δ pp |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sherlock | 5 | 0 | 0/5/0 | +0.00 | +0.00 |
| FilmFestival | 8 | 0 | 0/8/0 | +0.00 | +0.00 |

## Next experiment

For a future tuning experiment, keep the incumbent decision as the default. First
test whether a proposed change can identify two distinct actions in order within
one unit, with the words anchoring each action. For uncertain referents, test whether
a specific actor, action or outcome rules out the incumbent scene and whether the
utterance supports any scene at all. Use the same tests on every title. Count lost
single-scene answers and false scene assignments alongside recovered transitions
and neighbouring scenes. This is a hypothesis for a new trial. No fourth rule was
selected from these data.

Omitting a familiar film's labels here tests how sensitive policy selection is to
that film. Measuring transfer requires a frozen method and independently reserved
new titles with reference judgements. The [plan](../../../plans/2026-12-12-cross-film-mapping.md#what-would-establish-transfer-to-unfamiliar-movies)
describes that separate test.

## Reproduce the comparison

The [selection check](check_selection.py) is independent of the study readers. It uses
only the [published counts](counts.csv) and the Python standard library. It averages
the paired changes within each person before averaging people. Use this command at
the repository root.

```sh
python3 docs/refactor/evidence/cross-film-20261212/check_selection.py
```

The table omits text, identifiers from the studies, unit positions and scene labels.
It groups count rows by person and reference film within each primary study. Anonymous
numbers follow sorted count vectors, separately within each study. Empty person-film
cells contribute no observation. The checking script recomputes every policy decision
and the changes on omitted films and people. Reconstructing confidence rankings,
candidate presence, or matches to the original reference requires the private data.

### With the private tuning recordings

Set `SM_DATA` to the absolute path of the authorized data root and export it.
Reproduction needs the pinned support and references, source exports, recordings and replay
directories under `study/cross-film-20261212`. The following commands make no model
calls. Use a new output path each time.

```sh
umask 077
export SM_DATA
scratch="$(mktemp -d "$SM_DATA/study/check-cross-film.XXXXXXXX")"
python3 -I tools/agentmapping/crossfilm_score.py "$SM_DATA" > "$scratch/historical.json"
python3 -I tools/agentmapping/crossfilm.py "$scratch/report.json" "$scratch/counts.csv"
cmp docs/refactor/evidence/cross-film-20261212/counts.csv "$scratch/counts.csv"
```

To regenerate the underlying bundles, run this loop from a normal checkout. Each Scala
replay rebuilds the exact prompts and looks up the bound recordings it needs. The
Uncertain replay uses a subset of the Full comparisons. It never changes another
target's context. The scoring command additionally reconciles the exact inventories,
pass receipts, row keys and reference endpoints across arms.

```sh
set -eu
base="$SM_DATA/study/cross-film-20261212"
for dataset in sherlock filmfestival; do
  pack="$base/$dataset"
  for policy in first uncertain full; do
    fresh="$scratch/$dataset-$policy"
    sbt "pipeline/runMain storymodel4s.pipeline.agentmapping.agentCrossFilm replay \"$pack/input\" \"$pack/cache\" $policy \"$fresh\""
    diff -qr "$pack/$policy" "$fresh"
  done
done
```

### How the run was made

1. [The adapter](../../../../tools/agentmapping/crossfilm_studies.py) checks the saved
   split and source hashes. Its `prepare` step projects each selected session to unit
   number, original row key and text. It supplies timed rows and dialogue, including
   unaligned speech at film level. The scene dictionary contains all eligible targets,
   including films later omitted from policy selection.
2. [Scala](../../../../pipeline/src/main/scala/storymodel4s/pipeline/agentmapping/CrossFilmStudy.scala)
   wrote the first request list with `agentCrossFilm prepare`. The adapter's `pair` step
   changed only the system instructions, protocol name and dependent keys for the fresh
   incumbent. The earlier cached runs used different packet layouts and batching.
3. We ran [the driver](../../../../tools/agentmapping/crossfilm_run.py) on each matched
   list with `--live --jobs 4`. A recording is bound to its model, instructions, prompt,
   source and unit inventory, segmentation and session. `agentCrossFilm rivals` with
   policy `full` produced the union of isolated second requests. Each contained one
   target and at most two recall units on each side. We verified these contexts before
   using the same driver for the second pass.
4. The Scala replays produced checked bundles and receipts. The
   [paired scorer](../../../../tools/agentmapping/crossfilm.py) accepted all expected
   tuning units, counted omissions and exclusions, and submitted only primary exact
   outcomes and read indicators to [the selector](../../../../tools/agentmapping/crossfilm_score.py).
   All three rules use the same initial answers. Neither alternate rankings nor
   field ablations enter policy selection.

Two implementation repairs preceded the second readings and comparison to gold.
Both readers now accept one complete fenced JSON object. We kept the first valid
reply under that rule and charged the earlier extra attempts separately. On a source
with no collection level, a valid scene can resolve even if a redundant film number
was returned. The audit preserves the number. A film-only claim still needs a real
film, and incompatible film links in a collection remain invalid. We regenerated the
first pass from the original recordings without changing a prompt.

The [selection rule](../../../../tools/agentmapping/crossfilm_score.py) and the common
reader instructions were fixed at `74bdb259c` and `e9674e285` respectively. The recording and
single-level source repairs were `fdda357ba` and `b5dbd8e30`. The final scoring
run used `69ec2ca60`. All six request lists matched their pre-run hashes. The
independent checker reproduced the choice, the study changes and all ten film and
thirteen person omissions. Repeating the private scoring reproduced the full report
and the aggregate counts byte for byte. Replaying all three policies on both studies
also reproduced every bundle and receipt byte for byte with zero model calls.

The [ordinary input recipe](../../../guide/cross-film-mapping.md) also ran on the
admitted synthetic third example. Each input form reproduced 14 rows in three
sessions. The supplied and automatic forms had identical boundaries by construction
and disjoint recording bindings. Changing a study label, endpoint and gold left
both requests and replayed choices unchanged in a synthetic test. Changing the row
identity refused reuse. Swapping the recordings of two sessions with identical text
failed in both passes. The legacy quickstart still reproduced all three bundles and
its table. These are execution checks. The owner's fresh-checkout usability test and
a future evaluation on independently reserved new films remain separate.
