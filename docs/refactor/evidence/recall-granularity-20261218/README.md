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

## What was run

From a clean checkout of `a9f8bce3d`:

    python3 tools/case-studies/recall-granularity/run.py \
        --data "$(bash tools/data-root.sh)" --out NEW_DIRECTORY

`receipt.json` is that run's `results.json`, byte for byte. It names the commit, the tuning
participants, and the SHA-256 of every file read. The 63 unit tests run with
`bash tools/ci/python-tool-tests.sh tools/case-studies/recall-granularity`.

A first run at `cbae376a6` fixed the four measures and the stop rule before any record was
read. The commit after it changed two things, neither of which adds a test of the data: the
ceiling of 64 is counted per participant and film instead of per session, and the slope in
measure 1 gained a bootstrap interval. Every other number is the same in both runs.

## The four cells

A cell is a study, a source of story references, and a story grain.

| Study | Source | Grain | Participants | Units with a story reference |
|---|---|---|---|---|
| Sherlock | human: Musz and Chen (2022) segment range | segment (median 2 s) | 6 | 1,074 of 1,223 |
| Sherlock | saved preview mapper: rows it cited | annotation row | 6 | 850 of 870 |
| FilmFestival | human: reference scene coding | scene | 8 | 1,806 of 2,063 |
| FilmFestival | saved preview mapper: rows it cited | annotation row | 6 | 1,503 of 1,626 |

The two FilmFestival participants without a preview bundle (sub-09, sub-11) are in the human
cell only. Five tuning participants have no reference coding and no bundle.

## The stop rule

Set in the ticket before any record was read: where more than half of a cell's unit extents
are one row at the cell's grain, granularity is reported as not measurable there and measures
2 to 4 are not computed.

| Cell | Share of extents that are one row | Rule |
|---|---|---|
| Sherlock, human | 0.52 | trips |
| Sherlock, mapper | 0.33 | holds |
| FilmFestival, human | 0.82 | trips |
| FilmFestival, mapper | 0.41 | holds |

So measures 2 to 4 were computed only from the mapper's cited rows. The Sherlock human cell
tripped the rule by two points, at a grain of about two seconds. Whether to lift the rule for
that cell is the owner's decision; it has not been lifted here.

## Results

### 1. Units against story covered: measured in all four cells

**Sherlock, human coding.** Each of the two movie parts is one story.

| Part | Segments | Mean units | Largest | Mean segments covered | Random tree at that coverage |
|---|---|---|---|---|---|
| a (1,426 s) | 482 | 88.2 | 201 | 254.0 (53%) | 39.8 units |
| b (1,544 s) | 518 | 90.8 | 172 | 224.8 (43%) | 38.4 units |

Eight of the 12 participant-parts hold more than 64 units. Recall is 2.2 to 2.4 times as
long as the random tree expects for the same coverage, and it exceeds the tree's ceiling.

**FilmFestival, human coding.** The ten target films run from 135 to 470 seconds and from 11
to 36 scenes. No participant-film holds more than 64 units (0 of 73; the largest is 61), so
these films are too short to test the ceiling. Across films, mean units rise with mean scenes
covered at a log-log slope of 0.95 (participant-bootstrap interval 0.81 to 1.07). A slope of 1
means a constant grain; the random tree at the same coverage gives 0.74, and the interval of
the difference is 0.08 to 0.31. Every film has more units than scenes covered (for example
38.6 units over 23.4 scenes in the longest), so a scene is coarser than a recall unit.

**Mapper cells.** Sherlock: 4 of 12 participant-parts above 64. FilmFestival: 0 of 55, slope
0.95 (0.78 to 1.11). These slopes are not independent evidence: the mapper cites at most three
rows per unit, which ties rows covered to the number of units.

### 2. Extent of each unit: not measurable in the human cells; mapper cells only

