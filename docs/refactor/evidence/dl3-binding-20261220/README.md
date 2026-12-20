# DL3 recorded detail binding, 2026-12-20

The [replay guide](../../../guide/detail-account.md) runs an invented study from the admitted
unit strings, without a provider. The source and all three inventories, the cast and the
scripted reply decisions are fixed before reading the output. Use the same command twice
with different output paths. Account SHA-256 values matched in both runs and the verifier
independently rebuilt all three files against the recordings.

| Session | Units | Atoms | Hypotheses | SHA-256 of account bytes |
|---|---:|---:|---:|---|
| demo01 | 5 | 7 | 8 | `dd142bc4971da493747e0d118cf33e7c5591762fbb8d0ebbdab74ff2ccbe551a` |
| demo02 | 4 | 4 | 4 | `b44763a22569711cb3063f1df8de7714042f2daf23b7c041500380968b8bf11d` |
| demo03 | 5 | 6 | 6 | `b655cd5ba0970eea11ce7f143452ff3e1cb3ea78b95660c0e8f331100e3c533b` |

Both cast decisions in demo01 cite a participant cell. Its final detail has two competing
hypotheses with different grades. Demo02 keeps a broad interval separate from joint
support, a contradiction and a pending judgement on an unresolved reference. Demo03
retains unverifiable, gist with a major error, inference, unavailable, reviewer error and
external association. Across the 18 hypotheses the reader found 16 completed assessments
and two unassessed ones. The CLI refused a copy with one supported grade changed to
contradicted. Removing one recording from a copy of the recording store refused replay
before any output directory appeared.

## Discriminating controls

```sh
sbt -batch 'set ThisBuild / tlFatalWarnings := true' \
  'alignJVM/testOnly *DetailReferenceSuite' \
  'pipeline/testOnly *DetailBindingSuite *DetailBundleSuite *SourceCastCliSuite *StudyExecutionSuite'
python3 tools/agentmapping/test_run_export.py
python3 tools/agentmapping/test_detail_account.py
```

The focused Scala suites passed 8 and 59 tests respectively, with no failures or skips.
The driver passed 43 tests and the independent reader passed four. Each mutation compiled,
failed exactly the named test and left the rest of that suite passing. The first three
mutations preceded formatting. The unmutated sources were restored after each run.

| Change | Failing assertion | Other tests passing |
|---|---|---:|
| Remove frame equality | each alternative keeps its own context, cast and assessment | 7 |
| Accept invention from the packet | a missing or incomplete record cannot establish invention | 7 |
| Accept a participant tag outside the cited rows | only a cited row in the right role supports a cast decision | 7 |
| Permit another question's row | a row shown for another question in the same chunk is refused | 6 |
| Round the clock comparison to double | one sub-tick difference cannot become a valid clock link | 6 |
| Drop empty partial units | zero admitted claims in a partial unit is measured without becoming a complete answer | 29 |

## Bounded development replay

A separate demonstration selected the lexically first eligible tuning pair in each study
using [detail_demo.py](../../../../tools/agentmapping/detail_demo.py). No checking or reserved
session was selected or scored. The existing scene replies and 18 Sherlock detail replies
were reused. The authorized subscription driver recorded 33 FilmFestival inventory chunks,
34 Sherlock binding chunks and 13 FilmFestival binding chunks, using `claude-opus-5-5`.
All files, including recordings and the private receipts, stay under
`data/detail-delivery/20261220/studies/{sherlock,filmfestival}/`.
The DL2 manifests are `data/source-cast/run-3/inputs.json` and
`data/source-cast/filmfestival-20261220/inputs.json` with selectors `-` and `3` respectively.
The export, replay and verify commands use the guide's argument order. The independent
reader consumed each saved account. Both nested study hashes match the earlier offline
DL1 bundles.

| Quantity | Sherlock | FilmFestival |
|---|---:|---:|
| Units retained | 173 | 325 |
| Admitted DL1 details | 400 | 875 |
| Details in binding scope | 400 | 145 |
| Outside the selected film | 0 | 730 |
| Attempted | 351 | 120 |
| Search limited | 17 | 7 |
| Failed | 32 | 18 |
| Details with all member assessments completed | 350 | 120 |
| Competing references | 5 | 0 |
| Completed member assessments | 355 | 120 |
| Cited participant / speaker decisions | 173 / 81 | 42 / 20 |

The FilmFestival scope is the 59 units whose existing referent names the pilot film.
All 1,000 Sherlock and 104 pilot actions matched after declared ASCII edge trimming.
All recorded row times matched the study clock exactly. Two pilot rows lack usable DL2
timing. The packet preserves them. One Sherlock group of 12 answers was surrounded by
extra text. Refusals also include unknown contexts (13 and 15), a malformed meaning or row
list (6 and 2) and a source grade with no evidence (one in each study). Refusals were kept
without retries or reinterpretation. A member can be assessed even when its grade says
the record is inadequate. These are process counts. They do not establish accuracy.
