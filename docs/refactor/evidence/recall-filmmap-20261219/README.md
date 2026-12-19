# Recall trees, part 3: recall-blind film extents for the beyond-length test

**Date:** 2026-12-19. **Ticket:** Mote `bd-01MA805857ESJFW06CCW42NG2S`.
**Status:** experimental. **Follows:**
[recall-nodes-20261219](../recall-nodes-20261219/README.md) (PR 44).
**Code:** [`recall-trees`](../../../../tools/case-studies/recall-trees/README.md)
(`film_map_input.py`, `filmmap.py`, `prompts/film_map.txt`). **Receipt:**
[`receipt.json`](receipt.json) (codes, numbers and SHA-256 hashes only).

Only the six tuning participants (NN03, 05, 06, 07, 13, 16) and the P1 scaffold are used.

## Question

Do people agree on which episodes they tell at more length, or less, than the episode's film
length predicts? PR 44 measured this as *residual consistency*: each person's log word share
per episode is regressed on log film extent, and the residuals are correlated across people
(mean pairwise Spearman). It left the answer "not established", because every extent it had
was chosen from recall, and an extent error shared by everyone makes residuals agree by itself.

## Method

**Recall-blind extents.** Two agents (Claude Opus 5.5, fresh contexts, run in parallel) each
placed every P1 episode in the film. Each saw only the 35 episode lines of the P1 codebook
(title and cue words) and the Musz & Chen film annotation (1,000 segments with descriptions,
location and characters), and was told not to open any other file. The prompt is
[`prompts/film_map.txt`](../../../../tools/case-studies/recall-trees/prompts/film_map.txt). An
episode's extent is the summed duration of its segments as a fraction of the film (2,959 s).

Four extents are tested:

- **AB**: the geometric mean of the two mappers' extents (primary);
- **A**, **B**: each mapper alone;
- **Scene**: a deliberately coarser, still recall-blind definition, the whole Musz & Chen
  scenes that either mapper's segments touch.

**Mapping-error null.** A recall-blind extent still has error, and that error is still shared.
The null (`filmmap.null_model`) treats each mapped log extent as the true one plus error of SD
tau. It draws true extents given the mapped ones, generates each person's log shares from the
true extents with that person's disattenuated slope and own noise, and refits residuals on
the mapped extents, as for the data. Only mapping error links people under this null. Tau is
estimated from the two mappers' disagreement, SD(log A − log B) / √2, and the null is then
repeated at larger tau to find where it would explain the observed agreement. On invented
studies (`test_filmmap.py`) the within-person shuffle null gives over 40% false positives under
shared mapping error; this null does not, and it still detects a real shared residual. In a
regime like the data (35 episodes, one mapper, reliability about 0.7) its size is about 7% at a
nominal 5% and 3% at a nominal 1%, measured over 200 invented studies, so it is mildly liberal.
The margins below are therefore given at both levels, and the 1% one is the one to quote.

## Results

**The mappers agree almost exactly.** All 35 episodes were placed by both, none as absent and
none at low confidence. Log-extent Spearman is 0.99, the median segment Jaccard is 1.00, and
the estimated tau is 0.10. For scale, the SD of log extent across episodes is 0.71.

**The recall-derived extents of PR 44 were noisy.** Against the blind AB extents, PR 44's scene
extent has Spearman 0.75 and its span extent 0.79. Both move an episode's log length, relative
to the others, by an SD of about 0.5 (0.50 and 0.53). The scene-snapped extent differs from AB
by 0.56. Per-person slopes are steeper on blind extents (0.36–0.86, against 0.23–0.65 in PR
44), as expected if the recall-derived extents were attenuated by error.

**Residual consistency on blind extents:**

| Extent | Consistency | Shuffle null | Drop one episode | Slopes | Fails at tau (0.01 / 0.05) |
|---|---|---|---|---|---|
| AB | 0.37 | 0.00 | 0.28–0.40 | 0.36–0.86 | 0.40 / 0.45 |
| A | 0.34 | 0.00 | 0.28–0.37 | 0.39–0.88 | 0.35 / 0.40 |
| B | 0.39 | 0.00 | 0.30–0.41 | 0.33–0.83 | 0.45 / 0.45 |
| Scene | 0.44 | 0.00 | 0.38–0.46 | 0.19–0.54 | not reached / not reached |

