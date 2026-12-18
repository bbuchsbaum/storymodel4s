# Do recall spans nest? Sherlock human coding, tuning side, 2026-12-18

Ticket `bd-01MA5GM131DV0MX7XCFXJ8XBVF`, a one-day side ticket off the milestone path. It follows
the recall granularity pass (`docs/refactor/evidence/recall-granularity-20261218/`). This
directory holds ids, counts and statistics only. No recall, utterance or annotation text is
here or in the run's output.

## The question

The granularity pass could not say whether the content of a recall tree can be estimated. Its
only spans finer than a scene and coded by people were left unanalysed by its stop rule. This
ticket asks one thing of those spans:

Do different people's recall units nest as the nodes of one shared tree would, beyond what
shared starting and stopping places alone produce?

If they do, the content of a tree can be estimated from span coding. If they do not, a profile
of boundaries is all these records support.

## The test, fixed before the first run

The ticket's body and its note of 2026-12-18 fixed everything in this section before the code
was run on any record. The code is `tools/case-studies/recall-granularity/nesting.py`. It
and this section were committed before the first run; the results section names that commit.

**Records.** Musz and Chen (2022) coded a start and an end segment for each recall utterance.
The six Sherlock tuning participants enter, over the two movie parts. Units typed precise or
summary enter. Within a participant and part, identical spans count once. Only spans of two or
more segments enter: a one-segment span is forced by the grain and can neither nest nor cross.

**Known beforehand.** For these records: unit counts per participant and part, type counts,
the share of one-segment extents (0.52) and the segments covered. No length distribution,
crossing, nesting or boundary statistic of this source had been computed. From other sources:
the mapper-cited results of the granularity pass, and the summary figures of a separate
exploratory session that built trees with a language model.

**Two measures.**

- **N1, crossing between participants.** Among overlapping spans of two different
  participants in one part: the crossings, divided by the number expected for spans of those
  lengths at a random offset. Spans that are nodes of one tree never cross, so one shared tree
  gives 0.
- **N2, held-out edge over interior.** For each participant, the strength of every boundary
  is estimated from the other five: of their spans touching the boundary, the share that end
  there, as (ends + 1) / (touching + 2). A span of the held-out participant scores the share
  of its (edge, interior boundary) pairs in which the edge is the stronger, a tie counting one
  half. A part's start and end count as stronger than any boundary. N2 is the mean over
  participants of each participant's mean score. A tree's nodes score 1.

**Three references.** Each moves one participant's spans at a time, keeps their lengths, and
judges them against the other five as recorded. 200 draws each.

- **Free.** A span moves to any start in its part.
- **Flat.** A span moves only to a start at which each of its two edges is shared with exactly
  as many other participants as its real edge is. This keeps how popular each span's edges
  are and frees what the span contains. It is the reference the rule uses.
- **Flat with scenes.** Flat, and the span keeps its number of scene boundaries inside it. It
  says whether nesting goes beyond the annotated scenes.

**The rule.** A participant passes N1 when their recorded crossing ratio is below the 2.5th
percentile of their own draws, and passes N2 when their recorded mean score is above the
97.5th.

| Outcome | When |
|---|---|
| Shown | At least five of the six pass N1 and at least five pass N2 |
| Not shown | At most one passes N1 and at most one passes N2 |
| Mixed | Anything else; reported without a claim |
| Not computable | Fewer than five can be tested on a measure |
| Not measurable | A part with fewer than four participants holding ten or more entering spans, or fewer than 200 overlapping pairs in all; nothing else is computed |
| Reference too tight | The median number of qualifying starts per span is under 5; this voids a "not shown" or a "mixed", not a "shown" |

**Controls.** Simulated datasets with a known answer, built from the records' own spans: 20 of
each, each judged by the rule with 100 draws.

