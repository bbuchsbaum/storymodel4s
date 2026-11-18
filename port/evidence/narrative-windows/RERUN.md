# Narrative-windows JVM witness

This production `Windowed.overBasis` witness reads the admitted synthetic source in
`port/evidence/lexical-parity/cases.tsv`. It pins Scala source revision
`4ec2f096b42624bdf66b82d0afb4678b0cccb7cd` and uses a disposable standalone shared clone.

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-narrative-windows.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 4ec2f096b42624bdf66b82d0afb4678b0cccb7cd
cp "$probe_root/port/evidence/narrative-windows/NarrativeWindowsJvmWitness.scala" "$probe_clone/features/src/test/scala/storymodel4s/features/"
cd "$probe_clone"
sbt "-Devidence.narrative.fixture=$probe_root/port/evidence/lexical-parity/cases.tsv" 'featuresJVM/Test/runMain storymodel4s.features.NarrativeWindowsJvmWitness' > run-1.log 2>&1
sbt "-Devidence.narrative.fixture=$probe_root/port/evidence/lexical-parity/cases.tsv" 'featuresJVM/Test/runMain storymodel4s.features.NarrativeWindowsJvmWitness' > run-2.log 2>&1
sed -n '/^{"schema"/p' run-1.log > result-1.json
sed -n '/^{"schema"/p' run-2.log > result-2.json
cmp result-1.json result-2.json
jq . result-1.json > "$probe_root/port/evidence/narrative-windows/results.json"
cd "$probe_root"
rm -rf "$probe_clone"
```

This is a synthetic JVM behavior receipt, not a lexical, corpus, calibration, or cross-language claim.
