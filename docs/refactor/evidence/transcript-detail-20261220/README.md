# Detail replay with an ordinary transcript, 2026-12-20

[Preparation and use](../../../guide/ordinary-transcripts.md#extract-details-without-changing-offsets)
uses the same scene export, inventory recipe, binding and study bundle as the existing commands.
Given an automatically segmented study, the inventory index adds each session's `rawSha256`.
The private session carries its full `transcript` descriptor. The inventory prompt remains
recall-only and one line per unit. A supplied-unit export has neither addition. The detail
reader checks the transcript descriptor against a fresh segmentation and the index against
the original bytes. The bundle reader compares the complete recall inventory, including the
artifact that defines word identity.

## Synthetic checks

```sh
sbt -batch 'set ThisBuild / tlFatalWarnings := true' 'pipeline/clean' \
  'pipeline/testOnly storymodel4s.pipeline.agentmapping.DetailStudySuite storymodel4s.pipeline.agentmapping.DetailBundleSuite storymodel4s.pipeline.agentmapping.DetailReplySuite storymodel4s.pipeline.agentmapping.TranscriptStudySuite storymodel4s.pipeline.agentmapping.StudyExecutionSuite'
python3 -B -m unittest discover -s tools/agentmapping -p test_friends_study.py
```

The five JVM suites passed 124 tests with no failures or skips. The adapter suite passed 18.
The positive replay checks repeated phrases after a blank line and a non-BMP character, with
distinct UTF-16 positions and one set of unit IDs across the scene and detail blocks.
The committed supplied-unit bundle still matches byte for byte.

Each change below compiled separately and failed the named test alone in its suite.

| Temporary change | Test | Sibling passes |
|---|---|---:|
| Accept any nonempty scene prompt | even a rehashed added instruction must match the regenerated transcript prompt | 28 |
| Compare only whether a raw pin exists | a stale detail transcript pin is rejected even when raw variants have the same units | 28 |
| Compare only segmentation before reading recordings | a different transcript with identical canonical units cannot borrow a scene inventory | 28 |
| Restore comparison by segmentation and unit IDs alone after replay | the same supplied units with another input artifact cannot borrow a detail reading | 30 |
| Select the wrong worksheet after authorization in a synthetic workbook | `test_reader_opens_only_the_two_storyboards_and_the_authorized_sheet` | 17 |

## Development readback

The single Friends development scene bundle from the [adapter check](../friends-adapter-20261220/README.md)
and the later inventory bundle agree on every field apart from the added detail block.
The independent reader checked 48 units and 168 admitted details. The 52-row cast record
also matched the one in the resulting account. The inventory bundle SHA-256 was
`0ea4d44d23fed0e4ab229c4319004ec8f99c1c936ebfd81bd0821dc8d30817e5`.
No test sheet or human scoring field was used to construct this evidence.
