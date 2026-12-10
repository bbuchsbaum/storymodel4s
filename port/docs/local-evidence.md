# Account-derived local evidence and inference

The Python library can now run **independent source and recall accounts → candidate retrieval →
mode gates → local costs → graph transitions → sequence posterior**. Researchers no longer need
to supply a state-cost table or transition matrix for this profile. This implements the
sketch/lexical path; chart-aware scoring and other retained channels remain owed.

```python
from storymodel import LocalEvidenceSpec, RecallSelection, infer_accounts

spec = LocalEvidenceSpec(
    units=tuple(RecallSelection(unit=unit.id) for unit in recall.units)
)
result = infer_accounts(source, recall, spec)
# result.evidence.retrieval, .cells and .sequence explain the stages separately.
# result.inference contains model-conditional posteriors, flows and the best path.
```

`derive_local_evidence` stops before inference; `verify_local_evidence` and
`verify_account_inference` recompute the complete result from the independent input snapshots
and specification. These operations do not change account reference, address or fidelity.
An admitted faithful mode means no applicable contradiction was detected, not that a claim was
proved true. Distorted states remain valid source anchors.

```sh
uv run python examples/account_inference.py data/account-inference-demo
storymodel infer-accounts data/account-inference-demo/source.json \
  data/account-inference-demo/recall.json data/account-inference-demo/spec.json \
  --output data/inference.json
storymodel verify-account-inference data/account-inference-demo/source.json \
  data/account-inference-demo/recall.json data/account-inference-demo/spec.json data/inference.json
storymodel derive-local-evidence data/account-inference-demo/source.json \
  data/account-inference-demo/recall.json data/account-inference-demo/spec.json \
  --request-only --output data/numerical-input.json
```

The example uses abstract tokens and declared graph controls for an ordinary match, a role
swap and a polarity conflict. It makes no provider call and supplies no costs or transitions.
It is engineering evidence, not extraction or alignment accuracy. Source and recall export
grants are checked before the CLI reads the specification; API outputs inherit both grants.

## Content and retrieval

Each `RecallSelection` selects an actual recall unit. With `content="auto"`, one fully contained
situation supplies its sketch; no contained situation uses text-only content. Multiple fully
contained situations require an explicit `situation` or `content="text-only"`, avoiding a
silent first-event choice. Explicit selection must contain **all** situation evidence in that
unit. Automatic lookup uses a document/onset index and checks exact support after lookup.
Unit-local text remains part of lexical evidence when a selected sketch covers only part of it.

Source events/states are situation targets; rows/scenes are segment targets. Declared
`projection.memberships` connects source situations to rows; existing segment parents retain
their hierarchy. Segment participants are aggregated from actual situation descendants, and
segment lemmas include their own support, participant names and any accepted summary in a
v4 source projection. A segment has no invented
predicate, polarity, modality or chart. Text position is used only by the separately declared
[transition projection](source-transitions.md), never the content cost.

### Segment summaries

Use a summary when a source segment has an evidence-backed description. The catalog
belongs to the source, so it can be reused across independent recalls. Its keys can name
observed units or the segment IDs returned by `build_hierarchy`. The following example
assumes a source row and a recall unit. Replace the description and citation with the
accepted wording and evidence for that row.

```python
from storymodel import LocalEvidenceSpec, RecallSelection, infer_accounts
from storymodel.segment_summaries import SegmentSummaries, StatedSummary
from storymodel.source_transitions import SourceProjectionPolicy

row = next(unit for unit in source.units if unit.kind == "row")
description = StatedSummary(
    text="amber",
    status="hypothesized",
    evidence=(row.support,),
    origin="example-review",
    procedure="read-source-row",
)
catalog = SegmentSummaries.for_account(source, {row.id: description})
projection = SourceProjectionPolicy(recipe="account-source-layers/v4", summaries=catalog)
spec = LocalEvidenceSpec(
    projection=projection, units=(RecallSelection(unit=recall.units[0].id),)
)
result = infer_accounts(source, recall, spec)
```

With source text `quartz` and recall text `amber`, the accepted description yields a
lexical distance of 0.5. The two sets share one of their two distinct stems. Rival
descriptions stay in the receipt and contribute no terms. A supplied semantic table
continues to supply its own distances.

