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
| P2 ~ Ia / Ib | 0.83 / 0.78 | 0.83 / 0.77 | ≈0.50 |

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
- the words spent on it, as a share of the person's story words;
- the number of separate runs;
- first-mention order.

An episode's film extent comes from the other five participants' human-coded spans (leave one
out), so a person's own spans never set the length they are scored against. Two P1 episodes
had too few spans for an extent.

| | P1 (35 episodes) | P2 (24 episodes) |
|---|---|---|
| Episodes recalled per person | 22–35 | 17–24 |
| Order: Kendall tau, codebook vs first mention | 0.81–1.00 | 0.81–1.00 |
| Revisits per person | 1–13 | 1–12 |
| Recall rate vs film extent (Spearman over episodes) | 0.12 | 0.33 |
| Words vs film extent: per-person log–log slope | 0.17–0.46 | 0.28–0.64 |
| Recall consistency (null) | 1.91 (0.73), p ≤ 0.001 | 0.91 (0.48), p = 0.006 |
| Share consistency (null) | 0.48 (0.00), p ≤ 0.001 | 0.50 (0.00), p ≤ 0.001 |
| Residual consistency (null) | 0.40 (0.00), p ≤ 0.001 | 0.27 (0.00), p ≤ 0.001 |

- *Recall consistency* is the variance across episodes of how many of the six recalled each.
- *Share consistency* is the mean pairwise Spearman of word share over episodes both recalled.
- *Residual consistency* is the same for share beyond film length (below).

Each null shuffles every person's values across their own episodes (1,000 shuffles).

**What it says.**

- **Recall is nearly chronological.** Revisits vary widely, from 1 to 13 per person.
- **Which episodes get recalled is shared across people.** It depends only weakly on how long
  the episode runs on screen (Spearman 0.12 on P1, 0.33 on P2).
- **Recall compresses long episodes.** Words grow far less than proportionally with film
  length: the slopes run from 0.2 to 0.6, where 1 would be proportional.
- **People agree on which episodes they over-tell and under-tell, beyond film length.** Each
  person's log share was regressed on log extent, and the residuals correlate across people:
  0.40 on P1, replicated at 0.27 on P2.
  - Inference, from the ignored codebook: the over-told episodes are the plot-turning and
    deduction scenes, and the under-told ones are scene-setting.
  - Per-episode residuals are in the receipt under `node_residuals`.

## Limits

- **Six people.** These are consistency statistics, not population estimates.
- **The coding was done by an LLM.** P1 is the main session's own coding, and P2 is an
  independent agent's. P2 replicates the direction of every finding, but no human coded these
  nodes.
- **Shared extent error can inflate residual consistency.** Leave-one-out extents for one
  episode are built from largely the same five people. If an episode's extent is mis-estimated,
  everyone's residual shifts the same way, which could add some spurious consistency.
  - The upper bound comes from the raw share consistency, which has no extent in it: 0.48 and
    0.50.
  - Correlating the ratio share / extent directly would be circular. `test_nodes.py` shows it
    finds "agreement" in pure noise; the residual test does so only at the nominal rate.
- **Words measure how much is said, not what.** Detail and accuracy are not measured here.
- **Reserved and checking participants are excluded.** By owner ruling, none of this informs
  mapper decisions.
