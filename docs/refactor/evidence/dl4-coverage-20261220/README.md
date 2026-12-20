# DL4 evidence from frozen detail accounts

[Reproduction guide](../../../guide/detail-views.md) ·
[DL3 inputs](../dl3-binding-20261220/README.md) ·
[Decision and precedence](../../../adr/0030-detail-account-and-derived-analysis.md)

The Scala writer reconstructed the saved accounts from recorded exchanges. A separate
Python reader took the original serialized accounts and recomputed all three views,
including the input identities, bucket counts, UTF-16 supports, hypothesis indices, status
totals, row citations and denominators. Both readers agreed on all five accounts. The readout
made zero model calls.
No checking, reserved or held-out session was scored.

## Independent calculation on the admitted example

These decisions were specified from the scripted answers. The
[executable check](../../../../tools/agentmapping/check_detail_fixture.py) compares every
cell and grade with the outputs. It also checks person lists, multiplicities, the conditional
grades, the two inventory denominators and the distinction between external and unresolved.

| Session | Row 1 | Row 2 | Row 3 | Row 4 | Row 5 | Row 6 | Assessable / eligible |
|---|---|---|---|---|---|---|---|
| demo01 | P | P | U | P | U | U | 6 / 6 |
| demo02 | U | U | N | N | P | P | 6 / 6 |
| demo03 | X | N | N | N | N | X | 4 / 6 |

**P** means present, **U** uncertain, **N** no qualifying evidence in the record, and
**X** not assessable. The 18 opportunities give five present, five uncertain, six without
qualifying evidence and two not assessable. Five of the 16 assessable opportunities have
definite support. Four have no binding at all.

- Row 3 in demo01 has a broad reference. Row 4 also has separate, direct support.
- Rows 5 and 6 in demo01 have competing readings. Only the reading for row 5 has a
  supported grade. Both rows stay uncertain. The joint reference in demo02 credits both.
- Row 3 in demo02 is unbound. Row 4 is contradicted. Both lack evidence of recall.
- Row 1 in demo03 has an unverifiable judgement. Row 6 has an unavailable assessment
  and a misread. Both remain outside the assessable denominator. The major gist error
  and inference on row 2 receive no default credit.

The fixture has 14 units, 17 admitted details and 18 conditional hypotheses. The source and recall
inputs and the scripted replies are those of the [DL3 fixture](../dl3-binding-20261220/README.md).
The synthetic reinstatement table keeps all 18 members. The subsequent-memory table has
five ones, six zeros and seven nulls. The recall-period example has 36 bins. These controls
exercise the table joins, without estimating a brain response.

## Bounded two-study readback

One tuning session was selected in each study before inspecting outcomes. The first table
covers the full recall session. The second uses the source universe of the selected film.

| Inventory | Sherlock | FilmFestival |
|---|---:|---:|
| Recall units | 173 | 325 |
| Answered / partial / omitted / unparsable | 172 / 1 / 0 / 0 | 311 / 5 / 8 / 1 |
| Admitted details | 400 | 875 |
| Novel content, internal / external / unresolved / excluded | 344 / 0 / 0 / 56 | 712 / 11 / 3 / 149 |
| Event only, same order | 96 / 0 / 0 / 304 | 322 / 2 / 2 / 549 |
| Hypotheses and processing outcomes | 405 | 875 |
| Completed / unavailable / refused assessments | 355 / 18 / 32 | 120 / 737 / 18 |

The FilmFestival packet covers *The Boyfriend* only. Its 145 in-scope details come from
59 units. The remaining 730 details stay in the correspondence as not attempted. The
annotation-only evidence cannot establish invention. A grade is conditional on a hypothesis.

