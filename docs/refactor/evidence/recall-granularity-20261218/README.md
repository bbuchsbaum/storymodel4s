# Recall granularity on Sherlock and FilmFestival tuning sessions, 2026-12-18

Ticket `bd-01MA56ZDX1GZCMGZ3HFSGZCRDJ`, a one-day side ticket off the milestone path. This
directory holds ids, counts and statistics only (`receipt.json`). No recall, utterance or
annotation text is here or in the run's output.

## The question

Zhong et al. (arXiv 2412.01806) model recall of a story as a walk down a random tree built over
the story's clauses. With branching and depth both 4, the model caps recall at 64 units per
story and predicts that longer stories are recalled in proportionally broader units. This pass
asks two things of spoken film recall:

1. Does it show that pattern?
2. Can the content of such a tree be estimated from the stretch of film each recall unit
   refers to, instead of being assumed?

It is development work on seen data: tuning participants only, saved records only, no model
calls, no library or mapper change.

## Short answer

1. **No, where it can be tested, for the paper's values.** On the Sherlock human coding, 8 of
   12 participant-parts hold more than the model's ceiling of 64 units, and 6 of 12 when only
   the units typed as recall are counted. The largest holds 201 units, 190 of them typed as
   recall. Across the FilmFestival films, units grow almost in proportion to the story a
   participant covered (slope 0.95, against 0.74 for the tree at the same coverage).
2. **Not from these records.** The stop rule trips in both human-coded cells. What was computed
   beyond it comes from the rows a saved mapper cited, and is exploratory. There, a profile of
   where units begin and end agrees between halves of the participants well above chance, and
   its origin is uncertain. Overlapping spans of different participants nest only slightly
   more often than chance. That does not show a shared tree. It does not rule one out either,
   because a hull of a few cited rows can cross another even when the units behind them nest.
   Whether the edges form a hierarchy was not tested.

## What was run

From a clean checkout of `22fd14abe`:

    python3 tools/case-studies/recall-granularity/run.py \
        --data "$(bash tools/data-root.sh)" --out NEW_DIRECTORY

`receipt.json` is that run's `results.json`, byte for byte. It names the commit, the tuning
participants, and the SHA-256 of every file read. The 98 unit tests run with
`bash tools/ci/python-tool-tests.sh tools/case-studies/recall-granularity`. The hosted check
does not run them: that script's default list does not name this directory.

There were five runs.

| Run at | What it added |
|---|---|
| `cbae376a6` | The first run. The four measures and the stop rule were in code before it. |
| `a9f8bce3d` | The ceiling counted per participant and film. Also an interval for the slope in measure 1 and for its difference from the tree's slope, added after the first run had shown 0.95 against 0.74. |
| `38552d1da` | After a cold review of `32bf589ae`: the tree's own values for measures 3 and 4, the crossing ratio under free placement, the boundary ratio without spans that must cross, slopes on film length, and counts the review asked for. |
| `7d805f9cf` | The stop rule's outcome under other groupings of the records. |
| `22fd14abe` | After a second cold review, of `2b025b23c`: the ceiling counted on recall types alone, the stop rule over the cells finer than the scene, and the simulated tree's units per film. |

Everything added after the first run was added with its results in view. None of it changes
which units enter or how the stop rule was applied.

Between consecutive outputs, every numeric value that kept its name is the same; this was
checked value by value. Four things were withdrawn, renamed or reworded:

- **The first run's count of sessions above the ceiling** (6, 5, 11 and 9, which was every
  session but one) was replaced by the count per participant and film (8, 4, 0 and 0). The
  ceiling belongs to one story, and a FilmFestival session recalls five or six films.
- **The stop-rule sentence** carried in the output was reworded at the last two runs.
- **A count of mapper units judged to refer to nothing that cite rows** was replaced at the
  last run by the count of those that enter. The numbers are the same, 16 and 1.
- **The simulated tree's share of crossing pairs** was dropped at the last run. Nothing here
  cites it.

## The four cells

A cell is a study, a source of story references, and a story grain.

