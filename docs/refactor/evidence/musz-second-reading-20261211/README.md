# A second reading of the Sherlock recalls (tuning side), 2026-12-11

Step 2 of [the mapping accuracy plan](../../../plans/2026-12-11-mapping-accuracy-plan.md). The
question: are the incumbent mapper's disagreements with the scene gold, especially around scenes
30, 31 and 33 and at onsets near a gold boundary, the mapper's errors or a coding convention?

Source of the second reading: Musz E, Chen J (2022). Communications Biology.
doi:10.1038/s42003-022-03418-5. Data: <https://osf.io/8gmes/>. One annotator gave each recall
utterance a start and an end movie segment of the 1000-segment Sherlock annotation, and recall
start and end times in whole seconds. Musz subject S<n> is our participant NN<n>.

Scope: the tuning side of `tools/agentmapping/cohorts/sherlock-development.json` only (NN03,
NN06, NN07, NN13, NN16; NN05 has no gold). No checking-side or reserved participant was
computed on; their sheet rows were skipped after the subject cell. This note holds counts only:
no utterance, recall or annotation text.

## Command

With `D` the data root and `R=$D/study/recall-to-video`, from the repository root:

```sh
python3 -I tools/agentmapping/musz_reading.py \
    --cohort tools/agentmapping/cohorts/sherlock-development.json \
    --musz $D/sherlock/musz-chen-2022/raw/sherlock_subject_utterance_labels.xlsx \
    --segments $D/sherlock/Sherlock_Segments_1000_NN_2017.tsv \
    --watch $D/sherlock/Sherlock_Watch_Scene_N50_Onsets.csv \
    --support $R/development-20260923/support.json \
    --gold $D/sherlock/Sherlock_Recall_Scene_n50_Onsets.csv \
    --spans $R/development-20260923/A --output NEW.json $R/llm-mapper/a1v2-opus
```

Exit 0. The report (ids and numbers; per-unit records) is regenerable and is not committed.

## Inputs (sha256)

| input | sha256 |
|---|---|
| Musz and Chen xlsx | `54adb2bef7ddd15275345b27b0028008411c7a72020e68fbe94465393e0cad3d` |
| 1000-segment annotation | `8c205826dcea8c58db24d7a17c71a3f99a9054e9379435e60b1dd0b987c2b296` |
| watch scene onsets | `681b70273fe0f77e781f87892f87b0da3f96c4908432737131cb6996c9221150` |
| recall scene gold | `68cc307c19cfd429a3bd0eda84ee18d0152c87444d33a79246a7cd64d3763753` |
| support.json | `f65ac58eb0cf63149536d067970275abab30159caecdf0f164114fe076e331fa` |
| scene coding rule | `d304975117bc0f77dbe5f76819d834e68d262dcf2ba7301c6bf2efa9f5fdf284` |
| cohort file | `237a0b607a3ad60f9fbf1d297e38fb2317d434db4e3c5e2c8e97c05ba212bff3` |
| spans NN03 | `528ceb1b1e84ddca9f0ef3395b1047929d60cc1bccac22fb0dcc3c67273aafc7` |
| spans NN06 | `f492d3fc50a00db8982b117b81847e6ca8a48d1b69b8e59706a4576dcc178b20` |
| spans NN07 | `1021559fda33eb74c3056b5180e1e039b5e68c9e5b3d67bc36764ccbe3fd6b40` |
| spans NN13 | `12f3a99ac87710edab1146f275df2ee546c1050ebaac205df3edc298884dfee7` |
| spans NN16 | `3651b3ff48926917603c78c559c20db2da6c68ab19f4d7d2f7971383c5deede3` |
| run NN03 | `2f008bfc7e0c0e8eee3698667a1306d8521dba2d4dfb0f3411c8dafce899f351` |
| run NN06 | `6c900b12e88953f5d38d46b5fee6faa77f1579cf5594ec2a0cb324fa15f0cc0d` |
| run NN07 | `7bbf89a8e795927dae977af420e4ac85ef370fdead1c0b87e2e4308b91685f3d` |
| run NN13 | `8189c8cdd7a9933bf1138075fa40f4428cdba61ee1b79727f8d1878ed41cc807` |
| run NN16 | `987a5fb3522d7c4699fa926dc984ea35c5eba5576f58e900d02ecdef49469a7f` |

