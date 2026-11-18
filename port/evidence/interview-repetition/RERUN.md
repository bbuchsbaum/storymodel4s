# Interview repetition JVM witness

`InterviewRepetitionJvmWitness.scala` runs production `TargetInduction.induce` at pinned Scala
commit `20c99749d3625a7a7246527b9407d3553fc39ed7`. It supplies synthetic marker sentences and
explicit proposition sketches only. Each case has two episodic units and `AtomProjection` produces
exactly two details per unit: an event occurrence and a spatial fact. The witness deliberately
orders the supplied detail vector as spatial fact at detail ordinal zero (one), then event
occurrence at ordinal one (two). The source text and supplied sketch explicitly name the different
synthetic places (for example `locus zero` then `locus one`), so the later spatial fact is new.

The comparable-positive case has the same active predicate and equal three-token lemma sets, so
Jaccard overlap is 1.0, above the 0.75 threshold. It must route both details of later unit 1 (two)
to detail 0 (one), the earlier `locus zero` spatial fact, of earlier unit 0 (one), reporting a
`Repetition` discourse address mass of 0.9. Thus the output makes the error inspectable: its new
`locus one` spatial fact and shared `act` event are both routed to the non-first semantic fact of
the earlier unit.
The predicate control keeps lemma overlap at 1.0 but changes the predicate; the threshold control
keeps the predicate but has overlap 1/5 = 0.2. Neither control may produce a repetition target.

Run from a disposable standalone clone, twice, then compare the raw JSON lines:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-interview-repetition-jvm.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 20c99749d3625a7a7246527b9407d3553fc39ed7
cp "$probe_root/port/evidence/interview-repetition/InterviewRepetitionJvmWitness.scala" \
  "$probe_clone/interview/src/test/scala/storymodel4s/interview/"
cd "$probe_clone"
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewRepetitionJvmWitness' > run-1.log 2>&1
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewRepetitionJvmWitness' > run-2.log 2>&1
rg '^\{"schema"' run-1.log > result-1.json
rg '^\{"schema"' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/interview-repetition/results.json"
cd "$probe_root"
rm -rf "$probe_clone"
```

The receipt is a behavioral witness for these abstract inputs. It does not validate the lexical
rule as a semantic paraphrase detector or establish a corpus repetition rate.
