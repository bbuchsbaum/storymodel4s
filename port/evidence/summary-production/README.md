# Summary production checks

The reference is StoryModel4s commit `80a4bc5a69000910eedb5fbc70523bfdf841d5ea`.
Both production-facing JVM suites ran in a standalone clone.

| Suite | Passed | Failed or errored | Relevant behavior |
|---|---:|---:|---|
| `storymodel4s.acquire.ResolveSuite` | 22 | 0 | Candidate-specific acceptance, independent providers, evidence, missing scores, blocking findings and the probability bands |
| `storymodel4s.document.ChartProposalProviderSuite` | 33 | 0 | Declared title and whole-document support, unestablished and absent titles, and a segment whose identity survives a missing summary |

Run these commands in a standalone checkout of the reference commit.

```sh
sbt -Dsbt.supershell=false \
  'acquireJVM/testOnly storymodel4s.acquire.ResolveSuite' \
  'documentJVM/testOnly storymodel4s.document.ChartProposalProviderSuite'
```

The Python checks run from `port/`.

```sh
uv run pytest -q tests/test_summary_resolution.py tests/test_story_title.py tests/test_segment_summaries.py
```

The threshold cases exercise 0.4 and 0.7 on the same candidate whose acceptance basis
was supplied. A separate control removes the raw score used to construct a calibrated
claim. The gap reason distinguishes a decision that could not be emitted from one the
resolver declined to accept. The title cases check whose declaration licensed the title,
which source occurrence it describes, and what happens to retrieval when the rule abstains.

The two languages run their own assertions. The scores in the [lexical JVM comparison](../segment-summaries/RERUN.md)
remain the direct comparison of emitted descriptions through the scorer. This workflow
tests recorded evidence and rule behavior. It does not establish the accuracy of a
provider's proposed description or fit a calibration model.

## Repeated-provider comparison

The [JVM probe](SummaryVoteWitness.scala) calls the production resolver for the Summary
family. Two candidates receive one independent provider each, raw score 0.5 on the
same scale, and candidate-specific calibration 0.95. When cobalt is listed first,
Scala accepts cobalt. Repeating the identical amber observation changes the accepted
value to amber. A genuinely independent third provider also selects amber.
[Recorded JVM output](votes.json)

Python keeps the equal and repeated-provider cases unresolved. The independent
third provider selects amber. Reversing the input order also preserves the Python
decision. The saved request identifies the actual submitted order.

To reproduce the Scala comparison in the reference checkout, copy
`SummaryVoteWitness.scala` to `acquire/src/test/scala/storymodel4s/acquire/` and run
`sbt 'acquireJVM/Test/runMain storymodel4s.acquire.SummaryVoteWitness'`.
