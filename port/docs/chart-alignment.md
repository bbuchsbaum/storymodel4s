# Proposition charts in account alignment

A chart can distinguish an event from a recall that names the same participants but reverses their roles. Attach charts to individual occurrences, then inspect the local evidence before interpreting a sequence result. The built-in projection reads accepted text events and states. It takes the predicate, named participant roles, state polarity and enclosing contexts from each account. A supplied chart can also describe frames, partial or literal fillers and embedded propositions.

From the port directory, run the synthetic example in a new output directory.

```sh
python examples/chart_alignment.py data/chart-example
cd data/chart-example
storymodel infer-accounts source.json recall.json spec.json --output replay.json
storymodel verify-account-inference source.json recall.json spec.json replay.json
storymodel local-reference source.json recall.json reference-spec.json --output local.json
storymodel verify-local-reference source.json recall.json reference-spec.json local.json
```

In Python, use `project_situation_charts(source)` and `project_situation_charts(recall)` to build the two inventories in `ChartEvidence`. Pass them as `charts` in version 2 of `LocalEvidenceSpec`. Each observation binds its owner, text evidence, producer and receipt to a specific account revision. Consumption rechecks membership and spans and regenerates observations attributed to the built-in recipe. An external producer supplies its own receipt digest. Version 1 remains available for chart-free inputs. [Executable example](../examples/chart_alignment.py)

## Reading the result

Open `evidence.json` and inspect a cell's `chart.compared`. Each entry names the source event, the source observation, matched predicates, disagreement facets and any exclusion. The recall observation is recorded on the enclosing reduction. The price for a source scene is the minimum distance among compatible charted events in that scene. The receipt records every source member, including events without a chart. Eligibility, observed coverage, distortion and the weighted cost can be inspected separately.

The structural score weights concept agreement by 0.45, argument agreement by 0.40 and one minus the partiality penalty by 0.15. Distance is one minus this score. A polarity conflict can exclude a superficially identical event at distance zero. The inherited formula gives two empty charts a distance of 0.85. An absent chart instead has a missing reason and contributes no measured distance.

Version 3 can price an additional graph distance that compares the directed neighbourhoods of concepts and relations. Empty charts yield an explicit missing reason for that term. [Structural distance in recall alignment](structural.md)

Sequence inference preserves Scala's historical ordered matching. The strict local reference uses exact integer argument assignment and keeps equally good head readings. When readings imply different joint gate sets, pricing raises `AmbiguousChartGates` with the affected occurrence and alternatives. Recorded measurements use an ID-independent chart content key. Key construction refuses excessive unresolved symmetry rather than allowing different graphs to share a measurement. Neither comparison requires an external model. [Scala fixture and rerun instructions](../evidence/chart-pricing/README.md)

## Tracing a disagreement to text

The example writes `role-evidence.json` for the role-reversal cell. Use the source and recall observation IDs in that cell's receipt to look up the two charts, then ask either chart for the supports of a concept or a relation.

```python
member = cell.chart.compared[0]
observation = spec.charts.source.lookup(source, member.observation)
relation = observation.chart.relations[0]
for support in observation.supports_for(relation):
    document = next(d for d in source.documents if d.id == support.document)
    print([span.slice(document.text) for span in support.spans])
```

Projection recipe v2 carries over the situation evidence for the predicate and the participation evidence for each role. An entity or context gets its own alignment only where its accepted evidence is contained in this occurrence. A role can therefore have support while the entity lacks a local mention. A whole-row citation stays a whole-row citation. Discontinuous supports retain their original UTF-16 intervals. Lookups recheck the account revision, graph targets and text boundaries. Supplied alignments can cite one structural relation or a set of concepts. Adding an alignment changes the observation identity but leaves the chart content available to the scorer unchanged. Saved projections using recipe v1 still replay.

## Place a chart concept in context

`place_chart_concept(account, inventory, observation_id, concept_id)` proposes where the
concept's content belongs. It follows incoming embedding edges to the outermost container,
then reads the canonical text's paired straight and curly double quotation marks. The
result lists frames from outermost to innermost. A placed concept with an empty path has
narrated placement under this reading. The account and chart keep their original IDs.