| Control | What it is | A sound rule says |
|---|---|---|
| tree | One random binary tree per part, shared by all; each span becomes the node of its length nearest its own place | Shown |
| noisy-tree | The same, then each edge moves by one segment with probability 0.2 | Shown, if the test has the power |
| separate-trees | A separate random tree for each participant, which is what the random tree model assumes | Not shown |
| flat | One draw of the flat reference | Not shown |
| edges | Each span placed in proportion to how used its new edges are in the records | Not shown |
| tree-edges | The same from a shared-tree dataset: edges as shared as a tree's, nothing nests | Not shown |

A "not shown" on the records counts as uninformative if the rule returns Shown on fewer than
16 of the 20 tree datasets. A "shown" counts as unreliable if it returns Shown on more than 2
of the 20 datasets of any of the three flat controls.

**Size.** N1 over the flat reference's mean (1 is a flat profile, 0 a shared tree), and where
N2 sits between the flat reference's mean and the tree control's mean.

**Reported without a verdict.** N1 and N2 per part. The share of held-out spans whose two
edges are both stronger than everything inside. How well full-group strength separates scene
boundaries from the rest. Split-half agreement of the strength profile within each part,
against free placement. Everything again with all four coded types.

**Stated limits of the test.** The references move each span on its own, though one
participant's spans may hang together. They treat places with equal sharing counts as
interchangeable, though some are more used. Both let a single participant pass somewhat too
often; the count rule and the flat controls are there for that.

### The design on invented spans

`python3 tools/case-studies/recall-granularity/nesting_design_check.py SPANS` reads no record.
It invents spans crowded into a few stretches of two parts the size of Sherlock's, builds each
control from them, and applies the rule. Outcomes over 20 datasets per control:

| Control | 35 spans per participant and part | 20 spans |
|---|---|---|
| tree | 20 shown | 20 shown |
| noisy-tree | 20 shown | 9 shown, 11 mixed |
| separate-trees | 20 not shown | 20 not shown |
| flat | 19 not shown, 1 mixed | 20 not shown |
| edges | 20 not shown | 20 not shown |
| tree-edges | 19 not shown, 1 mixed | 19 not shown, 1 mixed |

So the rule finds a shared tree, does not fire on shared edges without nesting, and loses
power on a noisy tree when spans are few: there N2 is the weaker test (4.1 of 6 participants
pass it at 20 spans, against 5.6 for N1), and a "mixed" is weak evidence either way.

## Results

Nothing above this heading was changed after the first run. What it leaves unsaid, and two
descriptions in it that need correcting, are listed under "Notes on the fixed text" below.

### Outcome

**Mixed.** Against the flat reference all six participants pass N1 and three of six pass N2.
By the rule that is neither "shown" nor "not shown", and no claim about nesting is made either
way.

What was measured, and what the simulated datasets allow. The last four points rest on outputs
added after the first run and are exploratory.

- **Crossings are fewer than the flat reference gives, for all six participants.** Coded spans
  of different participants cross at 0.46 of the chance rate. The flat reference gives 0.67
  and free placement 1.00.
- **Held-out boundary strength is above the flat reference for three of six.** N2 is 0.75
  against 0.69.
- **An exact shared tree is excluded, and one with a quarter of its span edges off by a
  segment is unlikely.** 217 pairs cross, and a tree's nodes never do. With a quarter of the
  edges off, a simulated shared tree is called shown in 19 of 20 datasets.
- **A noisier shared tree is not excluded.** With a third of the edges off, 2 of 20 datasets
  come out mixed. With about four in ten off, 12 of 20 do, as the records do.
- **A flat profile is not excluded either.** The rule says mixed on 13 of the 60 flat
  datasets. In none of them do more than 2 participants pass a measure, against 6 and 3 here.
- **Neither simulated account matches the records.** The records hold 116 identical pairs of
  spans. A noisy tree with their crossing rate holds about 70, and the flat controls 42 to 67.

### What was run

    python3 tools/case-studies/recall-granularity/run_nesting.py \
        --data "$(bash tools/data-root.sh)" --out NEW_DIRECTORY

