# DL1 detail inventory on real Sherlock recall, 2026-12-11

This directory records ticket DL1-7: the recall detail layer (DL1) in the Scala study bundle for
real Sherlock recall, made through the subscription driver and reproduced offline. It holds
counts and hashes only (`receipt.json`). The exports, replies, recordings and bundles hold
recall text and stay in the ignored data directory
(`data/preview/20261210/detail-sherlock/`), as design rule 14(d) requires.

## What was run

All commands ran from a `git archive` export of main `5448ecea8`, with a `COMMIT` file.

1. Detail export from the Sherlock scene pack (11 participant sessions, 1,744 units), ten
   units per chunk:
   `agentDetailStudyExport SCENE_EXPORT claude-opus-5-5 10 DETAIL_EXPORT`.
2. Live run on the owner's subscription:
   `tools/agentmapping/run_export.py DETAIL_EXPORT DETAIL_CACHE --model claude-opus-5-5
   --jobs 4 --receipt RUN_RECEIPT`.
   179 chunks, 179 calls, every chunk accepted on its first try, 526 s.
3. Twice, into fresh directories: `agentHarnessImport` of the scene cache and of the detail
   cache, then
   `agentStudyBundle SOURCE.csv PARTS.json SCENE_EXPORT RECORDINGS claude-code-cli BUNDLES
   DETAIL_EXPORT`. Each build reported `bundles=11 modelCalls=0`.
4. The driver run again over the same export and cache: `calls=0`.

## Results

- The two offline builds wrote the same 11 bundles byte for byte; their SHA-256 are in
  `receipt.json`. This is the ticket's acceptance.
- `tools/agentmapping/study_bundle.py` (pull request 29) accepts all 11 detail blocks.
- Units: 1,715 answered, 10 partial, 19 omitted, 0 unparsable.
- Atoms: 4,847 admitted, 10 refused (0.21%): 5 unknown kind, 4 quote found more than once,
  1 quote not found. The pilot's stop rule was refusals above a tenth of atoms.
- The admitted atoms cover 87.1% of the measured recall code units (132,318 of 152,000; only
  answered and partial units are measured). Counting the 19 omitted units' 1,451 code units as
  uncovered gives 86.2% of all recall code units.

## Limits

- `liveRun.seconds` and `liveRun.jobs` in the receipt come from the run's command line and log,
  not from the driver receipt it hashes. `offlineReplay.modelCalls` is the bundle command's
  printed line, which is a constant on a replay-only code path; that no model is called there
  is established by reading the code, not by a counter.

- Model replies are not deterministic. A one-participant pilot run earlier the same night on
  the same prompts gave 229 atoms for the session for which this run gave 234. Exact
  reproduction holds for a replay of the recorded replies, not for a new live run.
- Before that pilot, a first attempt named the model by its alias `opus`; the client reported
  `claude-opus-5-5`, and the driver refused to record the reply after one call. A detail
  export must name the model exactly as the client reports it.
- The bundle records no checksum of the replies it was read from (follow-up
  `bd-01M9HKS48G93SYTDBC0H17MJMC`), so these hashes prove reproduction from these recordings,
  not which replies they were.
- No accuracy is claimed. This is development work on seen data: the inventory has not been
  compared with a human coding of the same recall.
