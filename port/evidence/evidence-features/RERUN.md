# Aggregate evidence-features JVM witness

This witness reads the admitted synthetic source in `port/evidence/lexical-parity/cases.tsv`,
builds an external `FeatureTrack.raw`, and runs production `Aggregate.overTargets` on exact
discontinuous `SpanSet` supports at `caa2c5cd7c4cf83845e03f1014ca4bec63352d50`.

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-evidence-features.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach caa2c5cd7c4cf83845e03f1014ca4bec63352d50
cp "$probe_root/port/evidence/evidence-features/AggregateEvidenceFeaturesJvmWitness.scala" \
  "$probe_clone/features/src/test/scala/storymodel4s/features/"
cd "$probe_clone"
sbt "-Devidence.features.fixture=$probe_root/port/evidence/lexical-parity/cases.tsv" \
  'featuresJVM/Test/runMain storymodel4s.features.AggregateEvidenceFeaturesJvmWitness' > run-1.log 2>&1
sbt "-Devidence.features.fixture=$probe_root/port/evidence/lexical-parity/cases.tsv" \
  'featuresJVM/Test/runMain storymodel4s.features.AggregateEvidenceFeaturesJvmWitness' > run-2.log 2>&1
sed -n '/^{"schema"/p' run-1.log > result-1.json
sed -n '/^{"schema"/p' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/evidence-features/results.json"
cd "$probe_root"
rm -rf "$probe_clone"
```

`targets` records the requested support; each aggregate output records both `originalSupport` and
the actual production `outputSupport`. The `numeric-split` target has two separated spans inside
one numeric token, so it detects accidental duplicate counting without depending on adjacent-span
canonicalization. The witness is a synthetic JVM control. It does not establish lexical validity,
calibration, corpus behavior, or full cross-language qualification.