| Run at | What it is |
|---|---|
| `182494a9a` | The first run. That commit holds the fixed test and was made at 21:48:31 UTC. The run's results file was written at 21:49:06 UTC; a run then took about 25 seconds. |
| `de13063aa` | Adds one output: how many participants passed in each simulated control dataset. |
| `5f3a3acfe` | Adds a second: overlapping pairs split into identical spans, one span properly inside another, and crossing. |
| `61c161853` | After a cold review of `5fc1eb06a`: the shared-tree control at four more noise levels, and the rule with ten other seeds. It also stops rounding down halved pair counts in a reference's draws. |
| `6c142d2c9` | After a second review, of `83c05d2f1`: counts the span edges each noise level really moves. |

The last four runs add outputs after the first, with its outcome in view. No measure,
reference, control, threshold or rule changed, and no added output enters the rule. All 833
values of the first run come back unchanged in every later run, apart from the commit id.
Between the third and fourth runs the only other values that change are the 18 mean pair
counts of the references, by about a quarter of a pair each. The fifth run changes no earlier
value.

File times cannot show that no earlier run was made. None was: before the fixing commit the
code had been run on invented spans only (`nesting_design_check.py`). That rests on the working
session's own account.

`receipt.json` is the fifth run's `results.json`, byte for byte. It names the commit, the six
participants, and the SHA-256 of the two files read. The directory's 224 unit tests run with
`bash tools/ci/python-tool-tests.sh tools/case-studies/recall-granularity`; the hosted check
does not run them.

### What entered

Of the 980 units typed precise or summary that refer to the film, 444 spans enter: distinct
within a participant and part, and two segments or longer. Each participant holds between 22
and 69 of them in a part, so the dataset is measurable (1,147 overlapping pairs).

| Segments | 2 | 3-5 | 6-10 | 11-20 | Over 20 |
|---|---|---|---|---|---|
| Spans | 159 | 132 | 79 | 44 | 30 |

The mean length is 6.86 segments and the longest span has 73.

### The two measures

A reference's value is the mean of its 200 draws. A control's value is the mean over its 20
simulated datasets.

| | Records | Free | Flat | Flat with scenes | Shared tree | Noisy tree | Separate trees |
|---|---|---|---|---|---|---|---|
| N1 | 0.46 | 1.00 | 0.67 | 0.58 | 0.00 | 0.29 | 0.98 |
| N2 | 0.75 | 0.49 | 0.69 | 0.71 | 0.90 | 0.79 | 0.49 |

N1 counts 217 crossings among 1,147 overlapping pairs, where 470.0 are expected at a random
offset. The other 930 pairs do not cross.

Participants passing, of six:

| Reference | N1 | N2 | Outcome |
|---|---|---|---|
| Flat (the rule) | 6 | 3 | mixed |
| Flat with scenes | 4 | 2 | mixed |
| Free (for comparison) | 6 | 6 | |

Each participant against their own flat draws:

| Participant | N1 | 2.5th percentile | Passes | N2 | 97.5th percentile | Passes |
|---|---|---|---|---|---|---|
| NN03 | 0.410 | 0.549 | yes | 0.772 | 0.774 | no |
| NN05 | 0.439 | 0.496 | yes | 0.789 | 0.780 | yes |
| NN06 | 0.471 | 0.559 | yes | 0.771 | 0.740 | yes |
| NN07 | 0.498 | 0.509 | yes | 0.728 | 0.760 | no |
| NN13 | 0.465 | 0.614 | yes | 0.717 | 0.666 | yes |
| NN16 | 0.492 | 0.579 | yes | 0.705 | 0.719 | no |

The flat reference is not a dataset that is flat throughout. It holds five participants as
recorded and moves the sixth, and a moved span often has few places to go: 12 qualifying
starts at the median, and 11% of spans have only their own. With scenes the median is 7.5.

**Size.** Two scales, and they differ.

- From the flat reference, the scale fixed in advance: N1 is 0.69 of its mean, so 0.31 of the
  way to a shared tree, and N2 is 0.25 of the way from its mean to the tree control's.
