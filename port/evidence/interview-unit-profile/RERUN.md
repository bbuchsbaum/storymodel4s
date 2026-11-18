# Interview unit-profile JVM witness

`InterviewUnitProfileJvmWitness.scala` calls production
`ProfileScoring.profile(assessments, participantUnits, words, seconds, None)` at
`b525b1e96a5d58d4586f60cb9730c7cbacb1a54f`. The witness is synthetic and contains only the
abstract token `AA`. `results.json` is its compact, machine-readable input mapping and exact
JVM output.

Run it only from a disposable standalone clone:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-unit-profile-jvm.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach b525b1e96
cp "$probe_root/port/evidence/interview-unit-profile/InterviewUnitProfileJvmWitness.scala" \
  "$probe_clone/interview/src/test/scala/storymodel4s/interview/"
cd "$probe_clone"
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewUnitProfileJvmWitness' > run-1.log 2>&1
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewUnitProfileJvmWitness' > run-2.log 2>&1
rg '^\{"schema"' run-1.log > result-1.json
rg '^\{"schema"' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/interview-unit-profile/results.json"
```

The mixed call has target and post-probe units, one simultaneously target and other-specific unit,
two semantic units (including `RepeatedOrCategoric`), repetition and unresolved units, a
missing-count target assessment, and a duplicated target unit. The second production call is
empty. This is a synthetic JVM behavior witness, not manual-scoring validation, a participant
finding, or cross-language parity evidence.
