# Can a stricter reader tell when to change the scene?

[Plan](../../../plans/2026-12-12-conservative-mapping.md) ·
[Checks, counts and replay](details.md) ·
[Local test using earlier recordings](recorded.md) · 2026-12-12

**Keep the current milestone 1 mapper.** Requiring two actions gained five
correct Sherlock openings. Requiring evidence against the original referent
changed only two scored FilmFestival answers, both in the same film. One was
a correction and one a new error. The rule failed the cross-film screen.
Leave the checking comparison unused.

## What changed

We reused the matched [Current and Full readings](../cross-film-20261212/README.md).
Current stayed in place unless both readers named different valid scenes and
two new blind readings supported Full. Each new reading saw one target
and up to two lines on either side, plus the candidate scenes. Neither saw the
earlier choices, their scores or the reference labels. The second saw the
candidates in reverse order and was asked to look for counterexamples.

- **Opening.** Quote two distinct actions in order, first a prefix of the
  recall unit and then a separate, unique phrase. Cite a source row for each.
  The first action must match the proposed opening and the later one must match
  the current scene.
- **Referent.** Quote a detail in the unit and two incompatible facts from
  different source rows. Identify what conflicts and explicitly rule out the
  current scene. A missing detail alone cannot establish a conflict.

The [resolver](../../../../tools/agentmapping/conservative.py) checks the
quotes, their positions, the two rows, the distinct phrases or values, and
which choice each reading supports. The model judges whether the actions
really differ and whether two facts conflict. Two calls to the same model can
repeat a mistake.

## Results against the same reference

Each row uses every eligible tuning unit. The change in percentage points gives
each person equal weight. Fixed and lost are paired changes of exact agreement.
Return sessions play no part in selecting the rule.

| Tuning set | Current → strict | Pooled | Person mean | Change | Fixed / lost | People + / = / − |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sherlock openings | 595 → 600 / 728 | 82.42% | 77.55% → 79.72% | +2.17 | 22 / 17 | 2 / 1 / 2 |
| FilmFestival referents | 1282 → 1282 / 1483 | 86.45% | 85.80% → 85.77% | −0.03 | 1 / 1 | 1 / 6 / 1 |
| FilmFestival return | 280 → 280 / 323 | 86.69% | 86.09% → 86.09% | 0.00 | 0 / 0 | 0 / 3 / 0 |

**Two actions can belong to one reference scene.** On Sherlock the
rule changed 43 scored openings. Of these, 16 had only one reference scene.
Fifteen of those edits broke a correct answer. Multi-scene openings gained 19
hits, single-scene openings lost 14. Even though the exact opening improved,
the number of answers anywhere inside the reference span fell from 636 to 619.
Of the 43 changes, 21 took the answer out of the span, four brought it in and
18 kept it inside.

| Sherlock reference | Units | Current | Full | Strict | Strict fixed / lost |
| --- | ---: | ---: | ---: | ---: | ---: |
| One scene | 642 | 558 | 533 | 544 | 1 / 15 |
| Several scenes | 86 | 37 | 65 | 56 | 21 / 2 |
| Scenes 30, 31 or 33 | 83 | 47 | 45 | 46 | 2 / 3 |
| Outside the cluster | 645 | 548 | 553 | 554 | 20 / 14 |

The last two rows regroup the same units by the matched Current or reference
opening. They differ from the cluster defined by the older saved mapper for
the [local pilot](../accuracy-onset-20261211/README.md). The cluster cannot
account for the wider tradeoff. No reference labels changed.

**Direct contradiction was rare.** There were 92 scored first-session
FilmFestival units with a pair of competing scenes. The first blind reading
found insufficient evidence on 89, including 20 where Full would have
corrected an error and 37 where it would have introduced one. The skeptical
reading vetoed one further error. Both accepted changes were in film 3.
The correction was on a single-scene reference, the loss on a reference
with several acceptable scenes. The two people contributed different
numbers of units, which explains the slight drop in the person mean.

Even if each of the three first-pass proposals had fixed an error, the
largest possible gain from those proposals on this sample would have been
0.22 points averaged over people. This descriptive bound sums each person's
proposal count divided by their unit count and averages across all eight people.
It cannot predict the effect on another sample.

**Ranking also matters.** At 80% coverage the FilmFestival score fell from
1,082 to 1,062 hits out of 1,186. The standard ranking looks for the chosen
referent among the **opening** alternatives. In a [follow-up check](details.md#ranking),
restoring only the old ranking inputs while keeping the new referents restored
all 20 hits. A change to the opening can change which referents get reviewed.

## Decision and next test

No FilmFestival title improved on its person mean. Nine tied, one declined. Leaving out a
film or a person never changed the choice of Current. Both studies were
familiar tuning material. The trial excluded checking participants,
reserved Sherlock participants and Friends. It offers no validation on a new movie.

For the next test, separate the two questions. For an opening, ask whether a
single source scene can explain **both** actions before inferring that the
retelling crossed a boundary. For a referent, measure support for each candidate
independently of the opening weights. Preserve an explicit “both plausible”
answer in the audit. The present test leaves the preview packs unchanged.