| Source rows | Sherlock | FilmFestival film 3 |
|---|---:|---:|
| All | 1,000 | 104 |
| Excluded | 0 | 1 |
| Eligible | 1,000 | 103 |
| Not assessable | 0 | 4 |
| Assessable, including uncertain | 1,000 | 99 |
| Present | 232 | 53 |
| Uncertain | 158 | 7 |
| Not evidenced as recalled | 610 | 39 |
| Cited by broad references only | 144 | 8 |
| Cited by alternatives only | 2 | 0 |
| No citation, across all rows | 601 | 34 |

The last three rows describe binding patterns. They overlap the state counts.
FilmFestival study row 117 is excluded. Rows 219 and 220 lack the required source
evidence. Two other rows have inadequate assessment. One confirmed binding can establish
presence even if a different hypothesis is unassessable.

| Distinct rows with a citation carrying this grade | Sherlock | FilmFestival film 3 |
|---|---:|---:|
| Supported | 390 | 60 |
| Gist error, minor | 18 | 6 |
| Gist error, major | 4 | 0 |
| Contradicted | 4 | 0 |
| Recaller inference | 42 | 23 |
| Unverifiable | 10 | 17 |

Rows can occur in several grade lists. A supported broad reference places a row in the
citation list without granting individual credit. Thus 390 supported citations counted by
distinct Sherlock row yield only 232 rows with qualifying support. These are record counts.
They establish neither memory accuracy nor omission.

## Timing checks

The [recorded scan job](../recall-volumes-20261013/job.json) and its three pinned evidence
files reproduce the existing scanner binding. Scala resegmented the original word cells.
Python matched the 173 supplied unit texts using both endpoint onsets and every intervening
word. Those joins agreed on the entire unit and atom matrices. All 716 bins use the published
OpenNeuro clock with the original 1.5-second period. All 2,495 words are accounted for.
Of 2,401 assigned words, six lie beyond the scan. The other 94 words have no unit.

| Point samples | Units | Details |
|---|---:|---:|
| Bins with linked features | 614 | 583 |
| Bins with only unlinked words | 10 | 41 |
| Bins without onsets | 92 | 92 |
| Distinct bin-to-reference links | 686 | 769 |
| References with no in-grid sample | 0 | 1 |

The original [attachment totals](../recall-volumes-20261013/actual-readback.json) agree.
The published clock is declared, without independent trigger verification. There is no
production duration allocation. FilmFestival has no verified measured-word crosswalk to
the selected scan. Its receipt declares the matrix unavailable.

## Failure controls and scope

Each of six temporary Scala mutations compiled. Each broke only the corresponding assertion
in [DetailCoverageSuite](../../../../align/src/test/scala/storymodel4s/probes/DetailCoverageSuite.scala)
with the other seven tests passing.

| Removed or changed rule | Observation that failed |
|---|---|
| Treat competing single hypotheses as definite | Two candidates received two credits |
| Ignore unavailable source evidence | Row 6 entered the assessable denominator |
| Allow a completely unattempted session to count as assessed | Five rows acquired apparent negative evidence |
| Credit a minor gist error | Row 1 changed from no evidence to present |
| Treat a misread as a usable judgement | It no longer took precedence over the broad reference |
| Skip the source identity check | The same rows from another packet were accepted |

A clean recompilation after restoration passed the 16 binding and coverage tests in
`align`, and the reader checks passed on the JVM. The downstream `storyatlas4s` consumer
at `ef0844bb2` compiled against the new feature types at `e3f016fd9`. Its 520 tests passed,
the JS app linked and formatting checks passed.

The independent reader also refused two individually valid synthetic accounts with the
same packet and different rendering conditions. Removing the compatibility check caused
only `test_same_packet_cannot_pool_different_producer_conditions` to fail. The other eight
reader tests passed, including the positive control with two visits and two people. The
[receipt fields](../../../guide/detail-views.md) name the producer and the two aggregation
rules. Adding that provenance left every original table value unchanged on all five accounts.

The demonstration qualifies replay and the calculation on the declared inputs. Human
agreement, fidelity of the proposed bindings, the other nine FilmFestival films and
generalization to other participants remain untested here.
