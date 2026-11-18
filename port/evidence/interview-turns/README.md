# JVM interview-turn oracle

This is executable synthetic evidence from `storymodel4s` commit `565a7e6be`. The probe invokes
the production `TranscriptAtlas`, `InterviewSource`, `RecallSegmenter`, and `InterviewSegmenter`;
it is not a Python reimplementation. Every text value is abstract synthetic tokens.

`interview-turns-jvm.json` is the complete emitted JSON, prettified without changing values. It
records UTF-16 half-open turn supports, speaker roles, phases, optional probe kinds, the complete
`RecallSegmenter` units, retained participant units (including renumbered ordinals, phase and
preceding probe), and crossing IDs.

Rerun in a standalone shared clone:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-interview-turns.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 565a7e6be
cp "$probe_root/port/evidence/interview-turns/InterviewTurnsJvmEvidence.scala" \
  "$probe_clone/interview/src/test/scala/storymodel4s/interview/"
cd "$probe_clone"
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewTurnsJvmEvidence' > run-1.log 2>&1
sbt 'interviewJVM/Test/runMain storymodel4s.interview.InterviewTurnsJvmEvidence' > run-2.log 2>&1
diff -u <(rg '^\{"schema"' run-1.log) <(rg '^\{"schema"' run-2.log)
```

On the captured standalone clone, both invocations exited zero and their emitted JSON lines were
byte-identical. This establishes only the listed synthetic JVM behavior at the pinned revision;
it does not establish corpus validity, participant-data behavior, or complete Scala/Python parity.