The mapper's exact agreement here, 602/728 (82.69%), equals the tuning-side figure of
`compare_sherlock.py score --side tuning` on the same run.

## Rules

- **Segment to scene.** The annotation's scene column carries a leading scene number on the
  first segment of each scene. A segment belongs to the last scene that started at or before it.
  The rule covers segments 1..1000 with scenes 1..50 starting in order at segments 1, 8, 19, 24,
  37, 45, 56, 64, 69, 73, 81, 87, 98, 138, 166, 187, 253, 262, 263, 298, 310, 314, 339, 350, 372,
  436, 445, 483, 490, 505, 547, 558, 590, 632, 658, 687, 719, 734, 784, 805, 834, 841, 845, 858,
  871, 899, 912, 935, 962 and 981. Check against the watch onsets (Part1 and Part2 scenes
  numbered on, onset (TR - 1) x 1.5 s within each run): all 50 in the same run, 10 exact, at
  most 2.5 s apart (tolerance 3 s).
- **Join.** Utterance [rstart, rend) overlaps unit [onset, last word onset] when rstart <= last
  word onset and rend > onset. The onset utterance holds the unit onset. An onset within 1 s of
  another utterance's edge is onset-ambiguous; that utterance's start scene is kept as an
  alternative. Units overlapping several utterances and utterances overlapping several units are
  counted, not resolved.
- **Musz reading.** Opening scene: the start scene of the onset utterance if it is coded
  (carries segments, of any recall type); otherwise of the first coded overlapping utterance. Musz
  set: every scene of every coded overlapping utterance.
- **Gold** is the support's goldScene (scene at the unit onset). **Mapper** is the run's
  narrative scene. Boundary distance is from the unit onset to the nearest gold interval edge.
- **Subsets.** cluster: gold or mapper in {30, 31, 33}. near: boundary distance <= 1.5 s. far:
  > 20 s. multi-scene: more than one gold scene overlaps the unit span. clear opening: opening
  from the onset utterance and not onset-ambiguous. clean join: exactly one utterance, not shared,
  not onset-ambiguous.

## Join coverage

728 eligible units. Musz opening reading: 693 (654 from the onset utterance, 39 from a later
utterance; 35 units overlap only uncoded utterances). Every unit onset lies in some utterance.
Ambiguity is the norm: 385 units overlap several utterances, 601 share an utterance with another
unit, 298 are onset-ambiguous; 28 joins are clean.

| who | utterances | coded | coded, joined | first onset - first rstart | last onset - last rend |
|---|---:|---:|---:|---:|---:|
| NN03 | 199 | 175 | 157 | 0.0 s | -3.6 s |
| NN06 | 216 | 183 | 176 | 0.1 s | -14.2 s |
| NN07 | 124 | 96 | 91 | 0.0 s | -10.1 s |
| NN13 | 397 | 373 | 335 | 0.0 s | -9.8 s |
| NN16 | 173 | 149 | 134 | 0.2 s | -5.6 s |

The median distance from a unit onset to the nearest utterance edge is 0.85 to 1.7 s in both
halves of each recall, so the clocks do not drift. Utterance types over the five: precise 636,
summary 259, commentary 151, confabulation 57, not recall 6. No reversed segment ranges; the
largest segment used is 1000.

## Agreement (pooled)

Musz columns are over units with a Musz reading.

| subset | units | map = gold | Musz = gold | Musz = map | Musz = gold, map right |
|---|---:|---:|---:|---:|---:|
| all | 728 | 602 (82.7%) | 547/693 (78.9%) | 590/693 (85.1%) | 510/569 (89.6%) |
| cluster | 80 | 46 (57.5%) | 42/80 (52.5%) | 69/80 (86.2%) | 39/46 (84.8%) |
| near | 80 | 58 (72.5%) | 48/74 (64.9%) | 47/74 (63.5%) | 39/54 (72.2%) |
| far | 202 | 183 (90.6%) | 170/196 (86.7%) | 183/196 (93.4%) | 167/177 (94.4%) |
| multi-scene | 86 | 38 (44.2%) | 59/85 (69.4%) | 47/85 (55.3%) | 32/37 (86.5%) |
| clear opening | 394 | 332 (84.3%) | 319/394 (81.0%) | 330/394 (83.8%) | 296/332 (89.2%) |
| clean join | 28 | 24 (85.7%) | 21/24 (87.5%) | 22/24 (91.7%) | 20/21 (95.2%) |

