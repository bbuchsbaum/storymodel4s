# A second reading of low-confidence answers

[Plan, step 4](../../../plans/2026-12-11-mapping-accuracy-plan.md) ·
[Inputs, selection and reproduction](../accuracy-onset-20261211/README.md) · 2026-12-11

B re-read every incumbent answer with raw confidence below 0.8 for the five scored
Sherlock tuning participants. The candidates were the incumbent, its adjacent scenes,
its alternatives and the incumbent scenes of the previous and next units. The second
reader saw the first 16 words as an opening cue, the complete unit, up to two units on
either side and the film rows for all candidate scenes in the batch. The opening cue
is a prefix, with the reader asked to identify the first clause. A replacement had to
cite a source row from the chosen candidate. Keeping the answer or declaring insufficient
evidence preserved the original ranking score.

The subscription driver returned 24 responses for 21 batches of up to 12 targets,
including three retries. No target was lost. There were 236 targets, of which 205
were eligible for scoring. On eligible targets B kept 153, declared one insufficient
and changed 51. Of the changes, 29 corrected a mistake, 18 broke a correct answer and
four changed one wrong answer to another. Exact agreement there rose from 133 to 144.

| Measure | Incumbent | B | B only at ≥20 seconds |
|---|---:|---:|---:|
| Pooled exact | 602/728 | 613/728 | 619/728 |
| Participant average | 78.72% | 82.35% | 82.75% |
| Multiple gold scenes | 38/86 | 64/86 | 57/86 |
| One gold scene | 564/642 | 549/642 | 562/642 |
| Fixed cluster | 46/80 | 45/80 | 46/80 |
| Within one scene | 674/728 | 689/728 | 688/728 |
| Opening in span | 641/728 | 625/728 | 637/728 |
| Exact at 50% coverage | 337/364 | 337/364 | 337/364 |
| Exact at 80% coverage | 517/582 | 518/582 | 517/582 |

B gained 11 net correct openings, or 1.51 pooled points. In cohort order the changes
were −3, +7, +3, −5, +9. All 29 corrections were on units spanning multiple gold scenes.
B gives one narrative answer, so set overlap equals opening-in-span.

The same exploratory duration grid as A gave gains of 11, 14, 15, 14, 17, 14, 8.
At 20 seconds B corrected 22 and broke five. Selecting on four people at a time and
applying each threshold to the omitted person gave 616/728 with 19 corrections and
five regressions. The small gap between the two readers does not establish superiority.
Neither was adopted. The B system prompt SHA-256 is
`9f3f539559f4ed520afdb32e2384e1816a80f778a8f8accb9444359482b7d8aa`.

## FilmFestival transfer ceiling on the saved tuning run

The same duration cutoff cannot deliver a one-point participant-average gain on this
saved first-session run. Only 36 of 1,483 scored utterances last at least 20 seconds
by the supplied end minus start times. Only six of those are wrong across three people.
Fixing all six while preserving every correct answer gains at most **0.4323 points**.
This bound is specific to these saved predictions and timings. It does not bound a new
incumbent run. FilmFestival utterance endpoints differ from Sherlock word-onset spans.

A second reader below raw confidence 0.8 would reach 631 scored utterances, with 161
of the 207 errors and 470 correct answers at risk. The mapper's narrative alternatives
contain a correct referent on 127 of these errors. Adding the immediate valid neighbours
of the predicted referent in its film raises that number to 141. Even perfect selection
from this expanded set could gain at most 9.86 participant-average points. This is a
ceiling, not a prediction. A FilmFestival trial should ask for the specific referent
and retain the original answer when the evidence does not distinguish the alternatives.

For each participant, divide the number of reachable errors by all that person's eligible
units. Average the eight fractions, including zeros. This is the maximum gain if every
reachable error is corrected with no regressions. No new FilmFestival calls were made.

Reproduce with `python3 -I tools/filmfestival/ff_tuning_bounds.py "$SM_DATA"`.
The saved 2026-11-09 Opus manifest SHA-256 is
`2a8d61166a9e414b4d5474f758cc0c4babb2de07544de66a3aa4e6e0df77c047`.