- From the flat control, which is flat throughout (N1 0.78, N2 0.64): 0.41 of the way on
  both.

With scenes held as well, N1 is 0.79 of the reference's mean.

### The controls

Built from the records' own 444 spans. The last two columns are means over the 20 datasets.

| Control | Shown | Mixed | Not shown | Passing N1 | Passing N2 | N1 | N2 |
|---|---|---|---|---|---|---|---|
| tree | 20 | 0 | 0 | 6 in every dataset | 6 in every dataset | 0.00 | 0.90 |
| noisy-tree | 20 | 0 | 0 | 6 in every dataset | 5 or 6 | 0.29 | 0.79 |
| separate-trees | 0 | 0 | 20 | 0 in every dataset | 0 in every dataset | 0.98 | 0.49 |
| flat | 0 | 1 | 19 | at most 2 | at most 1 | 0.78 | 0.64 |
| edges | 0 | 4 | 16 | at most 2 | at most 1 | 0.86 | 0.63 |
| tree-edges | 0 | 8 | 12 | at most 2 | at most 2 | 0.79 | 0.67 |

- **The rule has the power at the fixed noise level.** It finds a shared tree, and one with
  about a sixth of its edges off by one segment, every time at this size. So the records are
  not a shared tree with that little noise.
- **The rule does not fire on shared edges.** It returns Shown on none of the 60 flat
  datasets, so a "shown" would have been reliable.
- **A "mixed" is common without any nesting**: 13 of the 60 flat datasets. The pass counts in
  those datasets come from the output added after the first run.

### A shared tree with more noise

Added after the two reviews; no verdict. The fixed test has one noise level, so on its own it
excludes a shared tree only at that level.

A noise level is the chance that a move of each edge of a span is tried, one segment either
way. A move that would leave the part or bring a span under two segments is refused, and 36%
of the spans are two segments long, so fewer edges move than are tried. The second column
counts them. It is a separate count, on 20 trees of its own a level (17,760 edges), and is
good to about 0.01.

Each row is 20 simulated datasets judged with 100 draws; the pass and pair columns are means.

| Chance a move is tried | Share of edges moved | Shown | Mixed | N1 | N2 | Passing N1 | Passing N2 | Identical pairs | Crossing pairs |
|---|---|---|---|---|---|---|---|---|---|
| 0 (the tree control) | 0 | 20 | 0 | 0.00 | 0.90 | 6.0 | 6.0 | 189.7 | 0.0 |
| 0.2 (the noisy-tree control) | 0.17 | 20 | 0 | 0.29 | 0.79 | 6.0 | 5.95 | 110.4 | 129.8 |
| 0.3 | 0.25 | 19 | 1 | 0.38 | 0.75 | 6.0 | 5.8 | 86.5 | 180.0 |
| 0.4 | 0.33 | 18 | 2 | 0.47 | 0.71 | 6.0 | 5.4 | 70.2 | 229.3 |
| 0.5 | 0.42 | 8 | 12 | 0.53 | 0.68 | 5.9 | 4.3 | 57.1 | 265.8 |
| 0.7 | 0.59 | 3 | 17 | 0.61 | 0.64 | 5.9 | 3.0 | 45.2 | 313.4 |
| The records | | | mixed | 0.46 | 0.75 | 6 | 3 | 116 | 217 |

No level reproduces the records. Their crossing ratio is that of a tree with a third of its
edges moved, their N2 that of a quarter, and their count of identical pairs that of a sixth.
Their three or four passes on N2 lie between the last two rows. A participant passes N2
against the dataset's own flat reference, so the same N2 can pass in one dataset and fail in
another.

### Other seeds

Added after the review; no verdict. The rule was run on the records again with ten other
seeds for the 200 draws.

