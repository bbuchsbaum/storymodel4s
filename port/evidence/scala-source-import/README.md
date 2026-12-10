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
edge is absent (weight `0.0`). Historical Python receipts through v5 reproduce the
expanded cast. Source import v6 retains the first agent as hypothesized and emits
no continuity edge on these bytes. The explicit-agent control in
`tests/test_group_continuity.py` recovers the original Jaccard weight.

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

## Boundary beliefs

`boundary-beliefs-0.7.0.json` is a JVM-canonical synthetic archive derived from the admitted
six-character `caused` relation archive. It adds three deterministic `Clause` surface units to
the unchanged sentence: `[0, 2)`, `[2, 4)`, and `[4, 6)`. This introduces no new source text.

There are three hierarchy boundary candidates. Candidate `c0` at level 1 ends at offset 2, so it
is interior to the same-level `scene` support `[0, 6)`; its evidence `[0, 4)` covers c0's final
character and continues into c1. The two candidates after `c2` both end at offset 6, the actual
end of the level-1 `scene` and level-2 root. Thus the archive has multiple candidates after the
same surface unit at different levels. The interior candidate has no calibration; the level-1
end candidate is calibrated exactly to zero; and the level-2 end candidate is calibrated to 0.4.
Their raw scores are respectively 0.25, 0.875, and 0.625, deliberately distinct from their
calibrated values.

`BoundaryBeliefs.java` reads the existing relation archive, constructs the checked extended
surface atlas, invokes production trajectory derivation and the full Scala validator, then writes
the canonical codec bytes. Reproduce both writer and decode/re-encode identity with the pinned
standalone clone at `14f713ad469e24ca567b7a0d8e17c21f6392ed90` (whose exported test classpath is
`fixtures/.jvm/target/streams/test/fullClasspath/_global/streams/export`):

```sh
archive=/private/tmp/storymodel4s-summary-archive
evidence=/path/to/storymodel4s/port/evidence/scala-source-import
git -C "$archive" rev-parse HEAD
classpath=$(cat "$archive/fixtures/.jvm/target/streams/test/fullClasspath/_global/streams/export")
java --class-path "$classpath" "$evidence/BoundaryBeliefs.java" \
  "$evidence/relations-0.7.0.json" reproduced.json
cmp reproduced.json "$evidence/boundary-beliefs-0.7.0.json"
java --class-path "$classpath" "$evidence/CheckArchive.java" \
  "$evidence/boundary-beliefs-0.7.0.json" checked.json
cmp checked.json "$evidence/boundary-beliefs-0.7.0.json"
```

### Check the original War of the Ghosts boundary readings

Use the same pinned classpath and evidence directory as above. The original
model contains story text. Write the full archive to a temporary directory.
The JVM's comparison table contains only IDs, coordinates and measurements.

```sh
out=$(mktemp -d)
java --class-path "$classpath" "$evidence/BoundaryBeliefsJvm.java" \
  "$out/model.json" "$out/jvm.json"
cmp "$out/jvm.json" "$evidence/boundary-beliefs-wog.json"
storymodel inspect-scala-boundaries "$out/model.json" --allow-export --output "$out/python.json"
storymodel verify-scala-boundaries "$out/model.json" "$out/python.json"
```

The JVM table sorts by surface ordinal and hierarchy level. Python preserves
archive order. Compare rows by original unit ID and level for this fixture.
The JVM's `interiorSegments` corresponds to Python's `continuing_segments`.
All nine rows agree, including the rejected level-one candidate at sentence 25.

### Participant role identity

`participant-roles-0.7.0.json` derives from `groups-0.7.0.json`. In the two
participant rows, set the entity to `person` and status to `SurfaceExplicit`.
Use `Theme` for the event and `Destination` for `outcome`. Run the existing
`CheckArchive.java` on the result to derive the trajectory, validate the graph,
and write canonical bytes. Its SHA-256 is
`6e5a587fa4697a1da4718d648a0858b6627a6a592f8e98f49ec8655703325cf3`.

The real-fixture witness reads the Scala API directly. With the same pinned
JVM classpath as above, run:

