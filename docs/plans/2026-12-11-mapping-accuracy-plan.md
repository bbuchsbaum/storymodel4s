# Mapping accuracy plan (2026-12-11)

The owner asked on 2026-12-11 for a plan to raise the accuracy of the recall-to-film scene
mapper so that milestone 1 ships a mapper that is immediately usable in research, with little
manual review, and any review focal and targeted. This plan was revised after an outside review
of its first draft the same day. It runs beside milestone 1 and does not change that
milestone's exit test.

The [cross-film proposal](2026-12-12-cross-film-mapping.md) describes how to turn the
results of steps 3 and 4 into one candidate before step 6. The adoption rule below stands.

## Where the mapper stands

The incumbent is the v2 Opus prompt (`tools/sherlock_mapper/map_llm.py`, `SYSTEM_V2`) replayed
in the preview packs. On Sherlock development (10 scored participants, 1,499 eligible units;
gold is Chen et al.'s 50-scene recall coding, one scene at each unit's onset):

| Measure | Pooled | Participant average |
|---|---|---|
| Exact narrative scene | 81.39% (1,220/1,499) | 79.20% |
| Within one scene | 92.33% (1,384/1,499) | 90.69% |
| Span-aware (any gold scene inside the unit) | 85.46% | 85.28% |

What the 279 development errors look like:

- 164 (58.8%) are one scene away; the mapper is later than gold 174 times and earlier 105.
- 78 fall on the 142 units whose span covers more than one gold scene.
- Agreement falls near scene boundaries in the participant's recall recording: 68% when the
  unit's onset is within 1.5 s of a gold boundary, 91% beyond 20 s.
- Scene 31: 48 gold occurrences across seven people, 35 missed (20 to scene 30, 14 to 33, one
  to 32). The mapper chose 31 only 14 times, 13 correctly. A blanket shift toward earlier
  scenes would move the largest group the wrong way; this warrants a source and timing audit.
- Raw confidence ranks correctness with AUROC 0.728; the probability the mapper gives its
  chosen scene among its alternatives ranks it with AUROC 0.751.
  415 of 448 predictions at confidence 0.9 or more are correct (29.9% of units).
- Below confidence 0.8 there are 431 units, 159 of them wrong; gold is in the mapper's own top
  three for 97 of those errors, so a perfect top-three reranker there caps at +6.47 pooled
  points.

FilmFestival first-session referent agreement in the full transfer run is 86.9%
(2,029/2,335, 15 people). The outside review reports the preview pack's first sessions at
87.8% (1,318/1,501); that figure is the review's and has not been re-derived here.

Tried before and not repeated here: an order prior lowered participant-average exact agreement
(`docs/plans/2026-11-08-sherlock-mapper-plan.md`). The outside review reports that an offline
majority over three historical outputs corrected 10 assignments and broke 6 (not re-derived
here).

## Data and their roles

- **Development (split into tuning and checking sides below):** Sherlock development (NN03-08, 11,
  13, 15-17; NN05 has no gold) and FilmFestival (all 20 participants since the owner's release of
  2026-12-11; scene gold exists for 19 sessions).
- **Checking side:** each dataset's participants are split once by a hash recorded in the
  harness, keeping each person's sessions together. The incumbent prompt and the error
  figures above were made on all development participants, so the checking side is not
  unseen: step 6 is a guard against selecting on noise, not a held-out test. From here on,
  prompt edits, further error reading, step 2's comparison and any owner review use the tuning
  side only, and the checking side is scored once, for one frozen challenger and the
  incumbent.
- **Not used:** the six reserved Sherlock participants (see the exposure note) and the Friends
  test side, which stays sealed for the roadmap's joint evaluation. If that evaluation is to
  show improvement, both the incumbent and the challenger are frozen and scored in the same
  opening.

## Exposure of the reserved Sherlock participants

The six participants reserved in `data/study/recall-to-video/partition.json` (NN01, 02, 09, 10,
12, 14) were mapped in November, and five with usable gold were scored once under
`docs/plans/2026-11-08-untouched-read-protocol.md`. That result stands for its frozen mapper.

