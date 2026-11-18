# Primary narrative hierarchy without changing occurrences

`prepare_hierarchy` binds explicit grouping declarations to an independent source or recall
account. `build_hierarchy` resolves them into a checked primary tree or an explicitly partial
forest. The account's units, situations, details, bindings, contexts and identities stay unchanged.
A grouping is a derived interpretation of that account, not a new source of narrative facts.

```python
from storymodel import (
    HierarchyGroup, HierarchyRef, SituationMembership,
    prepare_hierarchy, build_hierarchy, query_hierarchy,
    SourceProjectionPolicy, project_source,
)

spec = prepare_hierarchy(
    source,
    (HierarchyGroup(
        key="story", kind="story",
        members=tuple(HierarchyRef(kind="anchor", key=u.id) for u in source.units),
    ),),
    memberships=declared_situation_memberships,
)
hierarchy = build_hierarchy(source, spec)
query = query_hierarchy(source, hierarchy, hierarchy.root)
policy = SourceProjectionPolicy(recipe="account-source-layers/v2", hierarchy=spec)
projection = project_source(source, policy)
```

Here `declared_situation_memberships` is a tuple of
`SituationMembership(situation=situation.id, unit=unit.id)` declarations. The builder checks
that all situation evidence lies within the unit's exact support. It does not infer membership
from labels, text order or generic `part_of` relations. Groups can contain observed units,
situations directly, or other groups referenced by proposal-local keys. Scene, episode, story
and arc kinds are available. Keys resolve declarations; they do not enter segment identity.

Each generated segment derives its ID from its kind, sorted resolved members and normalized
exact support union. Relabeling a group, reordering declarations or placing an existing group
under a new parent does not change that group's identity. Changing its membership can change
its identity; the member occurrences remain intact. Duplicate members/parents, conflicting
existing unit parents, dangling references and cycles refuse. Existing `Unit.parent` edges are
retained. The historical `group_source_rows` operation still has its documented reidentification
semantics; this new operation does not rewrite those old artifacts.

Generated supports preserve text gaps, native interval gaps and explicit playback points.
Members on different documents or media axes retain separate support entries. No common clock
or continuous hull is fabricated. An observed unit's envelope may exceed its extracted children;
that represents supplied observation support, not fabricated extracted content. Native hierarchy
construction and queries work, but the existing text numerical consumers still explicitly refuse
native accounts. This slice does not establish media-aware alignment or assessment.

## Completeness, levels and queries

A complete nonempty hierarchy has one segment root and includes every account unit and situation
beneath it. Generated groups cannot be empty; existing empty scene containers cannot make a
complete tree. An account with no anchors can have an empty complete hierarchy. An independent
source/recall registry is still required. The root is derived; `expected_root` can assert the
expected anchor or group key without constructing a content-addressed ID.

For a partial forest, set `completeness="partial"` and supply a reason. Invalid edges still
refuse. The receipt lists all roots and empty existing scenes. When there is no unique segment
root, `unrooted` lists every anchor rather than arbitrarily selecting a component as the story.
With a unique valid root, `unrooted` is empty even if the caller conservatively declares partial
work. These are **structural** completeness statements: they do not certify that every narrative
fact was extracted or that upstream construction rows succeeded. Keep those construction receipts.

Situations have level zero. Observed rows/recall units start at level one and historical scene
units at two, preserving existing projection conventions; parents rise above their children.
Generated segments have minimum level one. Heights are derived, not asserted by callers. This
improves on a caller-declared level but does not claim identical numbering to every Scala model.

`query_hierarchy` returns children, parent, nearest-first ancestors, stable-ID depth-first
strict descendants and situations under an anchor. Its optional `descendant_level` filters the
descendant list; the situations list still describes all strict descendant situations. Child
order is deterministic identity order, never a statement about discourse or story chronology.
Traversal is iterative and does not allocate a dense reachability matrix.

Every public builder, query and verifier revalidates typed inputs against the actual account.
`verify_hierarchy(account, spec, result)` recomputes from an independently supplied specification.
A query uses the embedded specification and checks it against the account; this proves consistency,
not the external authority or scientific truth of a caller's grouping. Account digest binding
invalidates the receipt after any account change, even when occurrence identities survive.

## Computational integration and compatibility

The opt-in `account-source-layers/v2` policy embeds the hierarchy specification and forbids
legacy situation-membership overrides. Source projection and local evidence share the resolved
anchor/support catalog: generated segments receive content, candidate nominations, local costs
and sequence transitions. The existing inference/reconstruction entry points consume the same
policy. A new hierarchy is not just an inspection attachment.

