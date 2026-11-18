# Scala boundary score and feature-use comparison

The witness calls the production score and ledger together, then asks the circularity
check which analysis features overlap the effective induction inputs. All five cases
use synthetic scalar values. In the exclusion case the Scala check issues no warning for the raw semantic
variable even though the score still includes its weighted contribution.
The Python regression checks both the score and its corresponding overlap. The
zero-weight case separates a missing measurement from an observed zero.

Run from the project root with sbt and jq installed.

```sh
set -e
repo=$(pwd)
probe=$(mktemp -d)
git clone --shared --no-checkout "$repo" "$probe"
git -C "$probe" checkout --detach 46f4223e8827313e3b237cd86517eaca73d29189
cp "$repo/port/evidence/boundary-use/BoundaryUseJvmWitness.scala" \
  "$probe/features/src/test/scala/storymodel4s/features/"
cd "$probe"
for run in 1 2; do
  sbt -Dsbt.supershell=false 'featuresJVM/Test/runMain storymodel4s.features.BoundaryUseJvmWitness' > "run-$run.log" 2>&1
  sed -n '/^{"referenceSha"/p' "run-$run.log" > "run-$run.json"
  jq -e '.rows | length == 5' "run-$run.json"
done
cmp run-1.json run-2.json
jq . run-1.json > normalized.json
jq -e --slurpfile saved "$repo/port/evidence/boundary-use/results.json" '. == $saved[0]' normalized.json
cd "$repo"
rm -rf "$probe"
```