## Where the Musz reading stands on the mapper's errors

| subset | mapper errors | Musz = mapper | Musz = gold | neither | no reading |
|---|---:|---:|---:|---:|---:|
| all | 126 | 80 (63.5%) | 37 (29.4%) | 7 | 2 |
| cluster | 34 | 30 (88.2%) | 3 (8.8%) | 1 | 0 |
| near | 22 | 8 (36.4%) | 9 (40.9%) | 3 | 2 |
| far | 19 | 16 (84.2%) | 3 (15.8%) | 0 | 0 |
| multi-scene | 48 | 15 (31.2%) | 27 (56.2%) | 6 | 0 |
| clear opening | 62 | 34 (54.8%) | 23 (37.1%) | 5 | 0 |
| clean join | 4 | 2 | 1 | 0 | 1 |

With the Musz set instead of the opening scene (mapper only / gold only / both / neither / no
reading): all 80 / 5 / 38 / 1 / 2; cluster 28 / 0 / 5 / 1 / 0; near 9 / 1 / 9 / 1 / 2;
far 16 / 1 / 2 / 0 / 0; multi-scene 19 / 1 / 27 / 1 / 0.

Per participant, mapper errors where Musz sides with the mapper / with gold (all; cluster):
NN03 20 / 3 (7 / 0); NN06 19 / 9 (6 / 0); NN07 14 / 6 (9 / 0); NN13 21 / 5 (6 / 0);
NN16 6 / 14 (2 / 3). The tool prints every subset per participant.

Most frequent (gold, mapper, Musz opening) among mapper errors: (31, 30, 30) 9; (33, 30, 30) 8;
(38, 39, 39) 6; (22, 21, 21) 5; (34, 33, 33) 5; (45, 47, 47) 4; then seven patterns of 3. Of the
30 cluster errors where Musz sides with the mapper, 3 have an onset within 1.5 s of a gold edge;
the median distance is 12.7 s.

## Conclusion, with its limits

- **Scene-31 cluster: gold and an annotation-based utterance reading disagree here, which is
  consistent with a coding convention.** On 30 of 34 cluster errors the second reading's opening
  scene is the mapper's, chiefly scene 30 where gold says 31 or 33, and these onsets are mostly
  far from gold edges, so timing does not explain them. Gold's scene is absent from the full
  Musz scene set of 28 of those 30 units, so the opening rule's lag (below) does not drive the
  result. The 30 units rest on 23 distinct Musz utterances (6, 6, 5, 4 and 2 for NN03, 06, 07,
  13 and 16), not 30 independent decisions. This does not show that these are not mapper
  errors.
- **Errors far from boundaries look the same** (16 of 19 side with the mapper).
- **Boundary-near errors are undecided.** Musz splits 8 / 9 / 3; Musz agrees with gold on only
  72% of boundary-near units even where the mapper is right. Neither reading can settle them at
  this resolution.
- **Multi-scene units go the other way.** Musz sides with gold on 27 of 48 and with the mapper
  on 15; NN16 contributes 12 of the 27. These look more like the mapper's errors, plausibly its
  choice of scene within a unit that spans scenes.
- Overall the second reading agrees with the mapper (85.1%) slightly more often than with gold
  (78.9%), and agrees with gold on 89.6% of the units the mapper gets right.

Limits. One annotator, whole-second times, five participants, 126 mapper errors. Joins are
mostly ambiguous; on the 394 clear-opening units the pooled split is weaker (34 mapper, 23
gold). The mapper and the Musz reading share a reference: the mapper's film
outline is built from the same 1000-row annotation Musz coded against, grouped into scenes by
the same leading-number rule (`tools/sherlock_mapper/common.py`, `film_rows`), and this tool
converts Musz codes with that rule. If the annotation describes segments of scene 30 with
content gold's coders filed under 31 or 33, two annotation-based readers would agree against
gold whoever is right. The opening reading is the onset utterance's start scene, which can lag a
unit that is not the first in its utterance; 9 of the 30 cluster units are such units.
Per-participant
results differ (NN16 sides with gold). This is development data on the tuning side, seen before;
it supports no held-out claim.
