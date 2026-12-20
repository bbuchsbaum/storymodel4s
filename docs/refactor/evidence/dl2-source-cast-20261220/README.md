# DL2 source cast review and two-film coverage

On 2026-12-20 the owner delegated the three-scene check to Codex. I accepted all three
Sherlock scenes against the annotation. I also ran the FilmFestival pilot on film 3 and
checked the resulting Scala record against its cited source. This is engineering evidence
for [DL2](../../../plans/2026-11-16-detail-mapping-plan.md#dl2-source-cast-and-row-record).
No participant recall entered either build. The [receipt](receipt.json) gives hashes and counts.

## Sherlock review

The original [slice 1](../dl2-sherlock-cast-20261219/README.md) inputs and outputs are unchanged.
The decisions are in the private file `data/source-cast/run-2/spotcheck-review.md`. The sheet
matches the TSV for all 57 rows. I found no incorrect tag relative to the source columns.

| Rows | Decision | Evidence |
| --- | --- | --- |
| 87–97 | Accept | 16 participant tags, including 11 unnamed roles. Speakers alternate between roles in 89–93. Row 95 is explicitly empty. Only one of the two participants speaks in 97. |
| 314–338 | Accept | 37 participant and 22 speaker tags. At 316 the participant, focus and action cells support the spelling correction. The original spelling survives as an alias. Row 319 retains both speakers. |
| 784–804 | Accept | 39 participant and 16 speaker tags. The recurring interlocutor has one designation. References in the action do not add that person to the participant list in 799, 800 or 803. |

The earlier phone and warehouse annotations, especially 734–737, support one local
designation for the interlocutor. This does not establish a biometric identity. Role labels
alone never join people across rows. The empty marker stands alone all 32 times, with blank
focus and speaking cells. It means no participant annotated on screen. There is no independent
guarantee about extras. The second speaker alias also fits its participant and action at 600.

I compared the two tag lists, empty flag, action pointer, part, interval and number of each
of the 1,000 recorded rows with the TSV and label rules. Run 3 changes the reviewer field in
a copy of the labels. The record differs from run 2 only in the labels hash, coverage only
in the record hash. Repeating both builds reproduced the bytes.

## Coverage

| Measure | Sherlock | FilmFestival, film 3 |
| --- | ---: | ---: |
| Timed rows / source rows | 1,000 / 1,000 | 102 / 104 |
| Cast participant / source rows | 926 / 1,000 (92.6%) | 72 / 104 (69.2%) |
| Cast participant / timed rows | 926 / 1,000 | 72 / 102 (70.6%) |
| Any participant / timed rows | 968 / 1,000 | 92 / 102 |
| Any speaker / rows overlapping recognized words | 654 / 703 (93.0%) | 39 / 46 (84.8%) |
| Cast speaker / rows overlapping recognized words | 622 / 703 | 23 / 46 |
| Speaker tagged without recognized words | 44 | 3 |

A cast participant has a name or a consistent source designation. An unnamed role counts
only toward the broader measures. The denominator for dialogue comes from the recognizer
independently of the speaker proposals. A row with any speaker can still omit other speakers.
These are counts of available tags. No one tested speaker accuracy against audio or checked
visibility frame by frame.

## FilmFestival pilot

The [adapter](../../../../tools/source_cast/filmfestival.py) reads the pinned JL table and
the [frozen proposals](../../../../tools/source_cast/the_boyfriend.proposals.tsv) for
segments 117–220. Codex proposed positions from the source annotation's referring forms and
speech cues in this session. There was no separate provider request. The proposal file has
one row per segment. A participant position is a zero-based start in the description. A
speaker pair gives a mention start and a speech cue start. A dash means no proposal.

The resolver derives the label from the cited words. Within this annotation, it distinguishes
one recurring definite female designation and two explicit, contrasting male designations
(segment 188). It leaves unqualified male references as roles, even after the change of
character. Delivery and telephone roles stay unnamed. A bare dialogue heading also stays
a role. These are within-text choices under [ADR 0012](../../../adr/0012-entity-identity-by-referring-form.md)
and [ADR 0024](../../../adr/0024-cross-modal-referent-identity.md). They grant no cross-modal
identity. Neither a matching descriptor nor word overlap identifies a voice.

The private `evidence.json` links each local row to its original segment, scene, description
column, source hash, offsets and acceptance or refusal. The derived table carries the action
cell, source hash and segment. Its participant and speaker columns are derived, unlike
Sherlock's. The Scala command checks this table. The reporting step reproduces the projection
and checks each ID, tag, citation count, interval and refusal against the record.

Of 179 proposals, five were refused. Four lack an accepted speech cue for the proposed speaker
(152, 170, 175, 181). One repeats a role in 181. The first role tag survives, but this format
cannot count both people. A missing tag does not assert an empty scene. Two further participant
tags remain in the evidence only. Segment 219 has no end and 220 starts before 219. The
adapter retains their raw values and withholds both intervals. Scala refuses both rows as
invalid times. Any other backward start or missing end fails the projection.

The pilot uses the [existing film 3 clock](../../../../tools/filmfestival/ff_time.py),
clip seconds = annotation seconds − 534 + 0.3. Moving the row times by up to 1.5 seconds
in half-second steps gives 76.6%–86.0% speaker coverage. We kept the existing offset.
Zero-duration words contribute no interval. This pilot covers one film only. Replaying it
does not establish transfer to a new film.

## Reproduction

Use the reviewed private root as `D` and choose new output paths. The two source records
are separate from the milestone 1 owner's usability test. The required input hashes and
output hashes are in the receipt. The FilmFestival directory must not already exist.

```sh
S="$D/source-cast/run-3"
W="$D/transcription/unified-v1/full/whisper_mlx/sherlock"
F="$D/source-cast/filmfestival-replay"
python3 tools/source_cast/filmfestival.py prepare "$D" "$F"
sbt -batch \
  "pipeline/runMain storymodel4s.pipeline.SourceCastCli build $S/inputs.json $S/new-record.json" \
  "pipeline/runMain storymodel4s.pipeline.SourceCastCli build $F/inputs.json $F/record.json"
python3 tools/source_cast/coverage.py --record "$S/new-record.json" \
  --words "1=$W/Sherlock_part1_imovie/words.tsv" --words "2=$W/Sherlock_part2_imovie/words.tsv" \
  --out "$S/new-coverage.json"
python3 tools/source_cast/filmfestival.py report "$D" "$F"
bash tools/ci/python-tool-tests.sh tools/source_cast
```

The clock guard in `SourceCastCliSuite` was exercised on a reset followed by another valid
row. Deleting the reset rejection failed only the no-publication test. Bypassing the direct
part-start check failed only the direct-construction test. Each mutant compiled and passed
its other 13 tests. The fixed suite passed all 14. The independent speaker test also detected
an earlier rule that could attach a later subject's speech to the first mention.

## Sources and use

Sherlock follows the [recorded annotation lineage](../../../data/sherlock/annotation-lineage.json).
FilmFestival uses [Lee and Chen (2022)](https://doi.org/10.1038/s41467-022-31965-2),
the [filmfest annotation release](https://doi.org/10.5281/zenodo.6574792) and the
[recorded clip](../../../data/filmfestival/media-manifest.json). See the
[corpus terms](../../../data/filmfestival/README.md).

> Derived from openly released research data. Where the upstream release carries no explicit
> licence, it is used here for non-commercial academic research under an open-science reading, with
> attribution to the original authors. No source bytes are redistributed. The original authors have
> not reviewed or endorsed this use.