| Reference | N1 passes | N2 passes | Below on non-identical pairs | Outcome |
|---|---|---|---|---|
| Flat, the committed seed | 6 | 3 | 4 | mixed |
| Flat, ten other seeds | 6 in nine, 5 in one | 4 in seven, 3 in three | 5 in eight, 3 in one, 6 in one | mixed in all ten |
| With scenes, the committed seed | 4 | 2 | 2 | mixed |
| With scenes, ten other seeds | 4 in seven, 5 in three | 1 in all ten | 2 in six, 3 in four | mixed in all ten |

A participant close to a percentile passes with one seed and not with another, so every count
of participants in this document is good to about one. The outcome does not depend on the
seed.

### Identical spans and spans inside spans

Added after the first run; no verdict. A pair that does not cross is either one span coded
for two people or one span properly inside another. N1 counts both as not crossing.

| Overlapping pairs | Records | Flat | Flat with scenes | Free |
|---|---|---|---|---|
| Identical spans | 116 | 87.7 | 93.2 | 12.9 |
| One properly inside the other | 814 | 798.5 | 792.3 | 638.3 |
| Crossing | 217 | 320.7 | 272.4 | 368.0 |
| Crossing, as a share of pairs that are not identical | 0.21 | 0.29 | 0.26 | 0.37 |

- **Identical spans.** The records hold 116 identical pairs where the flat reference averages
  88. No spread was recorded for that count, so it is a description. Coders who map similar
  utterances onto the same range of segments would produce identical spans too.
- **Crossings with identical spans set aside.** Each participant's crossing share was compared
  with their own draws. Against the flat reference four of six fall below the 2.5th
  percentile at the committed seed, and five of six at eight of ten other seeds. With scenes
  held as well, two or three of six. Against free placement, six of six.
- **N2 with identical spans set aside is not in the receipt.** The review computed it with its
  own code, leaving spans identical to the scored span out of the strength estimate: 0.65
  against 0.64 for the flat reference, with one participant of six above their own draws. On
  that count about three quarters of N2's excess over the flat reference comes from spans that
  coincide exactly with another participant's.

### Reported without a verdict

- **Per part.** N1 is 0.44 in part a and 0.49 in part b. N2 is 0.75 in part a and 0.74 in
  part b. The flat reference gives 0.67 and 0.67 for N1, and 0.69 and 0.70 for N2.
- **Strict nodes.** Of 378 held-out spans whose boundaries are all measured, 143 (0.38) have
  both edges stronger than everything inside. The flat reference gives 0.31, free placement
  0.08.
- **Scenes.** Strength from all six separates annotated scene boundaries from the other
  boundaries with 0.90 in part a (25 scene boundaries among 469 measured) and 0.74 in part b
  (21 among 459). 0.5 is no separation. The coding was made against an annotation that lists
  scenes, so this is partly circular.
- **Agreement between halves.** Between halves of three participants, within parts, the
  strength profile agrees at 0.41. Free placement gives 0.00 (-0.07 to 0.07).
- **All four coded types.** 473 spans. N1 0.45, N2 0.76. Against the flat reference 6 pass N1
  and 4 pass N2: mixed. With scenes 5 and 3: mixed.

### What this says about estimating a tree's content

The test does not settle whether these coded spans come from one shared tree. It supports
three statements.

1. **Coded spans of different participants are not placed independently of one another.**
   Free placement and separate random trees both give N1 near 1 and N2 near 0.5; the records
   give 0.46 and 0.75. Any structure in the film would do that, and so would any habit of
   coding.
2. **An exact shared tree is excluded**: 217 pairs cross. A simulated one with a quarter of
   its span edges displaced by a segment is called shown in 19 of 20 datasets, and with a
   third displaced in 18 of 20, so a shared tree with that few edges displaced is unlikely.
3. **Between a flat profile of popular edges and a shared tree with about four in ten of its
   edges displaced, the rule's outcome does not choose.** The pass counts lean toward the
   tree: it gives 5.9 and 4.3 participants passing, against 6 and 3 or 4 here, and no flat
   dataset gives more than 2. Three things argue against leaning on that. Most of N2's excess
   over the flat reference is spans that coincide exactly. The flat reference pools starts
   and stops. And neither account reproduces how many spans the records share outright.