*Drop one episode* is the range of the statistic with each episode left out in turn (removing
E3 lowers it most in every variant). *Slopes* are the per-person log–log slopes of word share
on extent. *Fails at tau* is the smallest tau tried at which the mapping-error null's p exceeds
0.01, then 0.05 (tried: the estimate, then 0.20 to 0.50 in steps of 0.05). The shuffle null's
p is 0.001 in every row. Fitting a quadratic or cubic in log extent instead of a line leaves
the statistic about where it is (AB 0.37 and 0.38, Scene 0.43 and 0.40; checked by the
reviewer), so a shared curved length effect does not explain it.

**Mapping-error null, mean (p), by tau:**

| Extent | tau 0.10 | tau 0.30 | tau 0.35 | tau 0.40 | tau 0.45 | tau 0.50 |
|---|---|---|---|---|---|---|
| AB | 0.01 (0.001) | 0.11 (0.001) | 0.16 (0.006) | 0.22 (0.050) | 0.31 (0.250) | 0.41 (0.710) |
| A | 0.01 (0.001) | 0.12 (0.004) | 0.18 (0.028) | 0.25 (0.143) | 0.34 (0.513) | 0.46 (0.907) |
| B | 0.00 (0.001) | 0.09 (0.001) | 0.13 (0.002) | 0.18 (0.008) | 0.26 (0.077) | 0.34 (0.307) |
| Scene | 0.00 (0.001) | 0.03 (0.001) | 0.04 (0.001) | 0.05 (0.001) | 0.08 (0.001) | 0.10 (0.001) |

## Verdict

**Supported on these extents, with a modest margin.** On recall-blind extents, the six tuning
participants agree on which episodes they tell at more or less length than film length
predicts: residual consistency 0.37 (0.28–0.40 dropping any one episode), against a null of
0.01 at the mappers' estimated error. A shared error in the mapped log extents would explain it
once its SD reaches about 0.40 (0.35–0.45 across the single-mapper and combined extents), that
is, an episode's length wrong by a factor of about 1.5.

That margin should be judged against how much reasonable extent definitions differ, not
against the two mappers' disagreement, which only measures two runs of one model. The
recall-derived extents of PR 44 and the scene-snapped one differ from AB by a log-diff SD of
0.50–0.56. Split evenly between two definitions, that is about 0.35–0.40 each, right at the
margin. So the result holds for the fine film mapping used here, and a shared error of
definition as large as those between definitions would roughly explain it. The scene-snapped
variant (0.44, never reached by the null) is not independent protection, because it is built
from the same mapper ranges.

Limits:

- **Shared misreadings.** Both mappers are the same model reading the same annotation, so
  errors they share are invisible to the tau estimate.
- **Blindness rests on instruction.** The mappers saw an input holding only the 35 episode
  lines (and 7 act lines) and the film annotation, but they ran with file access beside the
  recall data, and no transcripts or tool logs were kept. Mapper A's file was written 25
  seconds after mapper B's; the two differ on 16 of 35 lines. Running mappers in a directory
  holding only the input, with their tool logs hashed into the receipt, would close this.
- **Prior knowledge.** The model may know "A Study in Pink" and its memorable moments; the
  prompt only asks it to ignore them.
- **Recall-defined episodes.** The P1 episodes and their cue words were written from all 17
  recalls, the checking and reserved participants included (no number here is computed on
  them). "Film length" is the length of what the codebook names. A recall-free segmentation of
  the film would be a stronger test.
- **LLM labels.** Every utterance's episode code comes from an LLM coder; no human coded these
  recalls against the scaffold.
- **Scope.** Six people, one scaffold (P2's episodes were not mapped), one film. The episodes
  that are over- and under-told were read in chat and are not recorded here.