Record a known gap with `SummaryGap(reason="not-proposed")`, `"not-accepted"` or
`"not-emitted"`. Omit a catalog entry when the summary process is unknown. All four
cases preserve the segment and its searchable source support. Changing the description
changes the scoring specification and leaves the segment ID intact.

### Resolve recorded proposals

When a description comes from a recorded reader, supply the wording, its actual
source citation, and the call that produced it. A calibration result belongs to a
specific wording, call and raw scorer. In the following example the probability is
a synthetic input from a named model. Running the resolver does not fit that model.

```python
from storymodel import LocalEvidenceSpec, RecallSelection, infer_accounts
from storymodel.claim_basis import CalibratedClaim, RawClaimScore
from storymodel.summary_resolution import (
    CalibratedSummary, SummaryBundle, SummaryProposal, SummaryResolutionRequest,
    resolve_summaries,
)

row = next(unit for unit in source.units if unit.kind == "row")
observation = SummaryProposal(
    call="reader-call-1", provider="example", model="reader", version="1",
    text="amber", evidence=(row.support,), raw=RawClaimScore(value=3.0, scorer="rating"),
)
license = CalibratedSummary(
    call=observation.call, scorer="rating",
    claim=CalibratedClaim(probability=0.7, model="synthetic-fit"),
)
records = SummaryResolutionRequest.for_account(
    source, {row.id: SummaryBundle(proposals=(observation,), calibrated={"amber": license})}
)
resolved = resolve_summaries(source, records)
spec = LocalEvidenceSpec(
    projection=resolved.projection.policy,
    units=(RecallSelection(unit=recall.units[0].id),),
)
inferred = infer_accounts(source, recall, spec)
```

Inspect `resolved.decisions[row.id]` for the decision and its reason. The ordinary
policy reviews probabilities from 0.4 up to 0.7 and accepts at 0.7 when the required
evidence is present. An unlicensed raw score cannot establish acceptance. A decision
with a qualifying calibrated basis still needs the raw measurement to emit a claim.
Retries from the same provider, model and version add no independent agreement.
When the evidence cannot distinguish two leaders, both remain alternatives.

An explicit empty bundle means the segment was assessed and nobody proposed a
description. Omit the segment key when it was outside the assessment. Both leave
its source support searchable. To extend an existing catalog, pass its projection
policy to `for_account`. The resolver reassesses only segment keys explicitly present in
the new request, checks the existing catalog first, and retains all other entries.
A title request accepts the same projection policy, so the story can gain a title
while its scene descriptions continue to drive retrieval.

```sh
storymodel summary-resolution source.json records.json --output summaries.json
storymodel verify-summary-resolution source.json records.json summaries.json
```

### Use a caller-attributed story title

For the title rule, identify the document, a root segment covering that whole
document and the person or record that supplied its title. The title may be absent
from the story text. The citation identifies the work it names, and `title_origin`
identifies who asserted the title.

```python
from storymodel.story_title import StoryTitleRequest, derive_story_title

title_request = StoryTitleRequest.for_source(
    source, document=source.documents[0].id, root=row.id,
    title="Amber", title_origin="example-study-catalog",
)
title_result = derive_story_title(source, title_request)
```

Here `row` covers the entire example document. A scene inside a longer story
cannot supply the root for this rule. A missing title and a title with no
attribution both leave the root unsummarized, with a distinct reason in the
receipt. The deterministic rule records no probability.

```sh
storymodel story-title source.json title-request.json --output title-result.json
storymodel verify-story-title source.json title-request.json title-result.json
```

### Build a source account from a Scala archive

When the archive contains the source graph, Python can construct the account directly.
The following example reads a Scala-validated model with a conjectured agent, an event and a
negative hypothetical state. Run it from `port/`.

```python
from pathlib import Path

from storymodel.scala_source_import import import_scala_source, verify_scala_source

archive = Path("evidence/scala-source-import/source-0.7.0.json").read_bytes()
source = import_scala_source(archive)
event, = source.account.events
state, = source.account.states
agent, = source.retained_participants
assert event.participants == ()
assert (agent.entity, agent.role, agent.meta.status) == ("person", "agent", "hypothesized")
assert state.context != event.context
assert (state.polarity, state.modality) == ("negative", "possible")
assert source.archive_only == {"trajectory.steps": 1, "graph.relations.participants": 1}
verify_scala_source(archive, source)
```