| Cell | One row | 2 | 3-5 | 6-10 | Over 10 | Mean hull |
|---|---|---|---|---|---|---|
| Sherlock, mapper | 0.333 | 0.184 | 0.206 | 0.111 | 0.167 | 8.45 |
| FilmFestival, mapper | 0.408 | 0.271 | 0.265 | 0.045 | 0.011 | 2.42 |

The extent is the hull of the rows the mapper cited, the only extent that source offers. The
share of hulls with gaps (0.66 and 0.39) reflects citing a few rows, not a broken story span,
and is not a test of contiguity.

### 3. Scene boundaries: not measurable in the human cells; mapper cells only

Among units two rows or longer, crossings of a scene boundary against the number expected if
each span were dropped at a uniformly random place in its film:

| Cell | Observed | Expected | Ratio | Participant-bootstrap interval |
|---|---|---|---|---|
| Sherlock, mapper | 118 | 160.7 | 0.73 | 0.65 to 0.85 |
| FilmFestival, mapper | 390 | 499.0 | 0.78 | 0.75 to 0.81 |

Units cross scene boundaries about a quarter less often than a boundary-blind process would.
The random tree is boundary-blind. This result cannot be credited to memory alone: the mapper
names one scene for each unit and cites rows for it.

### 4. Nesting, and whether a tree's content can be estimated: mapper cells only

A family of spans fits one tree exactly when no two of them cross. The pairs below are
overlapping spans, two rows or longer, of two different participants; the last column is the
range of the ratio when one participant at a time is left out.

| Cell | Overlapping pairs | Share crossing | Ratio to free placement | Leave one out |
|---|---|---|---|---|
| Sherlock, mapper | 3,209 | 0.30 | 0.89 | 0.86 to 0.90 |
| FilmFestival, mapper | 3,122 | 0.45 | 0.88 | 0.85 to 0.89 |

Spans of different participants cross almost as often as freely placed spans of the same
lengths would. One tree shared by all participants does not fit.

The boundary profile gives each boundary the share of touching spans that do not bridge it.
The table gives its rank agreement between two halves of the participants, that value stepped
up to the full group (Spearman-Brown), and the same agreement after every span is moved to a
random place in its film:

| Cell | Split-half | Stepped up | Null mean | Null 97.5% |
|---|---|---|---|---|
| Sherlock, mapper | 0.36 | 0.53 | 0.04 | 0.09 |
| FilmFestival, mapper | 0.35 | 0.52 | 0.05 | 0.10 |

Which boundaries are bridged is shared across participants well above the null, and modestly
in size with six participants. The content of a boundary hierarchy is therefore estimable in
principle, from this source and subject to the caution in section 3.

### Agreement between the two FilmFestival sources

On the 1,425 units that both sources place in the same film, the human coding and the mapper
agree on which units refer to more than one scene with kappa 0.44 (both 175, human only 66,
mapper only 213, neither 971).

## Limits

- **Tuning side only.** Six Sherlock and eight FilmFestival participants. No record of a
  checking or reserved participant was parsed.
- **The best cell is unmeasured.** The Sherlock human coding is the only source here that is
  human, finer than a scene and coded as a span, and the stop rule left its measures 2 to 4
  uncomputed.
- **The mapper's rows are citations.** At most three per unit, and the bundle's own note says a
  citation is not evidence that the row supports the claim. Sections 2 to 4 inherit this.
- **Sherlock's two sources use different recall units** (the coders' utterances against the
  supplied units), so their counts are not unit-for-unit comparable.
- **The tree's values are the paper's**, branching 4 and depth 4, not fitted here.
- **Left out, and counted in the receipt:** 4 Sherlock mapper units cite rows in both parts and
  16 cite none; 255 FilmFestival reference rows name no scene and 2 name the cartoon; 123
  FilmFestival mapper units cite no row.
- **The placement null** keeps span lengths and moves each span uniformly within its film. It
  does not keep the fact that some stretches of a film are recalled more than others.