On 2026-12-11, a scratch analysis requested for this plan read those five participants' saved
outputs, gold and frozen unit timings, and computed: re-scored exact agreement; error distance
classes and direction; span-aware and multi-scene agreement; narrative-versus-referent and referent
agreement; accuracy on short gold intervals; per-scene error counts and confusion pairs; whether
errors match the adjacent gold interval; accuracy by confidence band; ceilings (either field,
span-aware, within one); distance to gold boundaries; alternative coverage; confidence ranking and
selective accuracy; participant summaries; and a positional baseline (exact and within one) by film
time and scene index. No recall text was shown. For any revised mapper these participants are
therefore previously evaluated and subsequently inspected. Their figures are not used for any
development decision, and they cannot support a held-out claim about a revised mapper.

## Steps

1. **One scorer for both studies.** Extend the existing tools rather than add a third: the
   Sherlock cross-format row join (`tools/agentmapping/compare_sherlock.py`) and
   `tools/filmfestival/ff_score.py`, which already reads bundles. Both accept a declared cohort,
   require every expected row exactly once and report exclusions, omissions and failures. They
   report exact, within-one, span-aware and the scene-set measures below, participant-average
   and pooled changes and each participant's change, and accuracy at fixed coverage with a
   stated tie rule and observed correctness by score band.
2. **A second reading of the same recalls, before any owner coding.** Musz and Chen (2022,
   Communications Biology) assigned start and end movie microsegments to individual utterances
   of these Sherlock recalls (single annotator). Obtain their public coding, match development
   utterances to the project's units keeping ambiguous joins, and compare the two codings
   around scenes 30, 31 and 33 and at boundary-near onsets. This tells us whether the errors
   are the mapper's or the coding convention's.
3. **Experiment A: onset and span.** Ask for the narrative scene at the unit's opening clause,
   the words that support it, and a separate scene where the speaker moves on or refers
   elsewhere; keep revisits and non-contiguous references. Score onset agreement as before; for
   multi-scene output score endpoints or the scene set and report excess scenes, so a broad
   answer cannot earn overlap credit cheaply.
4. **Experiment B: a second look at uncertain units.** Re-ask units below confidence 0.8 (on all
   development, 431 units: 159 wrong, 272 right; the tuning side holds about half). Give the second
   reader the opening clause and the distinguishing source rows of each candidate, and let it keep
   the original answer or say the evidence is insufficient. Count corrections and regressions
   separately. On all development, reaching 85% pooled exact would need 55 net corrections; the
   tuning-side target is the same rate on its own units. It is a target, not a forecast.
5. **Owner review, only if steps 2-4 leave a question the owner's judgement can settle.** A
   small pilot first. Mix disagreements with randomly sampled agreements, ask for the opening
   scene before showing candidates, and allow "both", "neither" and "unclear".
6. **Freeze and compare once.** Build one challenger from what helped on the tuning side.
   Score it against the incumbent on the checking side with fresh caches and matched runs of
   both, on Sherlock and FilmFestival. Adopt it only if, on both datasets, participant-average
   exact agreement rises by at least one point, no more than one checking participant gets
   worse, and pooled accuracy at 50% and 80% coverage does not fall by more than one point.
   With about five Sherlock checking participants, a participant-level bootstrap or sign test
   is reported as a decision aid, not as a 95% guarantee. Coverage ranks units by the chosen
   scene's probability among the mapper's alternatives (for a multi-scene answer, its
   onset scene's), ties broken by recall order. Experiment B's threshold uses the raw
   confidence the incumbent reports.
7. **Ship.** If adopted, rerun Sherlock and all 20 FilmFestival participants live with the
   challenger, rebuild milestone 1's packs from it, and write an evidence record with counts
   and hashes only. If not, milestone 1 ships the incumbent and the record says why.

## Limits

Every figure above is development evidence on data the mapper's prompt was written against.
No step here makes a held-out accuracy claim. The Sherlock preview receipt records 34 prompts
for the development run; run times and the size of any gain are planning assumptions.