Supply `source.account` and `source.summaries.projection.policy` to the usual
account-inference workflow. The same source works with any number of independent
recalls. In this example the story and the scene cover the same six characters.
Their actual primary members distinguish them, and their declared extent includes
the characters between the event and the state. Both survive in the projection.

The default Python import is private. To write an account for other CLI commands,
grant export explicitly. The full result carries the original ID mappings, primary
membership claims, weights and summary outcomes.

```sh
storymodel import-scala-source model.json --allow-export --output recovered.json
storymodel verify-scala-source model.json recovered.json
storymodel import-scala-source model.json --allow-export --part account --output source.json
storymodel import-scala-source model.json --allow-export --part projection --output projection-policy.json
```

The live graph includes contexts, entities, supported participants, states, positive
asserted events without an aspect, and primary segments. Holder assignments, scoped
attributes, rival entity labels, mention IDs and original claim metadata are available
in `source.bindings`. Temporal claims retain their epistemic status, context, direct
citations and bound premises. Inverse interval names are normalized on import.
Only narrated-world `before` and `meets` contribute to the world-time transition
layer. This lets recall inference use an ordering that differs from the order of
the words in the source.

A temporal premise must resolve to a recovered situation, temporal claim or live
cause in scope. A structural derivation must follow uniquely from its cited
interval constraints. Import fails if the archive cannot supply that proof.

An explicit `Causes` claim with direct text evidence and both endpoints in the
same context can supply a directed causal transition. The original score and
provenance remain in the claim bindings. Inspect `source.retained_causal` for
other causal records, including enabling, preventing and terminating claims,
and the reason each stayed outside inference. `source.archive_only` counts these
records, populated auxiliary hierarchies, other relation layers, trajectories
and feature layers. Source import receipts through version 3 replay with their
original coverage.

Input that would collapse distinct node identities, discard a live event qualifier
or attach a child outside its parent's exact coverage fails construction. An archive
with zero-width **summary** citations can still supply a source graph, while live
occurrence extents require positive text spans.

### Follow a person across a group occurrence

In the Scala group fixture a person is proposed as the agent of one event and a two-person
group explicitly participates in another. The importer carries directly evidenced,
surface-explicit `MemberOf` declarations into the projection policy. Each declaration's
`origin` identifies the original claim in `bindings.claim_metadata`. Other entity
relations and their reasons for exclusion are available in `retained_entity_relations`.

```python
from pathlib import Path
from storymodel.scala_source_import import import_scala_source

source = import_scala_source(Path("evidence/scala-source-import/groups-0.7.0.json").read_bytes())
projection = source.summaries.projection
ids = source.bindings.situation_ids
weights = {(e.source, e.target): e.weight for e in projection.edges if e.layer == "entity"}
assert (ids["segment-summary-archive:event"], ids["outcome"]) not in weights
assert source.retained_participants[0].retention_reason == "hypothesized-role"
assert len(projection.policy.entity_memberships) == 2
```

The group occurrence includes both people through the accepted memberships.
The first event has no established agent, so the importer supplies no
entity-continuity transition between these two occurrences. Replaying the
historical receipt gives the original Jaccard weight of 2/3. The same weight
is recovered in v6 when the person's role is explicitly supported. To examine cast turnover in
discourse order, pass the same `projection.policy.entity_memberships` to
`TrajectoryRequest.memberships` and supply the assessed cast completeness.

### Import a Scala text-model archive

A Python source account can reuse accepted summaries and recorded gaps from an existing
Scala model. The following example uses a small JVM-written archive from
`port/evidence/scala-summary-import/`. Run it from `port/`. The example source has one
six-character row. In a study, supply the source account and primary hierarchy that
you already use for recall alignment.

