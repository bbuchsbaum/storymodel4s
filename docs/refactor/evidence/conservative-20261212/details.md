# What the two readings accepted

[Result and interpretation](README.md) · [Anonymous primary counts](counts.csv)

## Inputs and decisions

The [plan](../../../plans/2026-12-12-conservative-mapping.md) began at
`518914b39`. Commit `17628b725` fixed the prompts, field checks, scoring rule
and the [separate test on existing recordings](recorded.md) before scoring.
These are tuning diagnostics. There was no search over thresholds or selection
between the new reader and the word-based test.

The [trial](../../../../tools/agentmapping/conservative_trial.py) pins the
[matched inputs and recordings](../cross-film-20261212/README.md) before
building any requests. It verifies session, unit and row identity and the
eligible scene inventory. Only differences between two valid scenes can change.
Agreement, film-only answers, no scene and failures otherwise stay as supplied
by Current. Study, person, scores, previous answers and reference labels stay
out of the prompt. The target number and the candidate scenes remain visible.

This first table covers **all** units, including unscored units and the field
without a reference. Each triple counts disagreements with a scene pair,
proposals supported by the first reading and changes supported by both.
One request can ask both questions.

| Tuning set | Units | Opening | Referent | First requests | Second requests |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sherlock | 802 | 97 / 53 / 49 | 22 / 2 / 1 | 102 | 54 |
| FilmFestival | 1687 | 383 / 227 / 199 | 93 / 3 / 2 | 405 | 230 |
| Return | 376 | 79 / 44 / 38 | 33 / 1 / 0 | 92 | 45 |
| Total | 2865 | 559 / 324 / 286 | 148 / 6 / 3 | 599 | 329 |

Of the 559 opening questions, 231 lacked sufficient evidence, two favoured
Current, one repeated a source phrase in the other scene and one lacked
distinct actions. Of the 148 referent questions, 141 lacked sufficient
evidence and one favoured Current. A second reading of the remaining proposals
rejected 38 openings and three referents for insufficient evidence. None of
these rejections removed a unit from scoring.

Candidate order was determined by a hash of target text and scene number.
Full appeared first on 278 opening questions and 80 referent questions. The
second reading always reversed the pair. Among 286 accepted openings, both
readings cited the same two rows on 256 and supplied identical action strings
on 183. On all three accepted referents they cited the same row pair and
identical conflicting values. These are agreement counts across all inputs.
The rule required a common direction, allowing distinct supporting details.

## Matched endpoints

Each row below counts only **scored** units at that study's endpoint. The
first-pass results are a diagnostic. The decision used both passes. The final
column counts changes from one wrong answer to another. No change moved
between two correct answers.

| Tuning set | Pairs | Proposed | First fixed / lost | Accepted | Final fixed / lost | Still wrong |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sherlock | 82 | 46 | 24 / 18 | 43 | 22 / 17 | 4 |
| FilmFestival | 92 | 3 | 1 / 2 | 2 | 1 / 1 | 0 |
| Return | 33 | 1 | 0 / 1 | 0 | 0 / 0 | 0 |

The second reading suppressed two fixes and one loss on Sherlock and one
loss on each FilmFestival set. Among the 92 eligible FilmFestival pairs, 27
had two credited answers. The first reading declined all 27. Three other
corrections available to Full were outside the pairs, since this intervention
cannot change a missing or film-only answer into a scene.

The intervals below resample whole participants 5,000 times with seed
20261211. Changes are in percentage points. The exact two-sided sign test
omits ties. With few people and repeated development comparisons these
numbers describe sensitivity only. All return-session changes were zero.

| Tuning set | Person mean change | 95% interval | Sign p | Adjacent misses before → after | Adjacent fixed / introduced | Within one before → after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sherlock | +2.17 | −1.04 to +6.48 | 1.00 | 79 → 83 | 10 / 14 | 674 → 683 |
| FilmFestival | −0.03 | −0.25 to +0.16 | 1.00 | 143 → 142 | 1 / 0 | 1425 → 1424 |
| Return | 0.00 | 0.00 to 0.00 | — | 22 → 22 | 0 / 0 | 302 → 302 |

## Films and participants

Each film's change is the mean of the changes for people with scored units in
that film. There were 66 nonempty person-film cells out of 80. Empty cells
have no rate. The last column applies the rule selected using Sherlock and
the other nine films. All titles stayed available for mapping.

| Film | Units | People | Pairs | Proposed | Changed | Fixed / lost | Change, pp | Omitted choice |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 170 | 8 | 9 | 0 | 0 | 0 / 0 | 0.00 | Current |
| 2 | 123 | 8 | 9 | 0 | 0 | 0 / 0 | 0.00 | Current |
| 3 | 309 | 8 | 22 | 2 | 2 | 1 / 1 | −0.13 | Current |
| 4 | 98 | 7 | 5 | 0 | 0 | 0 / 0 | 0.00 | Current |
| 5 | 241 | 8 | 11 | 1 | 0 | 0 / 0 | 0.00 | Current |
| 6 | 141 | 6 | 7 | 0 | 0 | 0 / 0 | 0.00 | Current |
| 7 | 125 | 7 | 10 | 0 | 0 | 0 / 0 | 0.00 | Current |
| 8 | 86 | 5 | 5 | 0 | 0 | 0 / 0 | 0.00 | Current |
| 9 | 59 | 5 | 3 | 0 | 0 | 0 / 0 | 0.00 | Current |
| 10 | 131 | 4 | 11 | 0 | 0 | 0 / 0 | 0.00 | Current |