Replay the existing offline parser example from `port/` in a new directory. Its first
observation records a desire and the predicate that expresses its content.

```sh
python examples/interview_chart_projection.py data/placement-example
cd data/placement-example
obs=$(python -c 'import json; print(next(o["id"] for o in json.load(open("mental-charts.json"))["observations"] if o["chart"]["embedded"]))')
storymodel place-chart-concept graph.json mental-charts.json "$obs" g --output placement.json
storymodel verify-chart-placement graph.json mental-charts.json "$obs" g placement.json
```

The content concept `g` has one desire frame. The frame cites the predicate's own span,
and lists `b` as a possible holder from the chart. Establishing that candidate's entity
identity requires separate evidence. Holderless hypothetical and counterfactual frames
have no holder question. For a holder-bearing embedding, all distinct agent and experiencer
node candidates survive, along with the count of holder-role fillers lacking a node.

The method gives a concept's individual alignments precedence over shared alignments and
keeps discontinuous evidence in UTF-16 coordinates. A speech embedding that enters exactly
one quotation records both sources of evidence on one frame. A belief crossing the same
boundary retains a separate quotation frame. A quotation supported solely by marks has
an unassessed speaker. Cross-sentence speaker inference requires a sentence axis and is
outside this method.

A refused proposal names the obstacle, including competing incoming embeddings, a cycle,
an unknown embedding kind, missing concept alignment or incompatible quotations. It
reports malformed quote marks with their offsets. An anchor that crosses an inner
quotation is undecidable even if an outer quotation contains it. A quotation lying
entirely in a gap between evidence spans does not place those spans inside speech.

A pinned JVM comparison exercises the same two-level embedding path, ambiguous and cyclic
parents, and nested quotation marks. Scala and Python agree on the ordinary nested span.
On a span crossing the inner opening mark, Scala returns the outer quotation and Python
reports the inner boundary. [Probe, results and rerun instructions](../evidence/chart-placement/RERUN.md)

## Construct situations from selected chart readings

`construct-chart-situations ACCOUNT INVENTORY PLAN` turns declared readings of chart
predicates into a revised account. The plan is explicit: it cannot infer whether a
predicate denotes an event or a state.

Continue the recorded example above after `mental-charts.json` and `graph.json` have
been written. This plan selects the desire content predicate as an event.

```sh
cat > construction-plan.json <<EOF
{"selections":[{"observation":"$obs","concept":"g","kind":"event"}]}
EOF
storymodel construct-chart-situations graph.json mental-charts.json construction-plan.json --output construction.json
storymodel verify-chart-construction graph.json mental-charts.json construction-plan.json construction.json
```

The full construction packet retains every selection, its chart placement, the
outermost-to-innermost context IDs, the accepted situation ID, or a specific refusal.
`--account-only` writes exactly the revised account when a consumer needs only the
graph. Verification always recomputes and compares the full packet. Only source-row
and recall-unit observations can construct situations. Event readings require positive
predicate polarity unless the plan carries the `event_qualifiers` profile described below;
property readings are state-only and retain their declared polarity.
Unknown or negative embedding predicates, pre-existing overlapping situation evidence,
and unsupported concept kinds remain recorded refusals rather than claims.

Both construction profiles require the selected predicate to be the chart focus or to reach it
through explicit embedding edges. A purpose clause alone supplies no evidence that its
event occurred. For example, construction can admit the departure in a departure with
a stated purpose while it refuses to assert that the purpose was achieved. A marked
command or question, an unresolved question or choice node, and a conditional whose
two branches the graph cannot express also produce explicit refusals. The chart and
its placement remain available for inspection in each case.

## Opt-in participant mentions and holder readout

Add `"participants":"aligned-mentions/v1"` to a construction plan to bind only role
targets that are uniquely aligned entity mentions in the same chart observation. The
construction packet then records each chart role's outcome, including unnormalized roles
and edges whose targets are other predicates.