```python
from pathlib import Path

from storymodel import make_account
from storymodel.model import Document, Span, Support, Unit
from storymodel.scala_summary_import import import_scala_summaries, verify_scala_summary_import

archive = Path("evidence/scala-summary-import/model-0.7.0-stated.json").read_bytes()
document = Document.create("example-edition", "source", "anchor")
row = Unit(kind="row", support=Support(document=document.id, spans=(Span(start=0, end=6),)))
source = make_account((document,), units=(row,), export_permission="allowed")
imported = import_scala_summaries(source, archive)
assert imported.segments[0].status == "imported"
assert imported.projection.policy.summaries.entries[row.id].text == "violetmarker"
verify_scala_summary_import(source, archive, imported)
```

Use `imported.projection.policy` as the projection in `LocalEvidenceSpec`. The
import verifies the archive's raw and canonical source checksums, matches canonical
text to a source document, and compares exact UTF-16 coverage, including internal
gaps. It matches automatically only when that coverage identifies a single segment
on each side. The receipt calls this `unique-support`: a declared geometric matching
rule, without any claim that independently curated labels mean the same thing.

For a repeated edition, a generated hierarchy or coextensive segments, supply
`ScalaSummaryImportRequest.for_source(source, archive, document=document.id,
projection=policy, bindings={scala_segment_id: python_segment_id})`. An explicit
binding must still agree on the document, support and relative ancestry of all
matched segments. Unmatched or ambiguous records remain in `imported.segments`.
An existing Python description survives a conflicting import.

Each row retains the archived segment, including its claim metadata, evidence
identifiers and units. A stated summary can enter scoring with direct text evidence.
Source import v4 also resolves upstream claim IDs for reconstructed situations,
temporal claims, live causes and literal time or manner phrases. Every cited
claim must resolve. A missing owner leaves the complete summary inspectable as
`unbound-premises`. A human-adjudicated summary still requires an identifiable
adjudicator. Scala permits zero-width text spans. An archived segment carrying one
remains unmatched, and a summary citing one remains inspectable with the status
`empty-evidence-span`. The importer checks the source, atlas and segment records it consumes.
Unrelated graph layers retain their Scala validation boundary.

```sh
storymodel import-scala-summaries source.json model.json --output imported.json
storymodel verify-scala-summaries source.json model.json imported.json
```

Pass `--spec bindings.json` to both commands for an explicit import request.

### Trace a summary through its premises

The JVM fixture below has a summary with no direct text citation. It cites two
situations and their two circumstances. The importer verifies each literal phrase
against its UTF-16 selectors, the claim's own evidence and its situation. It
retains normalized or unsupported labels in `circumstance_records` with a reason.
A time phrase supplies wording, without assigning a numeric clock value.

```python
from pathlib import Path
from storymodel.scala_source_import import import_scala_source

raw = Path("evidence/scala-source-import/summary-premises-0.7.0.json").read_bytes()
source = import_scala_source(raw)
root = next(row for row in source.summaries.segments if row.segment.id.endswith(":root"))
summary = source.summaries.projection.policy.summaries.entries[root.target]
assert summary.status == "linguistically-entailed"
assert len(summary.premises) == 4 and summary.evidence == ()
assert {(c.kind, c.label) for c in source.account.circumstances} == {("manner", "ca"), ("time", "ed")}
```

For a separate summary import, pass `bind_recovered_premises=True` to
`ScalaSummaryImportRequest.for_source` and give the same request to
`import_scala_summaries` and `verify_scala_summary_import`. This mode checks
the supplied account against a fresh reconstruction and uses the producer's
primary segment identities by default. The ordinary independent-account
import continues to match segments by checked support and primary ancestry.

### Lexical retrieval

The shared lexical implementation carries Scala's simple code-point lowercasing, Unicode
letter/digit tokenization, possessive removal, 90 stopwords, 126 irregular forms, Porter
stemming and final-y rule. Python avoids recursive consonant evaluation on long y runs.
This is a generic English fallback, not a synonym model. Unicode-version-wide equality with
every Scala runtime is not claimed.

The named `local-evidence/v1` recipe builds inverted predicate, participant-role/name and lemma
indexes. A recall query visits these in that order. `max_postings` bounds posting visits,
including repeated hits; `max_candidates` bounds the retained population. Retrieval ranks by
lexical Jaccard similarity plus exact predicate agreement plus same-role name-hit fraction.
Ties use anchor IDs. The score only nominates candidates: it is not a local energy or confidence.
The receipt reports posting visits, distinct candidates seen and search truncation. A truncated
search never reports complete absence. Supplying `targets` bypasses retrieval with an explicit,
checked nomination population; this does not assert a reference judgment.

