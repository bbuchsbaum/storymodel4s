# Reconstructing a source graph

`source-0.7.0.json` is a synthetic Scala text model. Its source is the six-character token
`anchor`. A story and its child scene both cover [0, 6). The positive event has an agent
and covers [0, 2). A negative possible state covers [4, 6) in a hypothetical context.
The story has a selected summary and the scene records a rejected proposal. No participant
data is used.

The fixture began with the admitted 0.7.0 stated-summary archive. We added the state,
agent, context and memberships, then used Scala to derive the discourse trajectory,
validate the complete graph and write the canonical file. The validator rejected the
intermediate two-situation input with its obsolete empty trajectory.

To reproduce the canonical bytes, use a standalone clone at
`14f713ad469e24ca567b7a0d8e17c21f6392ed90`. Set `evidence` to the absolute path
of this evidence directory and run the following in that clone.

```sh
sbt -Dsbt.supershell=false 'export fixturesJVM/Test/fullClasspath' > classpath.log
classpath=$(cat fixtures/.jvm/target/streams/test/fullClasspath/_global/streams/export)
java --class-path "$classpath" "$evidence/CheckArchive.java" "$evidence/source-0.7.0.json" reproduced.json
cmp reproduced.json "$evidence/source-0.7.0.json"
```

The Java entry point calls the production Scala codec, trajectory derivation and validator.
The Python integration tests read the saved bytes through the public archive importer.

`relations-0.7.0.json` is a separate synthetic one-token (`caused`) relation archive. Its
three asserted positive situations all inhabit the narrated-world context. Its production
temporal edge is the supported hypothesis `condition Before segment-summary-archive:event`, despite
the condition's support at [4, 6) following the event's [0, 2) surface support. Its independent causal edge is
`segment-summary-archive:event Causes outcome`, in surface-forward direction, with the whole
token as `SurfaceExplicit` evidence. The six-character synthetic token is a Scala
`NarrativeConsistency.CausalCues` member; it is not participant or narrative text.

The temporal edge deliberately has `Hypothesized` status and fixture-span evidence, rather than
claiming that its reversed chronology follows from the source token. The pinned JVM structural
validator accepted an earlier `StructurallyDerived` version with no upstream claims; the archive
keeps the honest hypothesis because the Python importer rejects that bare inference. This fixture
does not weaken that Python check.

Reproduce it with the same pinned clone and classpath command, substituting the relation fixture:

```sh
java --class-path "$classpath" "$evidence/CheckArchive.java" "$evidence/relations-0.7.0.json" reproduced.json
cmp reproduced.json "$evidence/relations-0.7.0.json"
```
