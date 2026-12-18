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

Not yet run. This section is written after the first run and changes nothing above.
