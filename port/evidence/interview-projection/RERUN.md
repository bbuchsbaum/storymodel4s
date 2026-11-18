# Interview projection JVM witness

`InterviewProjectionJvmWitness.scala` calls production `AtomProjection.fromUnit` at
`0b034c4ad919d1095268e41b3e0d2c74ee82f78c`. It uses abstract tokens only, then replaces the
segmented unit's proposition sketch with the JSON-visible supplied graph features. It records the
projection's detail kinds, produced order, original unit evidence spans, and observed count mass.
It is a production behavior witness, not a claim about real-language parsing or participant recall.

Run only from a disposable standalone clone:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-interview-projection-jvm.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 0b034c4ad919d1095268e41b3e0d2c74ee82f78c
cp "$probe_root/port/evidence/interview-projection/InterviewProjectionJvmWitness.scala" \
  "$probe_clone/interview/src/test/scala/storymodel4s/interview/"
cd "$probe_clone"
sbt 'interviewJVM/Test/scalafmt' 'interviewJVM/Test/compile'
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewProjectionJvmWitness' > run-1.log 2>&1
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewProjectionJvmWitness' > run-2.log 2>&1
rg '^\{"schema"' run-1.log > result-1.json
rg '^\{"schema"' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/interview-projection/results.json"
```

The first graph supplies a predicate, one agent, place, and time without duplicating a location
participant. The second is an empty, cue-free `QQ` graph and must fall back to one Statement
attribute detail. The third supplies place and time without a predicate, separating anchors from
event projection. The tokens contain no lexical content corresponding to the supplied graph fields.


On the identical `RR` input Python records two ungrounded anchor readings and produces zero
details. On a separate input containing the literal labels `L1` and `K1` it produces the place
and time details at their own spans without creating an event. The latter checks the Python
grounding rule; use the `RR` comparison for the cross-language difference.
