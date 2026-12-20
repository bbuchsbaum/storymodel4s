# DL2 slice 1: the Sherlock cast and row record

Run on 2026-12-19 on branch `claude/dl2-cast-20261219`. `receipt.json` holds the hashes and
counts. The inputs and outputs stay under the ignored `data/source-cast/run-2/`. This file holds
counts and hashes only, never annotation or recall text.

Run 2 follows the cold review of `aa1fca48b`. The checked types now bind each citation to its
column role and each alias to a license from the reviewed labels. The manifest declares the
parts, and the command emits every count below. Run 1 (`data/source-cast/run-1/`) is kept for
comparison. The record bytes changed: the summary gained three counts. Its rows, cast and parts
are equal to run 1. The coverage bytes changed only in the record hash they cite.

## What ran

1. `sbt 'pipeline/runMain storymodel4s.pipeline.SourceCastCli build INPUTS RECORD'` at commit
   `a0142fff0`. `INPUTS` pins the annotation table and the reviewed labels file by SHA-256 and
   declares part 2 to start at row 483.
2. The same command again into a second file. The two records are byte-identical.
3. `python3 tools/source_cast/coverage.py` over the record and the two Whisper word tables.
   A second run is byte-identical too.

## The record

- All 1,000 rows have a record; no row was refused.
- The cast has 17 members: 16 named characters and 1 designation, with 2,194 citations. Every
  labelled character has at least one row.
- 28 role labels tag unnamed participants. They are not cast members (ADR 0027 §2).
- 32 rows are explicitly empty: their only participant entry is the empty marker.
- 926 rows (92.6%) have a cast participant; 968 (96.8%) have some participant; 82 have an
  unnamed participant.
- 698 rows have a speaker; 34 of them have only unnamed speakers.
- 3 rows have a speaker who is not in the row's participant list.
- 2 speaker tags resolved through an alias. Each records the written form.
- The clock resets exactly at the declared boundary, row 483, and nowhere else: rows 1-482 are
  part 1 and rows 483-1000 are part 2.

## Coverage against speech

A dialogue row is a row whose interval overlaps at least one recognized word on its part.

- 703 rows are dialogue rows. 654 of them (93.0%) carry a speaker tag.
- 44 rows carry a speaker tag but overlap no recognized word.

## Which clock

The recognizer ran on the same two media files as the presentation edition (same SHA-256). The
recorded crosswalk (`docs/data/sherlock/timebase-repair.json`) maps annotation seconds to part
seconds by the identity. The coverage script checks this rather than assuming it. It shifts the
annotation times by -10 s to +10 s in 0.5 s steps and measures how often "has a speaker tag"
agrees with "overlaps a word".

- Part 1: agreement is highest at 0 s (0.919). It falls to 0.801 at -2 s and 0.842 at +2 s.
- Part 2: agreement is 0.896 at 0 s and highest at +0.5 s (0.907). It falls to 0.824 at -2 s
  and 0.855 at +2 s.
- At 0 s, speaker rows hold about 2.5 words per second and other rows about 0.1.

The annotation times are whole seconds, so a 0.5 s peak is below their resolution. The coverage
numbers use the identity clock, which the crosswalk records and the evidence supports.

## Limits

- The labels file is a draft. The owner's spot-check of three scenes is still owed.
- Aliases apply only to the `Name - Speaking` column. `Name - All` needed none. `Name - Focus`
  is not read; it has its own spelling variant of one name.
- Tags cite annotation cells only. Speech spans and frames are not yet cited.
- The FilmFestival film named by the DL2 exit is not covered by this slice.