Statements 2 and 3 rest on the noise levels added after the first run, and are exploratory.

So a tree's content is not estimated here. What six people's coded spans do give is a graded
profile of boundary strength. Halves of the participants agree on it at 0.41, and it separates
the annotated scenes at 0.90 and 0.74. A tree read off that profile would be one way of drawing
it. It has not been shown to be a structure these records pick out over a flat segmentation
with graded boundaries.

**On the random tree model.** Its ensemble places boundaries at random, without reference to
the narrative. If each person's tree for one film is taken as a separate draw from it, their
spans are unrelated, which they are not. The authors do not claim that. They call the ensemble
a highly simplifying assumption about the trees that encode different narratives in the minds
of different people, and say a tree depends on the narrative as well as on the person (Zhong
et al., arXiv 2412.01806v3, page 3). So this result is not evidence against the paper. The
separate-trees control is also not the paper's construction: it is a uniform random binary
tree, with each span moved to the nearest node of its length.

### Notes on the fixed text

The text above "Results" is left as it stood. These points say what the ticket and the code at
`182494a9a` already fixed, or correct a description.

- **Unmeasured boundaries.** A boundary that none of the other five touches has no strength
  and is left out of a span's pairs. The ticket says so; the N2 paragraph does not. 23 of the
  444 spans get no score because too few of their boundaries are measured.
- **Shared edges.** An edge is shared with another participant when that participant has any
  span edge at the same position, a start or a stop.
- **Percentiles** are taken by linear interpolation over the draws.
- **The controls table says the random tree model assumes a separate tree for each
  participant.** That is too strong; see the paragraph on the model above.
- **Noise.** "With probability 0.2" is the chance that a move is tried. A move that would
  leave the part or bring a span under two segments is refused, so about a sixth of the edges
  move.

### Limits

- **Six participants, tuning side, one film in two parts.** This is development work on seen
  data.
- **The spans are coders' judgements.** They were made against the segment annotation, which
  lists scenes. Coding practice could produce shared edges, identical spans and nesting that
  recall does not have. The reference with scenes covers snapping to scenes only. Every
  statement here is about coded spans.
- **The flat reference pools starts and stops.** It keeps how many others share an edge, not
  whether they share it as a start or as a stop. Two overlapping spans with the same start
  never cross, so sharing on the same side lowers N1 by itself. The review tried a reference
  that keeps the two sides apart: its mean N1 was 0.57, and three or four participants passed
  N1. With a median of three qualifying starts it is too tight to judge by this document's
  own standard. A control of the review's, with spans placed by start popularity times stop
  popularity, did not fire the rule: 17 not shown, 3 mixed, at most 2 passing. So "fewer
  crossings than shared edges give" holds for the any-edge reading only.
- **The tree that is excluded is the simulated kind.** One random binary tree a part, with
  each span moved to the nearest node of its length. Exact, it gives 190 identical pairs
  against 116 in the records. A shared tree whose members seldom pick the same node was not
  simulated. N2 would probably have less power against it; that was not run.
- **Counts of participants are good to about one**, as the other seeds show.
- **Five outputs were added after the first run**: the pass counts in each control dataset,
  the split of pairs, the noise levels, the other seeds and the count of edges moved. What
  rests on them is exploratory.
- **Three numbers come from the review's own code and are not in the receipt**: N2 with
  identical spans set aside, the reference that keeps starts and stops apart, and the control
  placed by start and stop popularity. The review's scripts are kept outside the repository,
  under the data root at `study/recall-nesting/review-scripts-20261218/`.
- **The test's own limits**, stated above before the run. They are why a single participant's
  pass is weak and why the rule counts participants.
- **One strength estimate.** Other choices were not tried.
- **Not tested:** whether more participants would sharpen N2; other films; extents taken from
  a mapper.
