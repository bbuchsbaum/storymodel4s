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

Nothing above this heading was changed after the first run.

### Outcome

**Mixed.** Against the flat reference all six participants pass N1 and three of six pass N2.
By the rule that is neither "shown" nor "not shown", and no claim is made either way.

What the numbers under that outcome say:

- **People share structure.** Spans of different participants cross at 0.46 of the rate
  expected by chance. Separate trees for each participant, which the random tree model
  assumes, give 0.98.
- **Most of it is shared edges.** A flat profile of popular starting and stopping places, with
  nothing that nests, already gives 0.67.
- **There is some nesting beyond that.** It goes about a quarter to a third of the way from a
  flat profile to one shared tree, by either measure. All six participants show it on the
  fixed crossing measure, and four of six once identical spans are set aside.
- **The spans are not the nodes of one tree.** A shared tree with a fifth of its edges off by
  one segment would give 0.29, and the rule calls it shown 20 times in 20.
- **Which boundary outranks which is estimated weakly.** Strength estimated from five
  participants predicts the sixth's spans only a little better than edge popularity does.

### What was run

    python3 tools/case-studies/recall-granularity/run_nesting.py \
        --data "$(bash tools/data-root.sh)" --out NEW_DIRECTORY

| Run at | What it is |
|---|---|
| `182494a9a` | The first run. That commit holds the fixed test and was made at 21:48:31 UTC; the run started at 21:48:42 UTC. |
| `de13063aa` | Adds one output: how many participants passed in each simulated control dataset. |
| `5f3a3acfe` | Adds a second: overlapping pairs split into identical spans, one span properly inside another, and crossing. |

Both outputs were added after the first run, with its outcome in view, to read a "mixed"
against. No measure, reference, control, threshold or rule changed, and neither output enters
the rule. All 833 values of the first run come back unchanged in both later runs, apart from
the commit id.

`receipt.json` is the third run's `results.json`, byte for byte. It names the commit, the six
participants, and the SHA-256 of the two files read. The directory's 212 unit tests run with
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
offset. The other 930 pairs nest.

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

The flat reference left spans room to move: a span had 12 qualifying starts at the median,
and 11% of spans had only their own. With scenes the median was 7.5.

**Size.** N1 is 0.69 of the flat reference's mean, so 0.31 of the way from a flat profile to a
shared tree. N2 is 0.25 of the way from the flat reference's mean to the tree control's. With
scenes held as well, N1 is 0.79 of the reference's mean.

### The controls

Built from the records' own 444 spans.

| Control | Shown | Mixed | Not shown | Participants passing N1 | Participants passing N2 |
|---|---|---|---|---|---|
| tree | 20 | 0 | 0 | 6 in every dataset | 6 in every dataset |
| noisy-tree | 20 | 0 | 0 | 6 in every dataset | 5 or 6 |
| separate-trees | 0 | 0 | 20 | 0 in every dataset | 0 in every dataset |
| flat | 0 | 1 | 19 | at most 2 | at most 1 |
| edges | 0 | 4 | 16 | at most 2 | at most 1 |
| tree-edges | 0 | 8 | 12 | at most 2 | at most 2 |

- **The rule has the power.** It finds a shared tree, and a noisy one, every time at this
  size. So the records are not a shared tree with that little noise.
- **The rule does not fire on shared edges.** It returns Shown on none of the 60 flat
  datasets, so a "shown" would have been reliable.
- **A "mixed" is common without any nesting**: 13 of the 60 flat datasets. But in none of them
  do more than 2 of 6 participants pass either measure, where the records have 6 and 3. That
  comparison uses the output added after the first run.

### Identical spans and spans inside spans

Added after the first run; no verdict. A pair that does not cross is either one span coded
for two people or one span properly inside another. N1 counts both as nested.

| Overlapping pairs | Records | Flat | Flat with scenes | Free |
|---|---|---|---|---|
| Identical spans | 116 | 87.4 | 92.9 | 12.6 |
| One properly inside the other | 814 | 798.2 | 792.1 | 638.0 |
| Crossing | 217 | 320.4 | 272.1 | 367.8 |
| Crossing, as a share of pairs that are not identical | 0.21 | 0.29 | 0.26 | 0.37 |

- **People share whole units, not only edges.** The records hold 116 identical pairs where
  shared edges alone give 87.
- **Set identical spans aside and the nesting is weaker but still there.** Each participant's
  crossing share was compared with their own draws. Four of six fall below the 2.5th
  percentile of the flat reference, two of six with scenes held as well, and six of six
  against free placement.

### Reported without a verdict

- **Per part.** N1 is 0.44 in part a and 0.49 in part b; N2 is 0.75 in both. The flat
  reference gives 0.67 and 0.67 for N1, and 0.69 and 0.70 for N2.
- **Strict nodes.** Of 378 held-out spans whose boundaries are all measured, 143 (0.38) have
  both edges stronger than everything inside. The flat reference gives 0.31, free placement
  0.08.
- **Scenes.** Strength from all six separates annotated scene boundaries from the other
  boundaries with 0.90 in part a (25 scene boundaries among 469 measured) and 0.74 in part b
  (21 among 459). 0.5 is no separation.
- **Reliability of the profile.** Between halves of three participants, within parts, the
  strength profile agrees at 0.41. Free placement gives 0.00 (-0.07 to 0.07).
- **All four coded types.** 473 spans. N1 0.45, N2 0.76. Against the flat reference 6 pass N1
  and 4 pass N2: mixed. With scenes 5 and 3: mixed.

### What this says about estimating a tree's content

What six people's coded spans support is a graded profile of boundaries. It is fairly
reliable, it recovers the annotated scenes, and spans nest somewhat more than it alone
implies. They do not support a single tree whose nodes are people's recall units: a fifth of
overlapping pairs cross, and held-out strength gets a quarter of the way to what a tree would
give. The assumption that each person has an independent tree is the reading these records
speak against most plainly.

### Limits

- **Six participants, tuning side, one film in two parts.** This is development work on seen
  data.
- **The spans are coders' judgements.** They were made against the segment annotation, which
  lists scenes. Coding practice could produce shared edges and nesting that recall does not
  have. The reference with scenes covers snapping to scenes only.
- **The test's own limits**, stated above before the run. They are why a single participant's
  pass is weak and why the rule counts participants.
- **Two outputs were added after the first run**: the number of participants passing in each
  control dataset, and the split of pairs into identical, properly nested and crossing. What
  rests on them is exploratory.
- **One strength estimate, one noise level.** Other choices were not tried.
- **Not tested:** whether more participants would sharpen N2; other films; extents taken from
  a mapper.