```sh
java --class-path "$classpath" "$evidence/ParticipantRolesJvm.java"
```

It hashes the tab-separated original claim ID, situation ID, entity ID, Scala
role name and epistemic status in declaration order, with a newline after each
claim. The installed Python archive report reproduced its 96 rows and SHA-256
`381b6c5cc83fed81c69624b3154a7bdbd2b3b128021d1721cf8f966d4311953e`.
This compares attributed archive claims independently of full graph reconstruction.

To repeat the Python half against the original archive written by
`BoundaryBeliefsJvm.java`, run this in the installed port environment:

```sh
python - "$out/model.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

from storymodel.scala_archive_participants import inspect_scala_participants

rows = inspect_scala_participants(Path(sys.argv[1]).read_bytes()).participants
lines = (
    "\t".join((row.meta.id, row.situation, row.entity, row.role.value.capitalize(),
               row.meta.status.title().replace("-", ""))) + "\n"
    for row in rows
)
assert len(rows) == 96
assert sha256("".join(lines).encode()).hexdigest() == (
    "381b6c5cc83fed81c69624b3154a7bdbd2b3b128021d1721cf8f966d4311953e"
)
PY
```

### Event polarity, modality and aspect

`qualified-event-0.7.0.json` derives from `source-0.7.0.json`. On
`segment-summary-archive:event`, set polarity to `Negative`, modality to
`Intended` and aspect to `Habitual`. Nothing else differs. Run the existing
`CheckArchive.java` on the result to validate the graph and write canonical
bytes. Its SHA-256 is
`54c91e93af7e8eeba1987dcba38455ea7774deb61392cc9a698552b3651d95a3`.

```sh
java --class-path "$classpath" "$evidence/CheckArchive.java" \
  "$evidence/qualified-event-0.7.0.json" reproduced.json
cmp reproduced.json "$evidence/qualified-event-0.7.0.json"
```

The real-fixture witness reads the Scala API directly. With the same pinned
JVM classpath as above, run:

```sh
java --class-path "$classpath" "$evidence/EventQualifiersJvm.java"
```

It hashes the tab-separated event ID, context ID, polarity, modality and aspect
of every event in ascending ID order, with a newline after each event and an
empty field for an absent aspect. It prints `57 events` and SHA-256
`d12a1aa228322611a99d99e156cc3e99bb8f86e90bac75b0cdf244f1f4005804`.

The full importer still refuses the War of the Ghosts archive, at an inferred
temporal claim recorded without upstream claims. The Python half therefore
runs the importer's own node reader on the archive written by
`BoundaryBeliefsJvm.java`:

```sh
python - "$out/model.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

from storymodel.model import Document
from storymodel.scala_source_import import _decode_text_archive
from storymodel.scala_source_nodes import build_source_nodes

decoded = _decode_text_archive(Path(sys.argv[1]).read_bytes())
document = Document.create(decoded.model.story_id, "source", decoded.model.canonical_text)
nodes = build_source_nodes(
    decoded.wire["graph"], document, decoded.units, decoded.endpoints,
    extended_roles=True, event_qualifiers=True,
)
events = {event.id: event for event in nodes.events}
contexts = {python: original for original, python in nodes.bindings.context_ids.items()}
lines = []
for original, python in sorted(nodes.bindings.situation_ids.items()):
    if python in events:
        event = events[python]
        declared = event.qualifiers
        lines.append("\t".join((
            original, contexts[event.context], declared.polarity.capitalize(),
            declared.modality.capitalize(), (declared.aspect or "").capitalize(),
        )) + "\n")
assert len(lines) == 57
assert sha256("".join(lines).encode()).hexdigest() == (
    "d12a1aa228322611a99d99e156cc3e99bb8f86e90bac75b0cdf244f1f4005804"
)
PY
```

Of the 57 events, 49 are positive and asserted. The other eight are three
possible, two reported, one desired, one intended and one negative intended.
None declares an aspect, so aspect is checked on the synthetic fixture only.
With `event_qualifiers=False` the same reader refuses the archive with
`event qualifiers have no lossless live projection`.
