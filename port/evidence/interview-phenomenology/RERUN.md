# Interview phenomenology JVM witness

`InterviewPhenomenologyJvmWitness.scala` calls production
`ProfileScoring.phenomenology(assessments, ratings, participantUnits)` at
`2ea4ad3d93b04095b068bf4d8471f7cbf3dfd588`. Its synthetic rows use only the abstract token
`AA`. `results.json` is a machine-produced Scala/JVM witness, not manual scoring, a participant
finding, or cross-language parity evidence.

Run only from a disposable standalone clone:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-interview-phenomenology-jvm.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 2ea4ad3d9
cp "$probe_root/port/evidence/interview-phenomenology/InterviewPhenomenologyJvmWitness.scala" \
  "$probe_clone/interview/src/test/scala/storymodel4s/interview/"
cd "$probe_clone"
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewPhenomenologyJvmWitness' > run-1.log 2>&1
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewPhenomenologyJvmWitness' > run-2.log 2>&1
rg '^\{"schema"' run-1.log > result-1.json
rg '^\{"schema"' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/interview-phenomenology/results.json.tmp"
jq -e . "$probe_root/port/evidence/interview-phenomenology/results.json.tmp" > /dev/null
mv "$probe_root/port/evidence/interview-phenomenology/results.json.tmp" \
  "$probe_root/port/evidence/interview-phenomenology/results.json"
```

The mixed call covers three assessed units and two unassessed eligible units. It repeats
`DirectMemory` within one source unit, unions `sourceMonitoring` with experiential statements,
and makes `Unknown` positive only through the latter. A zero reliving rating remains observed.
The second call has no assessments but retains a nonmissing explicit reliving rating while both
derived rates remain missing. The production `TargetInduction.assess` case joins the synthetic
lexicon fragments `I remember`, `photo`, and `my mom said` in one unit; it records the resulting
first-person flag and first-match source-monitoring kind.
