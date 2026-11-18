# Interview induction JVM witness

`InterviewInductionJvmWitness.scala` calls production `TargetInduction.clusterAssignments` and
`TargetInduction.induce` at pinned Scala commit `637121645af2a0623b7e4531506e4935aae8c8c9`.
All strings are synthetic abstract symbols and lexical markers, not participant data. The witness
replaces each segmented unit's proposition sketch with the JSON-visible supplied features and
revalidates the graph before production induction. The JSON records ordered continuity features,
cluster placements, selected target cluster, and retained alternative clusters.

Run only from a disposable standalone clone:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-interview-induction-jvm.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 637121645af2a0623b7e4531506e4935aae8c8c9
cp "$probe_root/port/evidence/interview-induction/InterviewInductionJvmWitness.scala" \
  "$probe_clone/interview/src/test/scala/storymodel4s/interview/"
cd "$probe_clone"
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewInductionJvmWitness' > run-1.log 2>&1
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewInductionJvmWitness' > run-2.log 2>&1
rg '^\{"schema"' run-1.log > result-1.json
rg '^\{"schema"' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/interview-induction/results.json"
```

The five cases exercise continuity stay, continuity return, unattached placement, two-way
ambiguity, and target selection where the two non-seed clusters have equal production scores.
This is a reproducible behavior witness, not a claim that lexical markers establish episode truth.
