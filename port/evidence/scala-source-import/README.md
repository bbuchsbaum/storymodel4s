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
`14f713ad469e24ca567b7a0d8e17c21f6392ed90`. From that clone's root, set `evidence`
to this directory relative to the clone (the example assumes the source checkout is a sibling)
and run:

```sh
evidence=../storymodel4s/port/evidence/scala-source-import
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

`groups-0.7.0.json` is the same six-character `caused` source with the original three
situations, temporal chronology, source token, and occurrence IDs retained. It adds a
surface-explicit `Group` named `group` as the `Patient` of `outcome`, plus direct,
surface-explicit `person MemberOf group` and `peer MemberOf group` links. The group and peer
are independently grounded with distinct labels and supports ([4, 6) and [2, 4), respectively),
so source import must preserve three distinct entity identities. `condition` remains the
unrelated negative control.

The story-native expanded casts are `{person, group}` for
`segment-summary-archive:event` and `{group, person, peer}` for `outcome`: intersection 2,
union 3, and `AlignmentSource.relationMatrix(EntityContinuity)` therefore reports exact Jaccard
`2.0 / 3.0`. This is intentionally distinct from `align.bridge.StorySourceView`, whose bounded
continuity implementation reads direct participants only; for this fixture its corresponding
edge is absent (weight `0.0`). The Python integration resolves that documented boundary.

The pinned JVM archive at `14f713ad469e24ca567b7a0d8e17c21f6392ed90` reproduces the canonical
archive byte-for-byte through production decoding, trajectory derivation, validation, and
encoding. From its root, with the source checkout as a sibling:

```sh
evidence=../storymodel4s/port/evidence/scala-source-import
classpath=$(cat fixtures/.jvm/target/streams/test/fullClasspath/_global/streams/export)
java --class-path "$classpath" "$evidence/CheckArchive.java" "$evidence/groups-0.7.0.json" reproduced.json
cmp reproduced.json "$evidence/groups-0.7.0.json"
java --class-path "$classpath" "$evidence/GroupContinuity.java" "$evidence/groups-0.7.0.json"
```

`summary-premises-0.7.0.json` is the same synthetic `caused` archive, retained from
`groups-0.7.0.json` with no new story text. It preserves source ID
`story:35e1036abb38`, the original occurrence IDs
`segment-summary-archive:event`, `condition`, and `outcome`, and segment IDs `scene` and
`segment-summary-archive:root`.

It adds two distinct surface-explicit circumstance claims. The `Manner` row belongs to
`segment-summary-archive:event`, has literal label `ca`, and uses exactly that situation's
`[0, 2)` support. The `Time` row belongs to `outcome`, has literal label `ed`, and uses
exactly that situation's `[4, 6)` support. Their claim/evidence ID pairs are
`cause-manner-circumstance` / `cause-manner-circumstance-evidence` and
`outcome-time-circumstance` / `outcome-time-circumstance-evidence`, respectively. The
existing situation claim IDs are `cause-claim` and `outcome-claim`.

The stated root summary remains `violetmarker`, but its claim
`segment-summary-archive:summary` is now `LinguisticallyEntailed`. Its sole evidence,
`segment-summary-archive:evidence:summary-premises`, has no direct spans and cites only
the four upstream premise claims: `cause-claim`, `cause-manner-circumstance`,
`outcome-claim`, and `outcome-time-circumstance`. Thus the synthetic summary's provenance
records both its situation premises and the separate Time/Manner premise class, without
mistaking either circumstance for a participant or source text.

The following uses the pinned JVM canonical writer, not a Python re-encoder. In the
standalone clone at `14f713ad469e24ca567b7a0d8e17c21f6392ed90`, after the classpath has
been exported as above:

```sh
evidence=../storymodel4s/port/evidence/scala-source-import
classpath=$(cat fixtures/.jvm/target/streams/test/fullClasspath/_global/streams/export)
java --class-path "$classpath" "$evidence/CheckArchive.java" "$evidence/summary-premises-0.7.0.json" reproduced.json
cmp reproduced.json "$evidence/summary-premises-0.7.0.json"
```

## Auxiliary thread memberships

`thread-memberships-0.7.0.json` extends `summary-premises-0.7.0.json` without changing its
six-character synthetic source (`caused`) or any stated source text. Its four primary
memberships remain unchanged: `segment-summary-archive:event`, `condition`, and `outcome` have
the primary parent `scene`, while `scene` has the primary parent
`segment-summary-archive:root`.

Two auxiliary theme memberships target the root. The condition's primary parent
is still the scene. Claim `condition-root-theme` has grade 0.5 and cites
condition's existing UTF-16 support at [4, 6). Claim
`outcome-root-theme-derived` attaches the outcome with grade zero. Its sole
evidence cites the condition's theme claim. The producer records both grades
separately from raw credence and its named scorer.

[ThreadMemberships.java](ThreadMemberships.java) uses the pinned Scala producer,
validator and canonical writer described above. From the reference clone:

```sh
evidence=../storymodel4s/port/evidence/scala-source-import
classpath=$(cat fixtures/.jvm/target/streams/test/fullClasspath/_global/streams/export)
java --class-path "$classpath" "$evidence/ThreadMemberships.java" \
  "$evidence/summary-premises-0.7.0.json" reproduced.json
cmp reproduced.json "$evidence/thread-memberships-0.7.0.json"
```
