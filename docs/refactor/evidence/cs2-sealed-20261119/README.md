# Case study 2: result of the sealed FilmFestival run

This records the one registered run on the six sealed FilmFestival participants. It was
written on 2026-12-10 from the files the run saved. The run was not repeated, and no number
here was recomputed from recall, gold rows or model replies.

- **Registration:** [pre-registration](../../../plans/2026-11-17-cs2-preregistration.md), at
  commit `b6a11ebaa`. Executable freeze `4152ead6d`.
- **Run:** finished 2026-11-19T05:19:59Z with exit code 0. The manifest records state
  `completed`, a clean harness (`harness_dirty: false`) and
  expected model `claude-opus-5-5`.
- **Saved output, copied here:**
  - [`manifest.json`](manifest.json), unchanged. SHA-256
    `b1086d07d1ed62c3e20e0dee6124eca2b59a948ec4b5e8e9ca6b1cf442a8b8de`
  - [`results.json`](results.json), with the two memorization call records removed. They
    hold cache keys, prompt hashes and token usage, and the commit hook's secret scanner
    reads the cache keys as API keys. Every result is kept. SHA-256 of this copy
    `ad01438c8d9572505968c0ffa77a0133f5d0a335e8b5dd8938190daf1f2fc411`,
    and of the complete file in the data directory
    `07cd3f12b874b0b73abe2cab6a0ff6a1b8e24671e27ef8dfa37ed95f8267bb68`
- **Not copied:** transcripts, prompts, replies and per-unit accounts. They hold recall text
  and stay in the ignored data directory, under
  `data/study/recall-precision/cs2/sealed-20261117/`.

## Registered decision

The rule, from section 2 of the registration: all five scorable participants win on the
primary endpoint, the mean gain is at least 0.5 bits per row, and at least four of five win
on gold-blind 7 s windows. The gain is the better baseline's loss minus the producer's loss
on the scene-given-work term, in bits per row.

| Participant | Primary gain (bits per row) | 7 s window gain (bits per row) |
|---|---|---|
| sub-09 | 1.270 | 0.839 |
| sub-11 | 1.326 | 1.281 |
| sub-12 | 1.671 | 1.368 |
| sub-13 | 1.444 | 0.977 |
| sub-20 | 1.485 | 1.343 |

- Primary wins: 5 of 5.
- Mean gain: 1.439 bits per row.
- One-sided exact sign-flip p: 0.03125 (1/32, the smallest value
  five participants allow).
- 7 s window wins: 5 of 5.
- The run's verdict under the registered rule: `passed: true`.

Six sessions were mapped. sub-06 has no gold coding, so it was mapped and
excluded from every endpoint, as registered.

## Controls

From section 4 of the registration. The noise band for the scene term in this run is
0.043 bits.

| Control | Result | Registered pass rule | Passed |
|---|---|---|---|
| Null producer | largest absolute difference 0.0 bits over 944 rows | difference of 0 | yes |
| Content shuffle | scene term 4.475 bits (95% CI 4.287 to 4.663) | at least 1.779 bits | yes |
| Wrong-context swap | scene term 1.218 bits (95% CI 1.037 to 1.445); control minus producer 0.158 bits | control minus producer of at least -0.043 bits | yes |
| Memorization probe, film | accuracy 0.30 against chance 0.10, 80 of 80 answered | at most chance plus 2 SE | **no** |
| Memorization probe, scene | accuracy 0.00 against chance 0.047 | at most chance plus 2 SE | yes |

The memorization probe is one registered control with two parts, and both must pass. Its film
part did not, so **control 4 did not pass**. Given only a participant, session and row number,
the model's film code matched the coded film on 24 of 80 rows (0.30), against 0.10 for a
uniform guess and a pass limit of 0.167. The registration predicted chance. The registered
decision rule does not include the controls, so the verdict above is unchanged. This record
does not interpret the probe further.

## Secondary results

From section 3 of the registration. None decides success. Each difference is the producer's
value minus the reference, so for the terms in bits a negative difference favours the
producer. With five participants the smallest possible two-sided sign-flip p is 0.0625. The
prediction column quotes the registration and gives no verdict.

| Measure | Registered prediction | Producer mean (95% CI) | Difference (95% CI) | p, two-sided |
|---|---|---|---|---|
| Work term against `pass1_only` (bits) | producer better | 0.097 (0.052 to 0.147) | -0.074 (-0.099 to -0.043) | 0.0625 |
| Film-or-not term against the LOPO non-film rate (bits) | producer better | 0.133 (0.063 to 0.218) | -0.075 (-0.112 to -0.046) | 0.0625 |
| Scene term against the gold-context ceiling (bits) | producer better | 1.060 (0.886 to 1.252) | -2.072 (-2.281 to -1.915) | 0.0625 |
| Work term against the gold-context ceiling (bits) | not necessarily better | 0.097 (0.052 to 0.147) | -0.343 (-0.381 to -0.307) | 0.0625 |
| Scene term against the fitted gold-context forecast (bits) | producer better | 1.060 (0.886 to 1.252) | -1.490 (-1.613 to -1.377) | 0.0625 |
| Work term against the fitted gold-context forecast (bits) | not necessarily better | 0.097 (0.052 to 0.147) | -0.300 (-0.325 to -0.266) | 0.0625 |
| Switch F1, exact, against `pass1_only` | no better than `pass1_only` | 0.605 (0.333 to 0.832) | -0.020 (-0.142 to 0.095) | 0.75 |
| Switch F1, within one row, against `pass1_only` | no better than `pass1_only` | 0.913 (0.780 to 1.000) | 0.002 (-0.060 to 0.067) | 1.0 |
| Top scene in the gold set, against 0.80 | about 0.80 | 0.807 (0.758 to 0.852) | 0.007 (-0.042 to 0.052) | 0.8125 |
| Localizability AUROC, against 0.80 | above 0.8 | 0.839 (0.705 to 0.934) | 0.039 (-0.095 to 0.134) | 0.5625 |

## Handling counts

Section 5 of the registration requires these to be counted and reported, never repaired.
They come from each condition's `ledger.json`.

| Condition | Model calls | Pass-1 retries | Non-compliant pass-1 units | Frame mismatches | Pass-2 items missing | Refused |
|---|---|---|---|---|---|---|
| sample-1 | 47 | 0 | 0 | 0 | 0 | none |
| sample-2 | 47 | 0 | 0 | 4 | 0 | none |
| content-shuffle | 41 | not run | not run | 1042 | 0 | none |
| wrong-context | 41 | not run | not run | 11 | 4 | span-invalid: 1 |

Each sample covered 6 sessions in 41 pass-2 batches, and each control ran 41 pass-2 batches.
The two controls ran pass 2 only, as registered. Their ledgers record pass 1 as reused, so
they made no pass-1 calls. No pass-2 batch was retried in any condition. The four missing
wrong-context items come from two batches that returned 38 of 40 and 37 of 39 items. All
model calls in the four conditions were fresh; none came from a cache. The memorization
probe made 2 further calls.

No deviation is recorded. The launcher permitted a single attempt, its exit code is 0, and the
manifest state is `completed`.

## Limits of this record

- The limitations stated in advance in section 6 of the registration apply unchanged.
- The six participants were used once for this test. Whether their data may now be used for
  development is the owner's decision and is not made here.
- The numbers were read from the run's output, not re-derived. A check that recomputes them
  from the saved accounts would open the sealed rows again and was not done.

## Owner ruling, 2026-12-11

The owner released the six participants for development use. They can no longer serve as
held-out data for any claim.