V1 policy serialization and behavior remain unchanged. A `hierarchy` field, even null, refuses
under the v1 tag. V2 requires a hierarchy; its projection artifact is tagged v2. Combined schemas
now describe both versions, with runtime validation enforcing the version/field relationships.
Old numerical spec/result envelopes continue to bind their nested versioned policy and projection.
No account version or occurrence identity namespace changes.

Run the connected example from `port/`:

```sh
uv run python examples/hierarchy_workflow.py data/hierarchy-example-new
storymodel build-hierarchy data/hierarchy-example-new/source/account.json data/hierarchy-example-new/source/hierarchy-spec.json --output data/hierarchy-result.json
storymodel verify-hierarchy data/hierarchy-example-new/source/account.json data/hierarchy-example-new/source/hierarchy-spec.json data/hierarchy-result.json
```

`query-hierarchy ACCOUNT RESULT ANCHOR [--level N]` exposes the same query as Python.
Construction/query CLI exports check the account grant before reading supplementary files.
The example extends recorded connected construction, reuses one source across two recalls,
executes hierarchy-aware inference, and constructs/queries a native-media hierarchy. Installed
qualification copies its two sibling example helpers too; it requires no provider or browser.

## Preservation and remaining work

Scala references: `story/hierarchy.scala`, `ContainmentEdge`/`NarrativeMember` in
`story/relations.scala`, and the hierarchy checks/tests in `StoryValidator` and `ValidatorSuite`.
Python preserves primary membership, root reachability, single parents, cycle refusal and
queries. It deliberately checks exact text unions instead of the Scala validator's text hull.
Auxiliary memberships and scored sentence boundaries are covered below. Historical
boundary belief import and segment summaries remain open. This primary
hierarchy slice is not full P2–P6 parity or a scientific segmentation-accuracy claim.

Verification is recorded in [hierarchy.json](../evidence/hierarchy.json): source `b229cbddd`,
843 full-suite tests, 16 focused hierarchy tests, mypy55/Ruff138, four compiled mutations and
16 installed CLI invocations across five commands. Independent exact-commit review found no
BLOCK after 50 focused tests and 14 probes; a v1 policy/projection/local-evidence specimen
matched the baseline byte-for-byte. The [installed workflow](../evidence/hierarchy-installed.py)
and [mutation script](../evidence/hierarchy-mutations.py) retain reproducible checks.

## Select a hierarchy from sentence-boundary scores

Use `segment_boundaries` to test a specific grouping rule against the measured
gaps on one document. The example uses an absolute change in mean word length.
A change of two or more opens a scene. A change of four or more opens an episode.
Both cutoffs are illustrative. Supply cutoffs in the units of your scoring rule.

```python
from storymodel.accounts import make_account
from storymodel.boundary_scores import BoundaryLevel, BoundaryRequest, SentenceChange, SignalWeight
from storymodel.model import Document, Span, Support, Unit
from storymodel.segmentation import HierarchyAttachment, SegmentationRequest, SegmentRule, segment_boundaries
from storymodel.source_transitions import SourceProjectionPolicy, project_source
from storymodel.surface_windows import SurfaceWindowSpec

doc = Document.create("example", "source", "AA! BBBB! CCC! DDDDDDD!")
rows = tuple(
    Unit(kind="row", support=Support(document=doc.id, spans=(Span(start=a, end=b),)))
    for a, b in ((0, 3), (4, 9), (10, 14), (15, 23))
)
account = make_account((doc,), units=rows, export_permission="allowed")
length = SurfaceWindowSpec(document=doc.id, basis="sentences", width=1)
weights = (SignalWeight(signal="discourse-cue", weight=1),)
scoring = BoundaryRequest(
    document=doc.id, stage="event-induction",
    channels=(SentenceChange(signal="discourse-cue", recipe=length),),
    levels=tuple(BoundaryLevel(level=n, weights=weights) for n in (1, 2)),
)
request = SegmentationRequest(
    scoring=scoring, unscored="error", hierarchy=HierarchyAttachment(),
    rules=(SegmentRule(level=1, threshold=2, kind="scene"),
           SegmentRule(level=2, threshold=4, kind="episode")),
)
result = segment_boundaries(account, request)
scenes, episodes = result.partitions
assert [(s.start, s.stop) for s in scenes.segments] == [(0, 1), (1, 3), (3, 4)]
assert [(s.start, s.stop) for s in episodes.segments] == [(0, 3), (3, 4)]
projection = project_source(account, SourceProjectionPolicy(
    recipe="account-source-layers/v2", hierarchy=result.hierarchy.spec,
))
assert set(result.hierarchy.groups.values()) <= {n.anchor for n in projection.nodes}
```

