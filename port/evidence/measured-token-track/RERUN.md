# Measured token-track JVM witness

This witness uses the existing admitted synthetic source in
`port/evidence/lexical-parity/cases.tsv`. It builds a sparse production `FeatureTrack.raw`, runs
`Windowed` under lexical and all-token eligibility, and calls `Reduction.reduce` with the
production weighted-mean reducer. Inputs and outputs are token-ordinal based in `results.json`.

Rerun in a disposable standalone shared clone pinned to `323f67fac945d96ea8d91a368cf2eec19d978feb`:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-measured-token-track.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 323f67fac945d96ea8d91a368cf2eec19d978feb
cp "$probe_root/port/evidence/measured-token-track/MeasuredTokenTrackJvmWitness.scala" \
  "$probe_clone/features/src/test/scala/storymodel4s/features/"
cd "$probe_clone"
sbt "-Dmeasured.token.track.fixture=$probe_root/port/evidence/lexical-parity/cases.tsv" \
  'featuresJVM/Test/runMain storymodel4s.features.MeasuredTokenTrackJvmWitness' > run-1.log 2>&1
sbt "-Dmeasured.token.track.fixture=$probe_root/port/evidence/lexical-parity/cases.tsv" \
  'featuresJVM/Test/runMain storymodel4s.features.MeasuredTokenTrackJvmWitness' > run-2.log 2>&1
sed -n '/^{"schema"/p' run-1.log > result-1.json
sed -n '/^{"schema"/p' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/measured-token-track/results.json"
```

This is a synthetic JVM control, not lexical validation, calibration, corpus behavior, or full
cross-language qualification.
