# Opening scenes on Sherlock tuning recall

[Plan, step 3](../../../plans/2026-12-11-mapping-accuracy-plan.md) ·
[Second reader](../accuracy-second-20261211/README.md) · 2026-12-11

**Use the opening reader selectively in further development.** With the same 728 eligible
units from five tuning participants, replacing every answer gained five exact openings.
Replacing only answers for units spanning at least 20 seconds gained 19. The rule uses
elapsed time from the first word onset through the last word onset. It needs no scene
labels at prediction time. The gain is concentrated in two people.

This is an exploratory result. The incumbent is the saved v2 Opus run. Its model vintage
and batching may differ from the new run. No fresh matched incumbent was run. Neither the
checking side nor the reserved participants were scored. The incumbent remains in use.

## Paired results

| Answer | Exact | Participant mean | Fixed 50% | Fixed 80% | Corrections | Regressions |
|---|---:|---:|---:|---:|---:|---:|
| Incumbent | 602/728 | 78.72% | 337/364 | 517/582 | — | — |
| A on all units | 607/728 | 81.76% | 336/364 | 527/582 | 33 | 28 |
| A at ≥20 s | 621/728 | 83.15% | 338/364 | 522/582 | 24 | 5 |

Coverage uses the weight of the chosen opening scene in the alternatives, with recall
position, participant and session breaking ties. Those weights are uncalibrated.
For the incumbent, 316 units tied at the 50% cutoff and 218 of them were retained.

| Subset | Units | Incumbent exact | A exact | A at ≥20 s exact |
|---|---:|---:|---:|---:|
| Multiple scenes in gold span | 86 | 38 | 65 | 59 |
| Single scene in gold span | 642 | 564 | 542 | 562 |
| Gold or incumbent in 30, 31 or 33 | 80 | 46 | 44 | 46 |
| Outside that cluster | 648 | 556 | 563 | 575 |

The first two rows and the last two rows are separate partitions. Cluster membership
uses the incumbent throughout. A at ≥20 s corrected two and broke two in the cluster.
Across the five participants in cohort order, its net changes were 0, +9, +3, −1, +8.
Of 61 eligible units at least 20 seconds long, 28 were correct before and 47 after.

| Answer | Within one | Opening in gold span | Any overlap | Exact set | Extra scenes |
|---|---:|---:|---:|---:|---:|
| Incumbent | 674 | 641 | 641 | 564 | 87 |
| A on all units | 688 | 615 | 647 | 557 | 154 |
| A at ≥20 s | 687 | 636 | 644 | 579 | 104 |

The opening can become less likely to fall anywhere in the gold span even as it more
often matches the exact onset. The new reader names explicit references and returns
in mention order. Set scoring counts each distinct scene once. A named multiple scenes
on 96 units, 54 of which had multiple gold scenes. At ≥20 s the combined run names
multiple scenes on 38 units. Additional references may be real even when the gold
timeline lacks them. Extra scenes still count against the output.

## Selection and uncertainty

After observing opposite effects on single- and multi-scene units, we explored duration,
word count, previous and next predictions, confidence, alternatives and agreement between
readers. These are tuning choices. The duration grid 0, 5, 10, 15, 20, 25, 30 seconds
gave net gains 5, 9, 13, 14, 19, 16, 9. Maximizing pooled net corrections on four
participants at a time, preferring the larger threshold on ties, selected 20 seconds
in four folds and 25 in one. Applying each choice to the omitted participant gave
618/728 with 21 corrections and five regressions. The feature and grid were chosen on
the same tuning sample, so this checks sensitivity only. The best gain of 2.61 pooled
points is below the plan's roughly 3.6-point target.

FilmFestival uses a different endpoint, a referent in a reference set. Its existing
first-session tuning baseline was 1,276/1,483 over eight people. A has no transfer
result. Do not spend the single checking comparison until a transferable challenger
is specified for both studies.

## Reproduction

From the repository root, set SM_DATA to the ignored data root. The runners accept
only the frozen Sherlock cohort. Use the following commands for offline replay.
Only an explicitly authorized live run should append --live to the first two commands.

```sh
python3 -I tools/agentmapping/onset_experiment.py --jobs 4
python3 -I tools/agentmapping/second_experiment.py --jobs 3
python3 -I tools/agentmapping/tuning_analysis.py
```

All three exited 0. A used 20 batches of up to 45 units, 21 subscription responses
including one retry. All 802 units had a validated reply. The scorer excluded 74 by
the frozen support. The prompt includes the full recall and film outline. It requests
a verbatim phrase, opening narrative, referent, alternatives and ordered path. The
validator checks phrase presence with whitespace normalized. It cannot prove that the
phrase expresses the opening or that cited rows entail the choice. Across 802 rows,
795 had at least one citation in the chosen scene. Eight paths repeated a scene.

Private files stay under study/recall-to-video/llm-mapper/accuracy-20261211 in SM_DATA.
The analysis verifies the materialized onset-20 directory by rescoring and comparing
the full paired report. The local analysis.json includes input, span, trace, output and
cache digests. Its SHA-256 is
`04030b96c695b0389cb802f521557b6fcf10a9e2ebcb5fb1a42c261fc9d09268`.
Both experiments used claude-opus-5-5. The A system prompt SHA-256 is
`e7243549fa22fbdeb4a462dc55dea0d88e43248fb50a8737ced8c99aa3f0831b`.
Film outline SHA-256 is
`70239406862ce19baaecf3326fd15f55a96bb6de4ad013f7a98a094e3165d910`.

The local pilot generator, tools/agentmapping/review_pilot.py, draws one incumbent
disagreement and one agreement per person within the fixed cluster. It shuffles them
using seed 20261211, asks for all openings first, then offers unordered candidates,
both, neither or unclear. Agreement controls include a distractor. The key is separate.
No owner judgements have been collected or used to alter gold.