Rules list the scoring levels from finest to coarsest. At each gap a score equal
to its threshold qualifies. A coarser cut also splits every finer partition,
including when those scores fall below their thresholds. `decisions` records
threshold cuts, inherited cuts, rejected candidates, and joins across unscored
gaps. Every original score, contributor, and reuse finding remains in
`result.boundaries`. To assess feature reuse in a fine partition, inspect the
coarser rules that can induce its cuts as well. Withholding a feature in the
scoring request recomputes both scores and cuts.

Choose `unscored="error"` to require a score at every requested gap and level.
Choose `"join"` to allow a gap to remain within a segment unless a coarser level
cuts it. This applies to missing and unrepresentable scores. With one sentence
there is one segment per level and no decisions. Empty text gives no segments.
The segment ranges index `result.sentences` with a half-open end. Each sentence
has its original UTF-16 span.

Omit `hierarchy` to compute partitions directly from the text. Request an
attachment when existing account units or situations can populate every finest
segment. Supply any explicit situation-to-unit memberships via
`HierarchyAttachment(memberships=...)`. Existing parent edges remain binding.
The builder assigns each existing root by the full extent of its evidence. It
refuses roots outside the selected document, roots crossing a selected cut,
and segments with no account occurrences. An attached group's evidence is the
exact union of its members' supports. The sentence ranges retain the full
selection even when the members cite only part of the text.

```sh
storymodel segment-boundaries account.json request.json --output segments.json
storymodel verify-segment-boundaries account.json request.json segments.json
```

## Trace overlapping narrative threads

A situation can recur as a theme in a later scene while belonging to an earlier
scene in the primary tree. The member can be a situation or a segment. Its thread
parent must resolve to a segment in the same checked hierarchy. The four
membership kinds are `goal-arc`, `entity-thread`, `location-thread`, and `theme`.

```python
from storymodel.accounts import make_account
from storymodel.hierarchy import HierarchyGroup, HierarchyRef, build_hierarchy, prepare_hierarchy
from storymodel.hierarchy_threads import (
    ClaimCredence, RawClaimScore, ThreadIndex, ThreadMembership, ThreadRequest,
)
from storymodel.model import Document, Span, Support, Unit

doc = Document.create("thread-example", "source", "AA BB")
left, right = (Unit(kind="row", support=Support(document=doc.id, spans=(Span(start=a, end=b),)))
               for a, b in ((0, 2), (3, 5)))
account = make_account((doc,), units=(left, right), export_permission="allowed")
def ref(kind, key):
    return HierarchyRef(kind=kind, key=key)

spec = prepare_hierarchy(account, (
    HierarchyGroup(key="early", kind="scene", members=(ref("anchor", left.id),)),
    HierarchyGroup(key="late", kind="scene", members=(ref("anchor", right.id),)),
    HierarchyGroup(key="story", kind="story", members=(ref("group", "early"), ref("group", "late"))),
))
scenes = build_hierarchy(account, spec).groups
claim = ThreadMembership(
    member=left.id, parent=scenes["late"], kind="theme", weight=0.5,
    status="hypothesized", evidence=(left.support, right.support),
    origin="reader-a", procedure="theme-coding-v1",
    credence=ClaimCredence(raw=RawClaimScore(value=2.3, scorer="coding-scale")),
)
request = ThreadRequest(hierarchy=spec, memberships=(claim,))
index = ThreadIndex(account, request)
occurrence = index.query(left.id)
assert occurrence.primary_parent == scenes["early"]
assert index.query(scenes["late"], kind="theme").as_parent == occurrence.as_member
assert occurrence.as_member[0].claim.weight == 0.5
```

Use `result.hierarchy.spec` from the sentence segmentation workflow to attach
threads to its selected groups. A lookup returns direct claims in declaration
order and exposes the member's primary parent. Querying a theme never propagates
it to all primary descendants. Different assessors can assign different
weights to the same membership. A recorded zero remains inspectable. The
weights can sum to more than one across overlapping threads.

