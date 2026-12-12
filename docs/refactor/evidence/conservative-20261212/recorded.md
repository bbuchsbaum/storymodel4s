# Can the old recordings supply the new evidence?

**No.** The [earlier readers](../cross-film-20261212/README.md) were never asked
whether a detail ruled out the original scene. A local test of word overlap in
their replies would have changed five FilmFestival first-session referents.
All five had been correct. This test does not settle the
[separate experiment with new, blind readings](README.md).

## What we could test

We fixed the [rule](../../../plans/2026-12-12-conservative-mapping.md#separate-saved-recording-experiment)
and [code](recorded.py) at `17628b725` before scoring. Both old readings
had to support the proposed scene with a source row. The second had to
contrast it directly with the incumbent. For an opening change, the first
reader also had to quote a subsequent move to the incumbent without overlapping
either opening quote. These conditions form the first filter.

We then required evidence in the words themselves. For openings, each quoted
part had to contain a distinct verb stem after removing auxiliaries and common
expressions of hesitation and recollection. For referents we looked for
contrast language and distinctive content words tied to both cited rows. The
favoured detail had to occur in the recall quote. At least one distinction had
to involve a source verb. Only the combined test faced the cross-film screen.

The table counts **eligible** units at the scored field. The first filter
alone is a diagnostic. Fixed and lost compare each stage with the same
matched incumbent. The last two columns count changes between two credited
answers or two wrong answers.

| Tuning set | Different scenes | First filter | Fixed / lost | Both filters | Fixed / lost | Both right | Both wrong |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Sherlock opening | 82 | 38 | 19 / 14 | 19 | 9 / 7 | 0 | 3 |
| FilmFestival referent | 92 | 37 | 5 / 12 | 5 | 0 / 5 | 0 | 0 |
| FilmFestival return | 33 | 18 | 6 / 4 | 2 | 2 / 0 | 0 | 0 |

- On Sherlock, 24 pairs lacked a direct comparison, 13 then lacked first-reader
  support and seven lacked the ordered move. Of the remaining 38, 17 lacked a
  verb in one part and two lacked distinct verbs.
- On FilmFestival first sessions, 13 lacked the direct comparison and another
  42 lacked first-reader support. Of the remaining 37, 16 lacked a contrast
  marker, 14 lacked a distinctive match and two lacked a verb anchor.
  The word test discarded all five available corrections at that stage.
- On return sessions, three lacked the comparison, 12 lacked first-reader
  support, 11 lacked a contrast marker and five lacked a distinctive match.

## Results on tuning

The change and resampling interval are in percentage points, giving each
participant equal weight. The resample uses 5,000 draws of whole participant samples with
seed 20261211. With so few people it only describes sensitivity.

| Tuning set | Current → final exact | Final pooled | Final person mean | Change | 95% interval | People + / = / − |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sherlock | 595 → 597 / 728 | 82.01% | 78.40% | +0.85 | −0.26 to +2.37 | 2 / 2 / 1 |
| FilmFestival | 1282 → 1277 / 1483 | 86.11% | 85.47% | −0.33 | −0.82 to 0.00 | 0 / 6 / 2 |
| Return, diagnostic | 280 → 282 / 323 | 87.31% | 86.86% | +0.77 | 0.00 to +1.54 | 2 / 1 / 0 |

On Sherlock the opening score rose from 37 to 44 of 86 multi-scene units
and fell from 558 to 553 of 642 single-scene units. The 83-unit cluster
remained at 47, with one correction and one regression. Ten changes took an
answer outside the reference span and one brought it inside. Agreement with
any scene in the span therefore fell from 636 to 627.

On FilmFestival all five losses were on single-scene references. Four became
adjacent errors. No title improved, five tied and five declined. The equal-film
mean fell 0.37 points and fell 0.41 after dropping the best film. Film 4 had
the largest decline at 1.59 points. Every omission of a film or a person chose
the incumbent. The mean change for the choices on the omitted films was zero.
No film-only or nonfilm control totals changed.

At 50% and 80% coverage the standard ranking uses the weight of the scored
scene among narrative alternatives. Ties count those kept out of all at the
cutoff. Scores are uncalibrated. FilmFestival's ranking can change even when
a referent stays the same.

| Final ranking | Missing | Exact at 50% | Ties | Exact at 80% | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sherlock | 0 | 340/364 | 177/267 | 520/582 | 32/34 |
| FilmFestival | 12 | 702/741 | 43/145 | 1063/1186 | 124/139 |
| Return | 5 | 160/161 | 9/28 | 241/258 | 3/9 |

## Reproduction

These commands run from the repository root. The first two use synthetic
examples and [anonymous counts](recorded-counts.csv) only.

```sh
E=docs/refactor/evidence/conservative-20261212
python3 -B "$E/test_recorded.py"
python3 -B -I tools/agentmapping/conservative_screen.py "$E/recorded-counts.csv"
```

The following requires the private PR 40 inputs, bundles and recordings,
a cached NLTK 3.9.2 environment and the English averaged perceptron tagger
in `~/nltk_data/taggers/averaged_perceptron_tagger_eng/`. The script checks
the hashes of all three tagger files before loading them. It makes no external
requests. Set `SM_DATA` to the absolute private data root. Use a new directory.

```sh
export SM_DATA
OUT="${SM_DATA:?}/study/conservative-recorded-reproduction"
uv run --offline --no-project --with 'nltk==3.9.2' python -B -I "$E/recorded.py" "$OUT"
cmp "$OUT/counts.csv" "$E/recorded-counts.csv"
```

Two offline runs produced identical files. Their SHA-256 digests were

| File | Digest |
| --- | --- |
| decisions.json | `8f7a31066dbcbbe884b77448123c411b3ee62a85ec077c615f9f2a3e61b4363d` |
| report.json | `eda33552a68cd625f58f65a9f2f9ab3177961356574efc00469684af6e56ab83` |
| counts.csv | `b99bb022ff46f4d2ef57327cb8c3b2d4a4a4d4a7f6b03f4cb18f186747774e3f` |
