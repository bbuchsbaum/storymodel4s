# Recall trees, part 2: level-based tree distance and node measures on the pooled scaffold

**Date:** 2026-12-19. **Ticket:** Mote `bd-01MA79PCSJDEE309N9KBE5VS54`.
**Status:** experimental. **Follows:**
[recall-trees-20261218](../recall-trees-20261218/README.md) (PR 43).
**Code:** [`recall-trees`](../../../../tools/case-studies/recall-trees/README.md) (`trees.py`,
`compare.py`, `nodes.py`). **Receipt:** [`receipt.json`](receipt.json) (codes, numbers and
SHA-256 hashes only).

All node measures use only the six tuning participants (NN03, 05, 06, 07, 13, 16). The P1~P2
agreement row for all 17 repeats the PR 43 computation with the new metric added.

## 1. Level-based tree distance

PR 43 measured tree distance as the size of the smallest common node. Under that measure, two
utterances inside one large flat group count as farther apart than two in different episodes
of a small act. The new `level` metric orders pairs by depth instead:

- two utterances in one leaf group are closest;
- a deeper common node is closer;
- the root is farthest.

It is an ultrametric (tested).

**Result: it makes no practical difference.** Agreement, tuning six, mean:

| Pair | Size metric | Level metric | Null (size / level) |
|---|---|---|---|
| P1 ~ P2 | 0.87 | 0.87 | 0.51 / 0.50 |
| Ia ~ Ib | 0.90 | 0.90 | 0.52 / 0.51 |
| P1 ~ Ia / Ib | 0.78 / 0.75 | 0.77 / 0.75 | ≈0.50 |
| P2 ~ Ia / Ib | 0.83 / 0.78 | 0.82 / 0.77 | ≈0.50 |

Across all 17, P1 ~ P2 is 0.85 under both metrics.

Movie validity (tuning six, mean) moves by at most 0.01: P1 0.53, P2 0.53, Ia 0.52, Ib 0.49.
The PR 43 pair-distance numbers stand.

**Also fixed:** the boundary null in `compare.agree` scored shifted neighbours by the old size
rule, not by the break rule used for the observed profile. Every boundary rho and every null is
unchanged at two decimals: P1 ~ P2 0.73 (null −0.01), Ia ~ Ib 0.82 (null −0.02).

## 2. Node recall, compression and order

**Method.** Each tuning participant is placed on the pooled scaffold: P1 has 35 episodes, and
P2 (24 episodes) serves as the replication. For each person and episode, `nodes.py` measures:

- whether the episode was recalled;
- its words, as a share of the person's episode words (asides and bare-act summaries are left
  out of the denominator);
- the number of separate runs, where an aside alone does not start a new run;
- first-mention order.

**Film extent, two ways.** Both are computed leave one out: for each person, from the other
five participants' human-coded spans.

- *Scene* (primary): the film's own scenes (Musz & Chen, 50 scenes over 1,544 s) that hold at
  least 20% of the other people's utterance midpoints for the episode. Extent is the total
  scene duration. Recall picks the scenes, but their length comes from the film.
- *Span* (comparison): from the 10th percentile of the others' span starts to the 90th of their
  ends. This is the recalled film extent. It widens with how much of the film recall covered.

Two P1 episodes, each recalled by only one person, have no extent.

| | P1 scene | P1 span | P2 scene | P2 span |
|---|---|---|---|---|
| Episodes recalled per person | 22–35 | same | 17–24 | same |
| Order: Kendall tau, codebook vs first mention | 0.81–1.00 | same | 0.81–1.00 | same |
| Revisits per person | 1–13 | same | 0–12 | same |
| Recall rate vs extent (Spearman over episodes) | 0.11 | 0.09 | 0.32 | 0.36 |
| Words vs extent: per-person log–log slope | 0.23–0.65 | 0.26–0.53 | 0.39–0.78 | 0.31–0.63 |
| Recall consistency (null) | 1.91 (0.73) | same | 0.91 (0.48) | same |
| Share consistency (null) | 0.48 (0.00) | same | 0.50 (0.00) | same |
| Residual consistency (null) | 0.42 (0.00) | 0.34 (0.00) | 0.31 (0.00) | 0.26 (0.00) |

- *Recall consistency* is the variance across episodes of how many of the six recalled each.
  Its p is 0.001 on P1 and 0.006 on P2.
- *Share consistency* is the mean pairwise Spearman of word share over episodes both people
  recalled, with p ≤ 0.001.
- *Residual consistency* is the same statistic for each person's log share after regressing it
  on log extent, again with p ≤ 0.001.

Each null shuffles every person's values across their own episodes (1,000 shuffles).

**What it says.**

- **Recall is nearly chronological.** Revisits vary widely between people.
- **People recall largely the same episodes.** Whether an episode is recalled is only weakly
  related to its extent. That relation is also limited by a ceiling: 19 of the 35 P1 episodes
  were recalled by all six.
- **Words grow less than proportionally with extent** (slopes 0.2–0.8, where 1 would be
  proportional). Some of this may be attenuation from error in the extent.
- **Exploratory: people agree on which episodes they over-tell and under-tell beyond film
  length.**
  - The residual consistency is above its null under both extents and both scaffolds.
  - It is higher with the scene extent, which does not widen with recall, than with the span
    extent.
  - A review simulation produced 0.13–0.20 spurious residual consistency from a shared span
    misestimate alone. The observed values are above that. Shared error in choosing scenes
    could still inflate them, and nothing here bounds it.
  - Per-episode residuals are in the receipt under `node_residuals`. Reading the ignored
    codebook, the most over-told P1 episodes are plot-turning and deduction scenes, and the
    most under-told are scene-setting. That reading is an inference and is not receipted.

## Limits

- **Six people.** These are consistency statistics, not population estimates.
- **The coordinate system comes from the recalls it measures.**
  - The pooled codebook was derived from these same recalls, so its episodes are partly
    defined by what people talked about.
  - One LLM coder labelled everyone. Its habits in assigning ambiguous utterances are shared
    across people and can inflate recall, share and residual consistency.
  - P2 is a second LLM coder and does not remove that shared component. No human coded these
    nodes.
- **Extent is not independent of recall.** Even the scene extent depends on which scenes other
  people's utterances point to. Correlating share/extent ratios directly would be circular:
  `test_nodes.py` shows it finds "agreement" in pure noise. The residual test is calibrated only
  when extents are error-free.
- **Words measure how much is said, not what.** Detail and accuracy are not measured here.
- **Reserved and checking participants are excluded.** By owner ruling, none of this informs
  mapper decisions.
