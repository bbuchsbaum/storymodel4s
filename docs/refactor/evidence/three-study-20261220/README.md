# Three study replays, 2026-12-20

The [same command](../../../guide/detail-views.md#replay-one-session-from-each-study) rebuilt
one development session per study. Each run started with timed descriptions and recall
text, used recorded replies, and wrote the same bundle and three analysis tables. The
independent [reader](../../../../tools/agentmapping/detail_views.py) checked the embedded
account against a new reconstruction and recalculated all three views. Each output
`receipt.json` records the coverage of that session and explains unavailable fields.

These are counts from individual development records. The studies differ in event scale,
segmentation and search scope. The counts do not estimate accuracy or support comparisons
of participants' memory.

## What the records contain

| Measurement | Friends | Sherlock | FilmFestival |
|---|---:|---:|---:|
| Recall units | 48 | 173 | 325 |
| Answered / partial / omitted / unparsable | 48 / 0 / 0 / 0 | 172 / 1 / 0 / 0 | 311 / 5 / 8 / 1 |
| Admitted details | 168 | 400 | 875 |
| Correspondence rows including processing outcomes | 168 | 405 | 875 |
| Assessments completed / unavailable / refused | 144 / 13 / 11 | 355 / 18 / 32 | 120 / 737 / 18 |
| Supported hypotheses | 87 | 289 | 77 |
| Source rows / eligible / assessable | 52 / 52 / 52 | 1,000 / 1,000 / 1,000 | 104 / 103 / 99 |
| Definite support / uncertain / no evidence | 29 / 0 / 23 | 232 / 158 / 610 | 53 / 7 / 39 |
| Unassessable / excluded | 0 / 0 | 0 / 0 | 4 / 1 |
| Rows with a cast participant | 52 | 926 | 72 |
| Rows with any speaker / identified speaker | unavailable | 698 / 664 | 42 / 25 |
| Scan bins with a unit / detail onset | unavailable | 614 / 583 of 716 | unavailable |

A detail can have several hypotheses. A source row needs a supported, definite single or
joint reference under `supported-definite-row/v1`. Several details can support the same
row. A missing citation cannot distinguish forgetting from incomplete extraction or search.

- **Friends.** The [guarded adapter](../friends-adapter-20261220/README.md) chose the first
  development sheet in lexical order. The workbook hashes cover entire archives, and the
  reader decodes their shared strings. It opened only that participant worksheet. The ten
  test worksheets remained closed. The [transcript check](../transcript-detail-20261220/README.md)
  preserved the automatic segmentation through inventory, binding and readback. Storyboard
  slots establish presence only. Second labels do not give individual word onsets or link
  speech to scans.
- **Sherlock.** Five details have two hypotheses. The supplied units and [declared release
  clock](../recall-volumes-20261013/README.md) permit onset projection at 1.5 seconds per
  bin. For both layers 92 bins lack a word onset. A further 10 unit bins and 41 detail
  bins contain only uncovered onsets. The check does not verify acquisition triggers.
- **FilmFestival.** The supplied units cover a whole session. The packet covers film 3
  only. Of 875 details, 730 were outside this binding run and seven more had limited
  search. Two [annotation rows](../dl2-source-cast-20261220/README.md) lack intervals.
  One separator is excluded. Interpolation within utterances supplies no verified
  word-to-scan link.

Only Friends carries a reconstructed continuous transcript. Sherlock and FilmFestival
retain offsets within the supplied material. All three use annotation evidence. None
has independent audiovisual verification, word-duration allocation or held-out scoring.

## Friends processing outcomes

One approved development session used 20 recorded subscription exchanges, one for scenes,
five for inventory and 14 for binding. All replays made zero model calls. All 48 units
received answers. No proposed quote failed admission. Of the 168 bindings, 146 were
attempted, 11 had limited search and 11 failed. The latter used ten unknown contexts
and one invalid meaning or evidence count. Two attempted bindings lacked an assessment.
All of these outcomes remain in the tables. The 144 completed assessments include 87
supported, 34 unverifiable, 10 recaller inferences, seven gist detail errors and six
external. The actor field cites a participant 75 times, has no actor 64 times and remains
unresolved 29 times.

## Reproduction checks

The private results are under `data/friends-delivery/20261220/verified/<study>`.
The SHA-256 values below cover the outer report and the table receipt respectively.
The latter binds the three table files. Neither covers the variable build logs.

| Study | Replay receipt | Table receipt |
|---|---|---|
| Friends | `4338b43df87a088b6d68f209998f3e31517bb9794f7129620e24b526988df670` | `22b8b7df5858fe9dc587d51f94661d9db236cbb54a778de2b990089e7623af2b` |
| Sherlock | `5e8244ea19715bf0ed075e2ef0696692107fac340f4fc66dac5c1078f01923e3` | `1c4692128c1ec45d0d6ec6dab1eb04bb3ff57e1f38a47b17be9cc66512cb90e0` |
| FilmFestival | `a2f355f1f8664c67efe57d237a30ff4bbbf33b93a16bfc850304ea310af6474e` | `9da0a39ca64e05a68f42cb09661316e6b813d81eb27aba73e7e74101a70f0379` |

The account, bundle and three tables for each session matched their prior saved versions
byte for byte. So did the Sherlock onset matrices. A separate count joined the 1,443
detail IDs to all 1,448 correspondence rows, then recovered the definite source sets from
the original binding members.

A clean clone at `a7421ca6d` reproduced all 27 files across the three output directories,
including the top-level receipts and the Sherlock clock inputs. Hashes of 166 saved input,
export, recording and account files matched before and after replay. Running the Python
reader alone reproduced every table and table receipt. The public ferry example agreed
with its hand calculation.

```sh
bash tools/ci/python-tool-tests.sh
python3 -B -m unittest discover -s tools/agentmapping -p test_replay_detail_views.py
python3 -B -m unittest discover -s tools/recall-study/tests -p test_friends_guard.py
```

The local Python tools gate passed 1,086 tests, including all 16 replay tests, and skipped
two. The separate Friends guard suite passed seven tests. Each of five in-memory mutations
compiled, failed the named test and passed the other 15.

| Change | Test |
|---|---|
| Skip byte equality | `test_changed_export_bytes_refused` |
| Accept a symlinked file | `test_symlinked_saved_file_refused_even_when_identical` |
| Accept a redirected subdirectory | `test_no_traversal_of_redirected_session_directories` |
| Count presence as speech | `test_presence_and_unavailable_speaker_and_clock_are_separate` |
| Count all missing bins as uncovered | `test_matrix_reports_empty_and_uncovered_bins_separately` |