Use `"participants":"aligned-mentions/v2"` to also bind the standardized `theme`,
`stimulus`, `instrument`, `beneficiary`, `source`, `destination`, `cause`, and `result`
roles. It produces a `storymodel.chart-construction/v3` receipt. Its account remains at
the prior compatible version when every emitted participant role is legacy; it becomes
`storymodel.account/v9` only when it emits an expanded role. `time` and `manner` remain
circumstances, not entity participants. Custom roles, and native discourse roles such as
`speaker` and `recipient`, remain named-but-unnormalized chart roles rather than being
silently reclassified. A v9 account projects with
`storymodel.accepted-situation-chart/v3`, so those standardized entity roles round-trip.

Add `"event_qualifiers":"chart/v1"` to carry what an event declares. A chart observation
may record `event_qualifiers` for its focus predicate: polarity, modality and an optional
aspect. The recorded polarity must equal the chart's polarity for that predicate. The
profile builds the focus as an event with that declaration and produces a
`storymodel.chart-construction/v4` receipt. Any other event takes its polarity from the
chart and leaves modality unknown. An account that gains an event this way becomes
`storymodel.account/v10` and projects with `storymodel.accepted-situation-chart/v4`.

Three refusals keep a declaration from being lost or misapplied:

- `event-qualifiers-require-profile`: the focus carries a declaration and the plan omits
  the profile.
- `qualified-event-kind-mismatch`: the plan reads the declared focus as a state.
- `qualified-governing-event`: the selection is other content in a chart whose focus is
  declared with a modality other than asserted or unknown. Under the profile, a declared
  unknown modality builds what no declaration builds. Content under a focus that is not
  affirmed is refused as `unaffirmed-embedding`, as it is without a declaration.

The offline example reuses the pinned parser request and response used above, constructs
the narrated `want` state and desire-scoped `go` event, and saves every input and result.

```sh
python examples/chart_participants.py data/chart-participants
cd data/chart-participants
storymodel verify-chart-construction graph.json mental-charts.json construction-plan.json construction.json
```

Both selected predicates retain the same graph-local `boy` mention as an explicitly
normalized agent. The `want` edge to the embedded `go` predicate is recorded as a
non-entity target. The `sleep` observation's unmapped `ARG0` stays open. The example also writes a synthetic, provenance-labelled annotation for the
already constructed `boy` mention and uses the normal holder readout to show the desire
holder conditional on that annotation. Omitting the annotation leaves the holder
unattributed.

A new mention requires one unshared, contiguous filler citation in the observation.
Distinct overlapping new citations stay open for every affected reading in the batch.
The resolver can reuse an existing document-local entity whose complete citation exactly
matches the filler, including a discontinuous citation. Only that existing record
supplies a label for the discontinuous text. A selected child can supply a frame and
its holder evidence even when the holding predicate was not selected as a situation.
If a holder argument lacks a recognized role or an unambiguous mention, the holder
proposal records the gap. Other accepted participants keep their evidence.

## Role-exchange gate

Local evidence spec v4 compares whole, case-normalized labels on the same full predicate.
A reversal requires two distinct labels to move in opposite directions between agent and
patient. A filler observed in both roles cannot establish either move. The member receipt
names the labels that moved and records missing roles or predicates separately. If both
occurrences have charts, their existing proposition comparison supplies the gate. The v4
graph rule also applies to uncovered members in a partially charted scene. Versions 1–3
replay the original token-overlap rule, which can flag identical reflexive events.

The example constructs one source and three independent recalls of the same abstract
text, `AA PP BB`. It retrieves candidates without supplied targets, prices them, and
decodes each recall. Run these commands from the port directory.

```sh
python examples/chart_role_alignment.py data/chart-role-alignment
cd data/chart-role-alignment
storymodel verify-chart-construction swapped-base.json swapped-charts.json swapped-plan.json swapped-construction.json
storymodel verify-account-inference source.json swapped.json swapped-spec.json swapped-inference.json
```

All three recalls have lexical distance zero from the source situation. With both roles
retained, the decoded source situation has no distortion facet. Swapping them records
`aa` moving from agent to patient and `bb` from patient to agent, and the decoded state
carries `role-reversal`. Omitting the patient records `incomplete-roles` and leaves the
source situation eligible. Eligibility means the supplied evidence permits a match.