| Study | Source | Grain | Participants | Units with a story reference |
|---|---|---|---|---|
| Sherlock | human: Musz and Chen (2022) segment range | segment (3.0 s on average) | 6 | 1,074 of 1,223 |
| Sherlock | saved preview mapper: rows it cited | annotation row | 6 | 850 of 870 |
| FilmFestival | human: reference scene coding | scene | 8 | 1,806 of 2,063 |
| FilmFestival | saved preview mapper: rows it cited | annotation row | 6 | 1,503 of 1,626 |

The two FilmFestival participants without a preview bundle (sub-09, sub-11) are in the human
cell only. Five tuning participants have no reference coding and no bundle.

Of the 1,074 Sherlock human units, the coders typed 682 precise, 298 summary, 63 commentary
and 31 confabulation. All four types enter.

## The stop rule

The ticket: "if most extents sit at the annotation grain, report granularity as not measurable
from these records and stop."

How it was applied:

- The ticket was written, and "most" fixed as more than half (commit `f20bd0bd7`), before any
  count of extents from these records had been seen.
- The rule was applied cell by cell, and measure 1 was reported regardless. That choice was
  written into the code while the loaders were being built, after per-participant counts from
  the Sherlock coding had been seen and before the first run.

The ticket does not say how to group the records, and the grouping decides the outcome:

| Records grouped as | One row | Units | Share | Rule |
|---|---|---|---|---|
| All records | 2,930 | 5,233 | 0.56 | trips |
| Cells finer than the scene | 1,451 | 3,427 | 0.42 | holds |
| Human sources | 2,034 | 2,880 | 0.71 | trips |
| Mapper sources | 896 | 2,353 | 0.38 | holds |
| Sherlock | 838 | 1,924 | 0.44 | holds |
| FilmFestival | 2,092 | 3,309 | 0.63 | trips |
| Cell: Sherlock, human | 555 | 1,074 | 0.52 | trips |
| Cell: Sherlock, mapper | 283 | 850 | 0.33 | holds |
| Cell: FilmFestival, human | 1,479 | 1,806 | 0.82 | trips |
| Cell: FilmFestival, mapper | 613 | 1,503 | 0.41 | holds |

"All records" counts a recall once for each source that covers it, and mixes scene coding with
finer coding. Cell by cell, the rule stops both human cells and lets the two mapper cells
through. Measures 2 to 4 below come from those two cells only and are exploratory for that
reason.

The owner ruled on 2026-12-18, with this table in view, that the cell-by-cell reading stands.
The same day the owner approved a separate ticket, `bd-01MA5GM131DV0MX7XCFXJ8XBVF`, to test
nesting on the Sherlock human spans with the test fixed before any span statistic is
computed.

## Results

An interval after a measured value is a percentile interval from 200 resamples of six or eight
participants. A range after a "free placement" or "random tree" value is the 2.5th to 97.5th
percentile of 200 simulated draws. Both are an aid to reading, not a test.

### 1. Units against story covered: measured in all four cells

**Sherlock, human coding.** Each of the two movie parts is one story.

| Part | Segments | Mean units | Largest | Mean segments covered | Random tree at that coverage |
|---|---|---|---|---|---|
| a (1,426 s) | 482 | 88.2 | 201 | 254.0 (53%) | 39.8 units |
| b (1,544 s) | 518 | 90.8 | 172 | 224.8 (43%) | 38.4 units |

Eight of the 12 participant-parts hold more than 64 units. Counting only the units typed
precise or summary, six of 12 do; on that count the 12 hold from 38 to 190 units. Neither
count depends on the story grain. Both are specific to a depth of 4: one more level would put
the ceiling at 256.

The comparison at equal coverage does depend on the grain. It takes one segment for one of
the model's clauses, and on that footing recall is 2.2 to 2.4 times as long as the tree
expects. With two parts, no slope across stories can be measured.

**FilmFestival, human coding.** The ten target films run from 135 to 470 seconds and from 11
to 36 scenes. No participant-film holds more than 64 units (0 of 73; the largest is 61), so
these films are too short to test the ceiling. The log-log slope of mean units across films:

