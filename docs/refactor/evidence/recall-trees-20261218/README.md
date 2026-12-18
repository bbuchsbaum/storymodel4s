# Recall trees over Sherlock recall: pooled scaffold against isolated trees

**Date:** 2026-12-18. **Ticket:** Mote `bd-01MA5K0HC0F9EYDYQW7BA9V0JH`.
**Status:** experimental.
**Code:** [`recall-trees`](../../../../tools/case-studies/recall-trees/README.md).
**Receipt:** [`receipt.json`](receipt.json) (numbers and SHA-256 hashes only; no recall text).

## Question

Can a hierarchical tree over a spoken recall be constructed reliably? Does pooling across the
17 Sherlock recalls ("borrowing strength") help? Each leaf is one human-segmented utterance
(Musz & Chen 2022; 3,452 utterances).

## Answer

- **Two independent constructions of the same recall agree well above a shape-preserving
  null, by both methods.** This is agreement between instances of one LLM, on six recalls for
  the isolated method. It is not human reliability.
- **No evidence that pooling helps reliability here.** Two independent agglomerative trees of
  one recall agreed somewhat more with each other than the two independent pooled codings did.
  The arms also differ in format, depth and blinding (see Limits), so this is not a clean test.
- **Pooling buys shared node identity.** Under a pooled scaffold, node A3 or E2 means the same
  story stretch for every person. Per-person node recall and compression can then be compared
  across people.
  - The owner ruled on 2026-12-18 to keep the scaffold as a coordinate system for that purpose.
  - It is not claimed as a reliability gain.
- **Recall shares structure across people without pooling.** Isolated trees put their top-level
  breaks at the same film points across people far more often than chance. This may partly
  reflect the film's own scene boundaries.

## Results

The pooled scaffolds have these sizes:

- P1 has 7 acts and 35 episodes, coded as 629 runs.
- P2 has 7 acts and 24 episodes, coded as 497 runs.

Every label set and tree passed the coverage checks.

**Agreement.** "Boundary rho" is the Spearman correlation of break strength between neighbouring
utterances. A break between two children of a node scores the node's size; neighbours inside
one leaf group are not separated and score 1. "Pair-distance rho" correlates the size of the
smallest common node over all utterance pairs. Each null cyclically relabels the second tree's
leaves, which keeps its shape and breaks its alignment.

| Pair | Participants | Boundary rho, mean (range) | Null | Pair-distance rho | Null |
|---|---|---|---|---|---|
| P1 ~ P2 | 17 | 0.73 (0.61–0.85) | −0.01 | 0.85 | 0.51 |
| P1 ~ P2 | tuning 6 | 0.73 (0.61–0.82) | −0.01 | 0.87 | 0.51 |
| Ia ~ Ib | tuning 6 | 0.82 (0.75–0.94) | −0.02 | 0.90 | 0.52 |
| P1 ~ Ia / Ib | tuning 6 | 0.56 / 0.58 | ≈0 | 0.78 / 0.75 | ≈0.51 |
| P2 ~ Ia / Ib | tuning 6 | 0.57 / 0.61 | ≈0 | 0.83 / 0.78 | ≈0.51 |

**Granularity-matched boundary F1** (tuning 6). Each tree contributes its k strongest
breaks, with k set by P1 for that participant: its number of top-level runs ("acts"; an act
interrupted by other speech counts again) or of leaf groups ("episodes"). A match tolerates one
utterance of offset. The null draws k breaks at random against the first tree, so pairs that
share a first tree share a null.

| Pair | Acts F1 (null) | Episodes F1 (null) |
|---|---|---|
| P1 ~ P2 | 0.73 (0.18) | 0.83 (0.51) |
| Ia ~ Ib | 0.80 (0.20) | 0.89 (0.54) |
| P1 ~ Ia / Ib | 0.60 / 0.53 (0.18) | 0.78 / 0.79 (0.51) |
| P2 ~ Ia / Ib | 0.67 / 0.66 (0.18) | 0.76 / 0.73 (0.50) |

**Other measures.**

- *P1 against P2 label agreement* (ARI over 17 participants): act 0.83, episode 0.79.
- *Scaffold validity against the human movie spans.*
  - P1: the Spearman of codebook order against median movie position is 0.998. 2.8% of
    utterances (82/2,912) lie far from their code's pooled range.
  - P2: the same Spearman is 0.995, with 2.9% (84/2,906) far from their code's range.
- *Movie validity* (tuning 6, mean): the Spearman of tree distance against the distance between
  utterances' movie midpoints is P1 0.53, P2 0.53, Ia 0.52, Ib 0.49.
- *Tree depth* (tuning 6, levels of grouped nodes, utterances not counted): pooled 2 by
  construction; isolated 3–4.
- *Shared breaks without pooling*: a top-level break of person A fell within 15 segments
  (about 45 s) of one of person B's in 0.52 of cases, against a null of 0.28. 57 of 60 ordered
  pairs were above their null.

## Limits

- **Reliability here is agreement between LLM coders**, not between human coders or with a
  human gold tree. One model (Claude Opus 5.5) built every tree. Agreement between instances of
  one model can overstate agreement between people.
- **P1 is not blind.** The main session derived the P1 scaffold, coded all 17 recalls, and also
  wrote the analysis. P2 and the isolated coders were separate agents with fresh contexts. Each
  was told not to open any other file.
- **The isolated arms cover only the six tuning participants**, so the comparison between
  pooling and isolation rests on six recalls.
- **The pooled and isolated arms differ in more than pooling.** They also differ in format
  (labels versus outline), depth and granularity. The matched F1 controls for granularity only.
- **Pair distance is the size of the smallest common node.** Two utterances inside one large
  flat group are therefore "farther apart" than two in different episodes of a small act. The
  pair-distance column and movie validity inherit this; the boundary measure does not.
- **The validity.py and shared.py numbers are printed, not stored in the receipt.** They come
  from running those scripts at this commit on the hashed files.
- **No human tree exists to validate against.** "Movie validity" checks only that tree distance
  tracks film distance, which any reasonable segmentation would do.
- **Exposure.** All 17 participants were coded, the checking and reserved sides included. By
  owner ruling on 2026-12-18, none of this informs mapper decisions on those sides.
