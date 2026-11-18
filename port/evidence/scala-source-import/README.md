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