No usable query content produces sole `unranked`. A usable query with no retrieved candidates
produces the five ordinary external states, while retaining `empty` retrieval status. Neither
outcome is copied into categorical reference/fidelity. Explicit empty nominations are also
distinct from abstention. Unknown and duplicate targets are refused rather than silently dropped.

## Gates before prices

The shallow mode gate preserves Scala's role-reversal, polarity, attributed-context and
unrealized-modality rules. Polarity/context/modality comparisons require matching specified
predicates; a complete agent/patient inversion also engages across differing predicates.
Unknown attributes do not conflict. Necessary maps to asserted and probable to possible in
the reduced modality vocabulary, as in the Scala source bridge. Through account v9 an `Event`
has no polarity or modality field, and both remain unknown. From v10 an event may
[declare them](#read-what-an-event-declares); one that declares nothing still reads as
unknown. `State` retains them in every version.

A segment becomes distorted only if **every engaged actual leaf** contradicts the recall.
Engagement means predicate agreement or a detected contradiction. One compatible engaged leaf
keeps the segment faithful; unrelated leaves do not vote. The result retains each member's
engagement and facets, and unions facets only for the all-contradicted case. Empty membership
does not fabricate a leaf. Semantic measurements, weights and temperature cannot admit a
faithful mode after a gate has refused it.

Python deliberately aggregates all participants in a role for comparison. Scala's historical
`byRole.find` can privilege a serialization-dependent first participant. The new recipe is
invariant to same-role participant order. Name overlap is content evidence, not cross-account
entity identity; it never changes entity IDs or coreference.

## Costs, support and explicit defaults

Default weights follow Scala: semantic 1, predicate .5, entity .4, sensory .15, granularity .3,
distortion 1; chart and structural .5 each but ineligible without chart representations.
The predicate term is 0/1 for equal/unequal specified predicates, or a declared .5 default.
Entity credit is 1 for a same-role name match, .5 in another role, 0 otherwise; unspecified
recall participants use a declared .5 cost. `slot_defaults` exposes those constants and the
unassessed-function zero preference. They cannot be mistaken for observed agreements in a
diagnostic table. Their participation in method support follows Scala's existing cost recipe;
that support is not raw observation completeness or a truth probability.

Discourse function is an explicit selection input, default `not-assessed`; it is not guessed
from address, reference or fidelity. Function determines the source prior, preferred level
and natural external destination. An unassessed function adds no prior or level penalty and
prefers no external destination. Distortion costs .3 per detected facet before its weight.
Perceptual detail content supplies a set of normalized sensory terms for its unit; absent
sensory terms remain eligible but missing, never perfect matches. Duplicated terms do not
multiply sensory evidence in this Python profile.

Semantic mode `lexical` measures Jaccard distance, with two empty lemma sets explicitly costing
1 rather than perfect agreement. Mode `table` accepts snapshot-bound per-unit/target estimates
with `observed`, eligible `missing`, or `ineligible` states. Unlisted table cells abstain.
Missing semantic distance is priced with the declared `missing_semantic` constant, but its
weight leaves the measured-support numerator. Ineligible comparisons leave both the priced and
eligible populations. No chart or structural term is fabricated from sketch/lexical scores.

Cost is the weighted sum of present terms scaled by eligible/present weight, plus the function
prior. Only eligible dimensions affect scaling. With only sensory absent at default weights,
the factor is 3.35/3.2. Measured support is measured/eligible weight, excluding semantic
imputation. Zero assessed support excludes the state instead of granting a deceptively low
cost. Historical all-zero configured weights retain their prior-priced state with support
`None`; a provider removing the last positive eligible semantic weight is excluded. Excluded
cells retain diagnostic terms but have no total and cannot enter the numerical state space.

Wide Decimal intermediates avoid overflow/underflow in scaling; published costs and support
must remain representable in binary64. Aggregate weight overflow, nonfinite inputs, and a
positive support fraction that rounds to zero are refused. Posterior inference still uses
the existing [kernel's numerical contract](sequence-inference.md).

The published raw terms must also be finite: a per-facet distortion penalty whose product
with facet count overflows is refused before weighting, even if a tiny or zero distortion
weight could make its weighted contribution finite. The receipt cannot publish an infinite
raw term; a larger-range term representation would require an explicit new wire contract.

## Scope of the evidence

Independent controls pin literal costs/support, reversal/polarity/context gates, segment
membership reductions, candidate budgets, input ownership, zero-support exclusions and
unchanged account artifacts. The installed example/CLI exercise the full computational path.
See [recorded evidence](../evidence/local-evidence.json).

Still owed: chart-aware contradictions and structural reductions, outcome/cause and remaining
content representations, semantic/embedding providers and their execution receipts, nominal
mention parsing, multi-proposition recall composition, richer candidate/refinement methods,
reconstruction, scientific feature/readout consumers and executed Scala comparison artifacts.
The table input is an explicit supplied measurement contract, not proof of a provider run.
This profile does not claim full LocalEvidence or full P4 parity.

The [recorded semantic adapter](semantic.md) now supplies model/space-bound half-cosine cells
and bounded extra nominations to this same engine. Its lexical baseline, channel availability
and budget diagnostics remain separate; existing gates and measured-support rules still apply.

## Proposition-local reference

`proposition-reference` keeps a recall unit as its provenance container while scoring each
selected situation independently. Each claim retains its exact evidence, retrieval receipt,
local prices and a reference row. Normalization and tie handling apply separately to each claim.
The default selects all graph situations whose evidence falls entirely inside the unit.
A unit with no selected situations remains visible with an empty claim list. To resolve
overlapping units or score a subset, supply situation IDs by unit in the spec's `situations` map.

Only a situation's own text, graph, chart and linked perceptual details contribute to its
scores. Each claim uses the declared discourse function of its utterance for any function
prior. A whole-unit chart remains inspectable on the parent. For table scoring, key each
measurement by recall situation and source target. As in local reference scoring, identical
scoring content shares measurements and conflicting values for equal content are rejected.

```sh
python examples/proposition_reference.py data/proposition-reference
cd data/proposition-reference
storymodel verify-proposition-reference source.json recall.json spec.json result.json
```

In the example the two propositions have distinct evidence spans within one utterance. Each
retrieves a different source situation at zero lexical distance. The computation assigns
no transition or duration between the two claims.

### Follow an entity through two different roles

In the synthetic Scala fixture below, one entity is the theme of an event and
the destination of a later situation. Source import v6 and later reconstruct
these as two distinct assignments. A v6 account uses v9 when an assignment
needs the expanded role vocabulary; the current importer, v7, also keeps what
each event declares and so produces v10. Prior source receipts replay under
their original reader, including the four-role limit through v5.

```python
from pathlib import Path
from storymodel.scala_source_import import import_scala_source
from storymodel.rich_account import situation_table

archive = Path("evidence/scala-source-import/participant-roles-0.7.0.json").read_bytes()
source = import_scala_source(archive)
person = source.bindings.entity_ids["person"]
roles = {s.situation: p.role for s in situation_table(source.account)
         for p in s.participants if p.entity == person}
assert roles[source.bindings.situation_ids["segment-summary-archive:event"]] == "theme"
assert roles[source.bindings.situation_ids["outcome"]] == "destination"
```

The local entity cost gives full credit for the same role and label, and half
credit for the same label in a different role. With these two candidates fixed,
changing only the recall assignment from theme to destination changes the two
entity costs from `(0, 0.5)` to `(0.5, 0)`. Other terms in the inference result
have their own evidence.

To examine the producer's original role assignments, use the independent
archive report. This also works for a text archive whose other layers exceed
the full importer's coverage.

```sh
archive=evidence/scala-source-import/participant-roles-0.7.0.json
out=$(mktemp -d)
storymodel inspect-scala-participants "$archive" --allow-export --output "$out/roles.json"
storymodel verify-scala-participants "$archive" "$out/roles.json"
```

Each row carries the producer's situation, entity, normalized role, and claim
metadata. A custom role keeps both its namespace and label. When building a
source account, independent claims about the same entity in the same role at
one occurrence contribute their combined text support. Each original witness
remains attributable. The live role assignment carries direct text evidence.
`source.retained_participants` keeps conjectures, derived roles, readings that
depend on upstream claims, and time or manner expressed as an entity edge.
In the War of the Ghosts archive, 92 of the 96 role claims are explicit. Three
inferred roles lack cited premises, and one patient role is a conjecture. All
four remain inspectable with their original citations. Only the 92 explicit
assignments qualify for live role scoring on this fixture.

### Read what an event declares

A Scala event records its polarity, its modality and, optionally, its aspect.
Source import v7 keeps all three on the Python event, and the account uses v10.
The fixture below is the six-character synthetic source with one event declared
negative, intended and habitual.

```python
from pathlib import Path
from storymodel.rich_account import situation_table
from storymodel.scala_source_import import import_scala_source

archive = Path("evidence/scala-source-import/qualified-event-0.7.0.json").read_bytes()
source = import_scala_source(archive)
event = source.bindings.situation_ids["segment-summary-archive:event"]
row = next(s for s in situation_table(source.account) if s.situation == event)
assert source.account.schema_version == "storymodel.account/v10"
assert (row.polarity, row.modality, row.aspect) == ("negative", "intended", "habitual")
```

The declaration is part of the event's identity. A denied event and an asserted
one with the same words are different occurrences. An event that declares
nothing keeps the identity and wire form it had before v10, and earlier source
receipts replay under their original reader. That reader refuses a qualified
event; it never drops the declaration.

Each consumer reads the declaration as follows:

| Consumer | What it does with an event's declaration |
|---|---|
| Situation table | Shows polarity and modality, and aspect when one is declared. |
| Rich alignment | Reports each as same, different or unknown. Eligibility is unchanged. |
| Local evidence | Without charts, raises `polarity`, `modality` and `context` from stated values. |
| Structural term | Compares the declared polarity as part of the projected chart. |
| Assessor questions | Show polarity and modality, and aspect when declared. Null is undeclared. |
| Experience projection | From v10, needs a positive, asserted declaration. |
| Chart projection | Recipe v4 repeats the declaration and keeps the v9 roles. |

Without charts, local evidence raises three facets from declarations. Each
needs matching predicates and a stated value:

- `polarity`: both sides declare opposite polarity.
- `modality`: one side asserts what the other declares intended, desired or
  counterfactual.
- `context`: the recall event is declared asserted, or necessary, and the
  source situation lies outside the narrated world.

An undeclared or unknown attribute raises none of them, and rich alignment
reports it as unknown. Aspect is carried and compared; no scoring rule uses
it, which matches the Scala cost model.

When both sides supply charts, chart comparison decides `polarity`, `context`
and `role-reversal`, as it already does for states. Only `modality` is still
read from the declaration. Two consequences follow:

- Chart comparison reads where content is embedded and does not consult
  modality. Recall content in the narrated world therefore conflicts with
  source content in a reported context whatever the recall event declares.
- An event's polarity is read from its chart. A projected chart carries the
  declared polarity. A chart recorded on the event must agree with the
  declaration: it either repeats it, or records none and carries the declared
  polarity on its focus predicate, as a parser's chart does. A chart that is
  silent or says otherwise is refused. A chart recorded on the recall unit is
  the parser's reading of the whole unit, and it is not checked against the
  events built from it.

The structural term also compares charts, and its kernel labels each predicate
with its polarity. Two events that declare the same polarity are equal on that
label, and so are two that declare none or declare it unknown. A declared
positive or negative polarity differs from an undeclared or unknown one, at one
price for either. A state of unknown polarity differs from a positive state in
the same way. Modality and aspect are not part of the label. So declare both
sides before comparing structural costs across them: use source import v7, and
the `chart/v1` profile for constructed events. An imported source read against
recall events built without the profile carries that difference on every pair
whose source event is declared positive or negative.

To build a qualified event from a recorded chart, record the declaration on the
chart observation and add `event_qualifiers="chart/v1"` to the construction
plan. The declaration applies to the chart's focus. Content governed by a focus
declared with a modality other than asserted or unknown is refused as
`qualified-governing-event`. Otherwise, content governed by a focus that is not
affirmed is refused as `unaffirmed-embedding`, declared or not. With the
profile and no recorded declaration, an event takes its polarity from the chart
and leaves modality unknown. Under the profile, a declared unknown modality
builds exactly what no declaration builds, row for row.
