# Friends development adapter, 2026-12-20

Engineering check on one development sheet chosen by lexical order before reading results.
The [preparation commands](../../../guide/friends-study.md) used the [pinned
workbooks](../../../data/friends/source-manifest.json). The local run directory relative to
the private data root was `friends-delivery/20261220/study`.

- Rebuilding from the two workbook digests reproduced all eight input files byte for byte.
  An independent read recovered all 503 text rows and second labels from 74 runs and their
  UTF-16 offsets. It checked all 56 links against the edit list and all 52 descriptions,
  character lists and intervals against the original cells and adjacent onsets.
- The Scala cast reader recorded 52 rows, with 12 cast members, 195 member citations,
  eight role labels and zero refused rows. Every row had a cast participant. No speaker
  was asserted.
- The ordinary Scala segmenter produced 48 units. The Python bundle reader accepted a
  synthetic all-null control and, separately, a recorded development replay. One authorized
  subscription exchange answered all 48 units. Each field gave a scene for 43 units.
  In recall order among the located units there were four moves to an earlier narrative
  scene and five to an earlier referent scene. No human codes were scored.
- Requesting a test ID from the committed partition raised the sealed-read refusal before
  the instrumented workbook opener ran. The split and ledger stayed unchanged.

| Private artifact | SHA-256 |
|---|---|
| Input evidence | `963bb7b853a44b3523768974b8536c43595e4ba1d266408cb3876fb02513862d` |
| Scene export index | `7514da73bcc26c839794b767d717b0b4f127c5f60312d4903934547468668b17` |
| DL2 record | `0957be81d84f3235356f3f83510a4cb7aeeb91817c5a633e713369deda7c1b4e` |
| Recorded scene bundle | `a2e3088dad06cab99c7b4db0d7a2f5f0e8292a00d1431b382292f4c710d9fa85` |

## Repeat the content-free checks

```sh
bash tools/ci/python-tool-tests.sh
python3 -B -m unittest discover -s tools/recall-study/tests -p test_friends_guard.py
sbt -batch 'set ThisBuild / tlFatalWarnings := true' 'pipeline/testOnly storymodel4s.pipeline.agentmapping.TranscriptStudySuite'
```

The Python tools gate passed 1,075 tests and skipped two. The guard suite passed seven.
The JVM transcript suite passed nine. There were no failures. Five separately compiled
in-memory changes to the adapter each failed just one of the 17 adapter tests.

| Removed check | Failing test |
|---|---|
| Equal-distance ambiguity | `test_tie_does_not_become_a_match_by_position` |
| Broadcast difference | `test_clock_that_would_pass_five_second_join` |
| Exact known shifts | `test_synchronized_but_novel_drift_refuses` |
| Adjacent physical rows | `test_gaps_and_revisits_keep_separate_occurrences` |
| Guard call for default selection | `test_default_passes_exactly_one_id_to_the_guard` |

This check establishes input handling and replay. It does not measure recall accuracy,
verify the original edit against a video or establish timing on a scanner clock.