The equal-film mean changed by −0.0126 points, or −0.0140 after dropping
one of the tied best films. Selection requires positive participant means in
both studies and a positive mean after dropping the best film. The choices
on the ten omitted films also need a positive mean. Here they averaged zero.
All five Sherlock and eight FilmFestival person omissions also chose Current.
The earlier [fold calculation](../cross-film-20261212/check_selection.py)
gave the same 23 decisions and changes when given the single challenger and
zero-change alternatives.

## Ranking

The standard ranking uses the chosen scene's weight among the **narrative**
alternatives. It applies even when judging the referent. A higher weight
ranks first. Missing weights come last. Ties use recall position, person,
then session. The tie columns show the number kept among all units tied at
the cutoff. These weights have no probability calibration.

| Reader | Missing | 50% hits | Ties | 80% hits | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sherlock Current | 0 | 340/364 | 177/267 | 521/582 | 3/31 |
| Sherlock strict | 0 | 340/364 | 178/268 | 518/582 | 29/39 |
| FilmFestival Current | 12 | 706/741 | 26/161 | 1082/1186 | 60/182 |
| FilmFestival strict | 12 | 703/741 | 42/142 | 1062/1186 | 13/26 |
| Return Current | 5 | 158/161 | 6/31 | 243/258 | 14/29 |
| Return strict | 5 | 159/161 | 8/25 | 237/258 | 2/14 |

[Post hoc attribution](trace.py) holds the new referents fixed and scores them
on the old subset, then with the original narrative weights and finally with
the new narrative weights. This isolates a ranking effect. It did not change
the rule or its selection. At 80% first-session coverage the loss is 1.69
percentage points. At full coverage the exact totals match.

| FilmFestival set | Kept | Old subset | Old weights | New weights | Replaced | Exiting hits | Entering hits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First 50% | 741 | 706 | 706 | 703 | 17 | 15 | 12 |
| First 80% | 1186 | 1082 | 1082 | 1062 | 106 | 96 | 76 |
| Return 50% | 161 | 158 | 158 | 159 | 3 | 2 | 3 |
| Return 80% | 258 | 243 | 243 | 237 | 22 | 19 | 13 |

The control totals were identical for Current and strict. On first sessions,
117/131 film-only and 49/53 nonfilm answers were correct, with 11 and zero
false scenes respectively. On return sessions these figures were 20/27
and 14/14, with six and zero false scenes.

## Execution and replay

Both new passes used `claude-opus-5-5` through Claude Code 2.1.346, with
four workers, tools disabled, no session persistence and one target per
request. Counts include returns, controls and format retries. Each run
finished without resumption, missing responses or unresolved parse failures.
The table covers the extra readings only. It excludes the cost of the two
matched runs already on disk.

| Pass | Requests | Retries | Calls | Wall seconds | Input | Cache write | Cache read | Output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First | 599 | 5 | 604 | 976.36 | 1208 | 1018464 | 556200 | 293423 |
| Skeptical | 329 | 1 | 330 | 558.91 | 660 | 551184 | 311330 | 180736 |

Run the selection from the repository root with only the public counts.
Person numbers are assigned separately within each study by sorting count
vectors. No original participant IDs, units, quotes or source rows are included.

```sh
E=docs/refactor/evidence/conservative-20261212
T=tools/agentmapping
python3 -B -I "$T/conservative_screen.py" "$E/counts.csv"
```

For full offline verification, set `SM_DATA` to the private data root containing
the PR 40 inputs and `study/conservative-20261212` with its original request
lists, caches, receipts and decisions. Use an unused output directory.

```sh
export SM_DATA
Y="${SM_DATA:?}/study/conservative-20261212"
python3 -B -I "$T/conservative_trial.py" verify
python3 -B -I "$T/conservative_score.py" "$Y/reproduction"
cmp "$E/counts.csv" "$Y/reproduction/counts.csv"
python3 -B -I "$E/trace.py"
```

The recorded execution used `propose --prepare`, `propose --live --jobs 4`,
`challenge --prepare`, `challenge --live --jobs 4` and `replay` in order on
the trial script. Only the two live commands sent data. Verification reconstructs
both request lists, checks the call ledger and rederives every unit's decision.
Two offline scoring runs produced byte-identical reports and counts.

| SHA-256 input or output | Digest |
| --- | --- |
| First system | `23aa48cece2c89b05ae98f53055dbc4284452cbb83787933eea93df99b0ad90f` |
| First requests | `2a494a44f779106695b32ff6803f28905a1c5ce2a71aeba52e0ad1ce542bf68c` |
| First response digest list | `99cc9c23fcef7d4f181446c983a89acb8be537c5cb60d3898c7153a8ba734aaa` |
| Second system | `b98d3c094f2f160820f0e16bcd6bdef325405d2b7d742da66122cc2af1ea5924` |
| Second requests | `adf645907da53fcdd1aeb600323b3c0dcb3c36182ce762049c18523052ae78a8` |
| Second response digest list | `f6ae6d9cb3d75d57e2d5e63d29a91dfc867a65ce18834c2b659fe4a76a8bd8bf` |
| decisions.json | `a7d74171fbc031389ffcc78467d43389f7e83bb8b22f539c3a7dcab64b429564` |
| report.json | `3b9f4212173544a6442a8c47161a32bfd7693ed604afb227459a7a4a58e3dfd2` |
| counts.csv | `71ee05dbf45cb9d967990f881dc21cacbea0450036106d7785ca07c28d8b86c6` |
