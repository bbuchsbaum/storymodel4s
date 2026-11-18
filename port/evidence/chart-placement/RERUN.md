# Chart placement JVM witness

`ChartPlacementJvmWitness.scala` measures production quotation scanning/containment and
`ContextPlacement.heldChain` at `373142421b49ab2e74555828816e1ff7d23807da`. Inputs contain only
abstract tokens and punctuation. `results.json` is the captured JVM output.

Rerun from a disposable standalone shared clone:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-chart-placement.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 373142421b49ab2e74555828816e1ff7d23807da
cp "$probe_root/port/evidence/chart-placement/ChartPlacementJvmWitness.scala" \
  "$probe_clone/document/src/test/scala/storymodel4s/document/"
cd "$probe_clone"
sbt 'documentJVM/Test/runMain storymodel4s.document.ChartPlacementJvmWitness' > run-1.log 2>&1
sbt 'documentJVM/Test/runMain storymodel4s.document.ChartPlacementJvmWitness' > run-2.log 2>&1
sed -n '/^{"schema"/p' run-1.log > result-1.json
sed -n '/^{"schema"/p' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/chart-placement/results.json"
```

The UTF-16 case deliberately supplies a `TextSpan` whose start splits an emoji surrogate pair.
`TextSpan` itself represents intervals and accepts it; the witness reports the malformed slice and
quotation decision. This is not an assertion that source or chart validators accept that span.
The evidence establishes only the listed synthetic JVM behavior at the pinned revision.
