# Traditional interview scoring JVM witness

`InterviewTraditionalScoringJvmWitness.scala` is an executable synthetic witness against
`b0fa09a1f02cbe2e712991669b3229650ada861c`. It calls the production
`TraditionalScoring.score` on validated `InterviewModel` values. The source contains only abstract
tokens (`AA`); all transferable numeric input (detail mass, address/facet weights, phase) and all
reported output are in `results.json`.

Rerun in a disposable standalone shared clone; this repository must not be used as the build tree:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-ai-score-jvm.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach b0fa09a1f
cp "$probe_root/port/evidence/interview-scoring/InterviewTraditionalScoringJvmWitness.scala" \
  "$probe_clone/interview/src/test/scala/storymodel4s/interview/"
cd "$probe_clone"
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewTraditionalScoringJvmWitness' > run-1.log 2>&1
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewTraditionalScoringJvmWitness' > run-2.log 2>&1
rg '^\{"schema"' run-1.log > result-1.json
rg '^\{"schema"' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/interview-scoring/results.json"
```

The witness covers mixed target/unresolved placement, other-episode and semantic external scores,
ignored repetition, pure missing placement, an observed-zero detail under modal hard counts, an
empty account, a `1e-18` count mass with complementary unresolved mass, a `1e-18` target-address
weight at ordinary count mass, and a missing count mass. It establishes only
these synthetic JVM scorer results at this source revision; it does not establish manual-scoring
validity, calibration, participant behavior, or broader cross-language parity.
