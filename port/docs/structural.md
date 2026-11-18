# Structural distance in recall alignment

To score the two recorded parser sentences against each other, run the example from `port/` with a fresh output directory.

```sh
python examples/parser_alignment.py data/parser-wl --structural-rounds 2
storymodel verify-account-inference data/parser-wl/source.json data/parser-wl/recall.json data/parser-wl/spec.json data/parser-wl/inference.json
```

In the resulting inference, both exact copies have structural distance 0. Both crossed pairs have distance 1. The historical predicate-and-role chart comparison gives those same crossed pairs distance 0.85. The local cell carries both measurements, the terms used in its price, and the observation IDs behind them. The [parser replay guide](parser-replay.md) explains how to resolve an observation to its cited spans.

## Comparing two charts

```python
from storymodel.structural import StructuralProgram

program = StructuralProgram(rounds=2)
source_profile = program.features(source_chart)
distance = source_profile.distance(program.features(recall_chart))
```

Each concept contributes its kind, its frame or lemma, and its polarity if it is a predicate. Each relation and embedded proposition contributes a vertex with directed connections to its endpoints. Literal values and unknown targets contribute a vertex per occurrence. During each refinement round a vertex receives a colour derived from its previous colour and the multiset of labelled incoming and outgoing neighbours. Typed keys preserve role namespaces, frame components and literal types. Renaming chart-local node IDs preserves the features.

For colour histograms `x` and `y` accumulated across all levels, including the initial labels, the kernel sums `x[c] * y[c] + min(x[c], y[c])` across colours. The two terms count subtree features and shared occurrences. Distance is one minus that sum divided by the geometric mean of the two self-kernels. Each self-kernel includes all its own colours, including colours absent on the other side. Different refinement depths return an unavailable comparison. A profile fingerprint identifies this feature representation. Several graphs can have the same WL features.

## Evidence used in a price

Supply a v3 `LocalEvidenceSpec` with both chart inventories and a `StructuralProgram`. The request records the method and refinement depth. The existing `costs.weights["structural"]` controls the term's contribution. Chart-only v2 and chart-free v1 requests retain their wire formats.

For each nominated source anchor, compatibility is checked on its constituent source events. A contradictory event retains its evidence and excluded facets. Only compatible charted events can contribute to the minimum. The member records show the individual distances so a reader can see which events supplied the minimum. The scorer reuses profiles across comparisons during a call. A strict recorded-table reference also uses the structural profile when identifying equivalent scoring inputs for a weighted structural term.

An empty chart has zero self-kernel. The raw Scala wrapper returns distance 1 in that case, and the Python profile reproduces it. The v3 account scorer records the empty chart as unmeasurable. Present but empty chart pairs count toward eligible weight, so the support fraction exposes their missing measurement. An absent inventory observation has its own missing reason and contributes no eligible structural weight. A structural-only policy excludes a pair with no measurement. A measured distance of 1 is reserved for an actual nonempty comparison in account pricing.

The [JVM witness](../evidence/structural/README.md) and the [preservation record](preservation.md) describe the engineering checks. Python currently keeps profiles in memory per operation. Persistent keyed receipts and reusable cross-call provider caches remain open.