| Mean units against | Slope | Interval |
|---|---|---|
| Scenes the participants covered | 0.95 | 0.81 to 1.07 |
| Scenes in the film | 0.83 | not computed |
| Seconds of film | 0.73 | not computed |

A slope of 1 means a constant grain. The random tree, asked about the same coverage, gives
0.74; the interval of the observed slope minus the tree's is 0.08 to 0.31. So against the
story a participant covered, units grow almost in proportion, and faster than the tree
expects.

The ticket's first measure reads "against film length", and on that basis the slope is lower.
The receipt holds no interval and no tree value on that basis, so those two rows stand
without a comparison. The two bases differ by how completely each film was covered, which
the receipt gives film by film.

A participant enters a film's mean only with at least one unit placed in it. Every film has
more units than scenes covered (38.6 units over 23.4 scenes in the longest), so a scene is
coarser than a recall unit.

**Mapper cells.** Sherlock: 4 of 12 participant-parts above 64. FilmFestival: 0 of 55; slopes
0.95 (0.78 to 1.11) on rows covered, 0.80 on film rows and 0.71 on film seconds. The slope on
rows covered is not independent evidence: the mapper cites at most three rows per unit, which
ties rows covered to the number of units.

### 2. Extent of each unit: mapper cells only

| Cell | One row | 2 | 3-5 | 6-10 | Over 10 | Mean hull |
|---|---|---|---|---|---|---|
| Sherlock, mapper | 0.333 | 0.184 | 0.206 | 0.111 | 0.167 | 8.45 |
| FilmFestival, mapper | 0.408 | 0.271 | 0.265 | 0.045 | 0.011 | 2.42 |

The extent is the hull of the rows the mapper cited, the only extent that source offers. The
share of hulls with gaps (0.66 and 0.39) reflects citing a few rows, not a broken story span,
and is not a test of contiguity.

### 3. Scene boundaries: mapper cells only

Among units two rows or longer, crossings of a scene boundary against the number expected if
each span were dropped at a uniformly random place in its film. "Could avoid" leaves out the
spans too long to avoid a boundary (33 and 50 of them). "Random tree" is the same ratio for
units drawn from the model over the same films.

| Cell | Observed | Expected | Ratio | Interval | Could avoid | Random tree |
|---|---|---|---|---|---|---|
| Sherlock, mapper | 118 | 160.7 | 0.73 | 0.65 to 0.85 | 0.67 | 1.01 (0.94 to 1.07) |
| FilmFestival, mapper | 390 | 499.0 | 0.78 | 0.75 to 0.81 | 0.76 | 1.01 (0.96 to 1.05) |

Units cross scene boundaries a fifth to a third less often than a boundary-blind process
would, and the random tree is boundary-blind. This cannot be credited to memory alone: the
mapper names one scene for each unit and cites rows for it.

### 4. Nesting, and whether a tree's content can be estimated: mapper cells only

A family of spans fits one tree exactly when no two of them cross. The pairs below are
overlapping spans, two rows or longer, of two different participants. The ratio divides the
crossings by the number expected for spans of those lengths at a random offset.

| Cell | Pairs | Share crossing | Ratio | Leave one out | Free placement | Random tree |
|---|---|---|---|---|---|---|
| Sherlock, mapper | 3,209 | 0.30 | 0.89 | 0.86 to 0.90 | 1.00 (0.95 to 1.04) | 0.97 (0.94 to 1.01) |
| FilmFestival, mapper | 3,122 | 0.45 | 0.88 | 0.85 to 0.89 | 0.99 (0.96 to 1.02) | 0.98 (0.94 to 1.02) |

"Free placement" moves every span to a random place in its film. "Random tree" gives each
participant an independent tree over the same film. That is what the model's random ensemble
amounts to if each person's tree is taken as a separate draw from it. The paper does not claim
that: it calls the ensemble a highly simplifying assumption, and says a tree depends on the
narrative as well as on the person (page 3 of arXiv 2412.01806v3). The observed ratio sits
below both references: overlapping spans of different participants cross about a tenth less
often than unrelated spans would. Put the other way, 70% and 55% of the overlapping pairs
nest, where the same count of expected crossings gives 66% and 49%.

