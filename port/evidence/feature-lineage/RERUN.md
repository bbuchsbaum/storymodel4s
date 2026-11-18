# Scala feature dependency comparison

The probe executes the pinned `DerivationGraph` implementation on a diamond with
two raw sources and four derived spaces. It records every direct-input, ancestry,
stale-descendant and raw-status query for all six spaces. An absent name and
three refused graph updates are checked separately.

Run from the project root with sbt and jq installed.

```sh
set -e
repo=$(pwd)
probe=$(mktemp -d)
git clone --shared --no-checkout "$repo" "$probe"
git -C "$probe" checkout --detach c894bdcb278dce070e1ebbbd5a671e29b2bfc519
cp "$repo/port/evidence/feature-lineage/FeatureLineageJvmWitness.scala" \
  "$probe/features/src/test/scala/storymodel4s/features/"
cd "$probe"
for run in 1 2; do
  sbt -Dsbt.supershell=false 'featuresJVM/Test/runMain storymodel4s.features.FeatureLineageJvmWitness' > "run-$run.log" 2>&1
  sed -n '/^{"schema"/p' "run-$run.log" > "run-$run.json"
  jq -e '.queries | length == 6' "run-$run.json"
done
cmp run-1.json run-2.json
jq . run-1.json > normalized.json
cmp normalized.json "$repo/port/evidence/feature-lineage/results.json"
cd "$repo"
rm -rf "$probe"
```
