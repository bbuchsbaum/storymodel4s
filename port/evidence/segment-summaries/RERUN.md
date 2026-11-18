# JVM segment-summary lexical witness

This probe executes the production `StorySourceView` and
`SemanticDistance.lexicalJaccard` at storymodel4s commit
`565dc958caefa9e76fa03782a99368ddaac53b7a`.  Its one segment has the synthetic support token
`anchor`.  The stated case selects `violetmarker` and retains `ambermarker` as its alternative;
the remaining cases use each `SummaryGap` reason.  No story or recall excerpt is used.

The accepted summary contributes to the bridge's segment description and hence its source lemma
set: `winnerDistance` is 0.5 in the stated case, while the rival remains 1.0.  Every typed gap
has no accepted summary, so the winner and rival distances are 1.0 while `supportDistance` remains
0.0.  The 0.5 stated support/winner distances arise from the two source terms (`anchor` and
`violetmarker`); this explicitly checks that source support remains part of the same live score.

Reproduce from the repository root:

```sh
set -e
repo=$(pwd)
probe=$(mktemp -d /private/tmp/storymodel4s-segment-summaries.XXXXXX)
git clone --shared --no-checkout "$repo" "$probe"
git -C "$probe" checkout --detach 565dc958caefa9e76fa03782a99368ddaac53b7a
cp "$repo/port/evidence/segment-summaries/SegmentSummaryJvmEvidence.scala" \
  "$probe/fixtures/src/test/scala/storymodel4s/fixtures/"
cd "$probe"
for run in 1 2; do
  sbt -Dsbt.supershell=false \
    'fixturesJVM/Test/runMain storymodel4s.fixtures.SegmentSummaryJvmEvidence' > "run-$run.log" 2>&1
  rg '^\{"schema"' "run-$run.log" > "run-$run.json"
done
cmp run-1.json run-2.json
jq . run-1.json > normalized.json
jq -e --slurpfile saved "$repo/port/evidence/segment-summaries/results.json" \
  '. == $saved[0]' normalized.json
```

The two executions emitted byte-identical JSON and each exited zero.  This is a local synthetic
lexical-scoring witness only.  It does not validate summary derivation, provider execution,
calibration, candidate policy, inference, or a Python implementation.