One tree shared by all participants would give a ratio of 0 if each span were a unit's whole
extent. These spans are hulls of at most three cited rows, and two such hulls can cross even
when the units behind them nest. So 0 is not the reference for these cells, and no shared tree
was run through the same citing to give one. The result does not show a shared tree, and does
not rule one out.

The boundary profile gives each boundary the share of touching spans that do not bridge it.
The table gives its rank agreement between two halves of the participants, and that value
stepped up to the full group (Spearman-Brown).

| Cell | Split-half | Stepped up | Free placement | Random tree |
|---|---|---|---|---|
| Sherlock, mapper | 0.36 | 0.53 | 0.04 (97.5%: 0.09) | 0.02 (-0.03 to 0.08) |
| FilmFestival, mapper | 0.35 | 0.52 | 0.05 (97.5%: 0.10) | 0.08 (0.03 to 0.14) |

How to read this:

- **The profile is moderately reliable.** It agrees between halves of six participants well
  above both references. The points below are reasons not to read that as shared boundaries.
- **It is not a test of hierarchy.** The profile is one number per boundary. Nothing in it
  says that the spans nest, and they nest only slightly more often than chance.
- **It may not be about boundaries.** Free placement removes two things at once: where the
  boundaries are, and the fact that some rows are cited far more often than others. Agreement
  above it does not separate the two.
- **It may be section 3 again.** Units that keep to scenes would produce both this agreement
  and the lower crossing. The two were not separated.
- **Pooling films adds to it.** Unrelated trees give 0.08 on FilmFestival, not 0. Boundaries
  of ten films of different lengths are ranked together there, which can produce agreement
  without shared edges.
- **It may be the mapper.** The caution of section 3 applies in full.

So these records do not show that the content of a tree can be estimated. They show a
profile of edges that repeats across participants, of uncertain origin, and little nesting
beyond chance.

### Agreement between the two FilmFestival sources

On the 1,425 units that both sources place in the same film, the human coding and the mapper
agree on which units refer to more than one scene with kappa 0.44 (both 175, human only 66,
mapper only 213, neither 971).

## Limits

- **Tuning side only.** Six Sherlock and eight FilmFestival participants. Records of other
  participants are skipped: a line of the pooled FilmFestival table is dropped on its first
  field before it is split, the spreadsheet reader drops a row after reading its subject cell,
  and a bundle is chosen by file name before it is opened.
- **The best cell is unmeasured.** The Sherlock human coding is the only source here that is
  human, finer than a scene and coded as a span. It tripped the rule at 0.52, and measures 2
  to 4 were not computed for it.
- **The mapper's rows are citations.** At most three per unit. The bundle does not say whether
  a cited row supports the unit's narrative scene or its referent, and its own note says a
  citation is not evidence that the row supports the claim. Seventeen units judged to refer to
  nothing enter as story-referring through the rows they cite (16 Sherlock, 1 FilmFestival).
- **The grain stands in for a clause.** Segments, scenes and annotation rows are not the
  model's clauses. Only the counts above 64 are free of that choice.
- **Sherlock's two sources use different recall units** (the coders' utterances against the
  supplied units), so their counts are not unit-for-unit comparable. The ceiling count shows
  it: 8 of 12 participant-parts are above 64 on the coders' utterances, and 4 of 12 on the
  supplied units for the same recalls.
- **The tree's values are the paper's**, branching 4 and depth 4, not fitted here. Its
  simulated units tile each film, which real recall does not: it emits 46.7 units per part on
  Sherlock and 23.6 per film on FilmFestival.
- **Left out, and counted in the receipt:** 4 Sherlock mapper units cite rows in both parts and
  16 cite none; 255 FilmFestival reference rows name no scene and 2 name the cartoon; 123
  FilmFestival mapper units cite no row. Session totals omit the 4 and the 2.
- **Free placement** keeps span lengths and moves each span uniformly within its film. It does
  not keep the fact that some stretches of a film are recalled more than others.
