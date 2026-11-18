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
