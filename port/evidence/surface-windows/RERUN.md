# Surface windows JVM witness

`SurfaceWindowsJvmWitness.scala` reads the existing synthetic lexical-parity fixture and executes
production `TokenTracks.measure`, `SurfaceSequence.windows`, and `Windowed` at
`6c9f157119e00bf4d7bd743232fb7002ee7eccaf`. It reports raw lexical status, exact token ranges,
effective coverage, edge handling, and scalar reductions.

Rerun from a disposable standalone shared clone:

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-surface-windows.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 6c9f157119e00bf4d7bd743232fb7002ee7eccaf
cp "$probe_root/port/evidence/surface-windows/SurfaceWindowsJvmWitness.scala" \
  "$probe_clone/features/src/test/scala/storymodel4s/features/"
cd "$probe_clone"
sbt "-Dsurface.windows.fixture=$probe_root/port/evidence/lexical-parity/cases.tsv" \
  'featuresJVM/Test/runMain storymodel4s.features.SurfaceWindowsJvmWitness' > run-1.log 2>&1
sbt "-Dsurface.windows.fixture=$probe_root/port/evidence/lexical-parity/cases.tsv" \
  'featuresJVM/Test/runMain storymodel4s.features.SurfaceWindowsJvmWitness' > run-2.log 2>&1
sed -n '/^{"schema"/p' run-1.log > result-1.json
sed -n '/^{"schema"/p' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/surface-windows/results.json"
```

This is synthetic JVM behavior only. It does not establish lexical validity, calibration, corpus
behavior, or whole-port parity.
