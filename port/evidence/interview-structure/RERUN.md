# Interview structural-profile JVM witness

`InterviewStructureJvmWitness.scala` calls production
`ProfileScoring.profile(assessments, participantUnits, words, seconds, None)` at
`f276e8d68c9610abee593f0f283f4130f1329eda`. Its rows are synthetic and use only the abstract
token `AA`. `results.json` contains the compact machine-readable rows and the selected structural
outputs; it is not manual scoring, a participant finding, or cross-language parity evidence.

Run only from a disposable standalone clone:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-interview-structure-jvm.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach f276e8d68
cp "$probe_root/port/evidence/interview-structure/InterviewStructureJvmWitness.scala" \
  "$probe_clone/interview/src/test/scala/storymodel4s/interview/"
cd "$probe_clone"
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewStructureJvmWitness' > run-1.log 2>&1
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewStructureJvmWitness' > run-2.log 2>&1
rg '^\{"schema"' run-1.log > result-1.json
rg '^\{"schema"' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/interview-structure/results.json"
```

The fixture deliberately distinguishes repeated anchors from anchored situations; a four-situation
connected relation component from one isolated situation; situation and source-unit perceptual
grains; and repeated versus separate mental-state units. A 0.49 target-address distractor is not
admitted to the target structural strands. The second call is empty.