Each claim records its origin, procedure and epistemic status. Explicit claims
cite exact text spans or playback evidence. Inferred claims name existing
premises. Calibrated credence records a raw score, its scorer, a probability and
its calibration model. Rule-determined credence names its rule. Leaving credence
empty records that the producer supplied no confidence judgment. Replay checks the
declared claims and coordinates against the account. The substantive reading of
a theme is still the assessor's judgment.

```sh
storymodel build-threads account.json request.json --output threads.json
storymodel query-threads account.json request.json ANCHOR --kind theme --output theme.json
storymodel verify-threads account.json request.json threads.json
```

### Query threads from a Scala source archive

Source import v5 reads the four auxiliary containment kinds from a Scala text
model. A theme may connect a situation to a segment outside its primary scene.
The query returns both the asserted theme and the situation's primary parent.
The two links answer different questions about the same occurrence.

```python
from pathlib import Path
from storymodel.hierarchy_threads import ThreadIndex
from storymodel.scala_source_import import import_scala_source

raw = Path("evidence/scala-source-import/thread-memberships-0.7.0.json").read_bytes()
source = import_scala_source(raw)
index = ThreadIndex(source.account, source.thread_request())
theme = next(row.claim for row in source.threads.records if row.kind == "Theme")
reading = index.query(theme.member, "theme")
assert reading.primary_parent != theme.parent
assert reading.as_member[0].claim == theme
```

From the port directory, run the same query preparation and replay on the
synthetic fixture. Each output path must be new.

```sh
archive=evidence/scala-source-import/thread-memberships-0.7.0.json
out=$(mktemp -d)
storymodel import-scala-source "$archive" --allow-export --part account --output "$out/account.json"
storymodel import-scala-source "$archive" --allow-export --part threads --output "$out/request.json"
storymodel build-threads "$out/account.json" "$out/request.json" --output "$out/threads.json"
storymodel verify-threads "$out/account.json" "$out/request.json" "$out/threads.json"
```

The receipt keeps the original member and parent, membership grade, claim
metadata, and the translated claim or the reason it was withheld. An inferred
membership can cite another membership, including one declared later in the
file. Every citation must resolve. A missing premise withholds the dependent
reading as well. A cycle in the premise graph makes the archive invalid.
A weight of zero is a recorded grade and remains queryable. The original
status and credence travel with the claim.

The importer reuses the primary hierarchy and the ordinary thread request.
This avoids adding auxiliary edges to the primary tree, which would change
ancestry and influence recall alignment. Existing source receipts through v4
replay under the original import rules.

### Inspect a Scala archive's candidate boundaries

A Scala text model records a candidate after a specific surface unit, at a
specific hierarchy level. The selected primary segments have their own text
supports. You can compare the two directly from a 0.5.0–0.7.0 text archive,
including archives whose situations have yet to be reconstructed in Python.

```python
from pathlib import Path
from storymodel.scala_archive_boundaries import inspect_scala_boundaries

archive = Path("evidence/scala-source-import/boundary-beliefs-0.7.0.json")
report = inspect_scala_boundaries(archive.read_bytes())
for candidate in report.candidates:
    print(candidate.after_unit.id, candidate.level, candidate.raw_score,
          candidate.ending_segments, candidate.continuing_segments)
```

For each candidate, the report preserves the original unit ID, kind, ordinal,
UTF-16 span, level, raw score, reported calibration value and citations. Two
readings after the same unit retain their positions in producer order. The
historical field `reported_calibrated` can be absent or zero. The wire format
supplies no calibration model, so this field stays separate from Python claim
credence. Upstream IDs in the evidence are recorded as the producer supplied them.

The comparison uses the unit's exclusive end. A same-level segment matches
when a positive-length piece of its support reaches the cut from the left.
If its final supported text ends there, its ID appears in `ending_segments`.
If it has further supported text, its ID appears in `continuing_segments`.
A gap between pieces can leave both lists empty. Different segments can end
and continue at the same cut. A segment end at the end of a document is still
an end. These are geometric observations; the archive supplies no decision
flag or selection threshold.

```sh
archive=evidence/scala-source-import/boundary-beliefs-0.7.0.json
out=$(mktemp -d)
storymodel inspect-scala-boundaries "$archive" --allow-export --output "$out/report.json"
storymodel verify-scala-boundaries "$archive" "$out/report.json"
```

The archive hash and original segment IDs also let you join a report to the
source importer's segment records from the same archive. The inspector reads
the hierarchy's original beliefs once. It does not count copies embedded in
trajectory steps as additional observations.
