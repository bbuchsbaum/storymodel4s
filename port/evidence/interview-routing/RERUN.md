# Interview routing JVM witness

`InterviewRoutingJvmWitness.scala` runs production `TargetInduction.induce` at pinned Scala commit
`1355e4393bc4290a1e5204708dd3b176f628722f`. It supplies only abstract marker strings and
proposition sketches—no story text or participant material. Each input row remains in transcript
order with its text, discourse function and supplied proposition features. Its output preserves the
actual `MemoryAddress` distribution plus generated-detail count. The witness proves that every
detail atom from one input unit has that same distribution, avoiding repeated copies in the JSON
while retaining normalization artifacts.

The cases measure: a unique target with no close alternative, an other-specific episode,
unattached and ambiguous episodic placement, habitual and general-fact routing, and a discourse /
uninterpretable pair. The JVM witness fails if production reports any repetition, so it cannot
silently reuse an address through repetition routing.

Run only from a disposable standalone clone, twice, and compare the two JSON lines:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-interview-routing-jvm.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 1355e4393bc4290a1e5204708dd3b176f628722f
cp "$probe_root/port/evidence/interview-routing/InterviewRoutingJvmWitness.scala" \
  "$probe_clone/interview/src/test/scala/storymodel4s/interview/"
cd "$probe_clone"
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewRoutingJvmWitness' > run-1.log 2>&1
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewRoutingJvmWitness' > run-2.log 2>&1
rg '^\{"schema"' run-1.log > result-1.json
rg '^\{"schema"' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/interview-routing/results.json"
cd "$probe_root"
rm -rf "$probe_clone"
```

This is a pinned behavioral receipt for these synthetic inputs only. It does not validate the
lexical classifiers, establish a corpus rate, or imply that a distribution mass is calibrated.
