# Sentence-windows JVM witness

```sh
root=$(pwd); clone=$(mktemp -d /private/tmp/storymodel4s-sentence-windows.XXXXXX)
git clone --shared --no-checkout "$root" "$clone"
git -C "$clone" checkout --detach b37258685ab6d930af638bf62180a885ec78ed26
cp "$root/port/evidence/sentence-windows/SentenceWindowsJvmWitness.scala" "$clone/features/src/test/scala/storymodel4s/features/"
cd "$clone"
sbt "-Devidence.sentence.fixture=$root/port/evidence/lexical-parity/cases.tsv" 'featuresJVM/Test/runMain storymodel4s.features.SentenceWindowsJvmWitness' > run-1.log 2>&1
sbt "-Devidence.sentence.fixture=$root/port/evidence/lexical-parity/cases.tsv" 'featuresJVM/Test/runMain storymodel4s.features.SentenceWindowsJvmWitness' > run-2.log 2>&1
sed -n '/^{"schema"/p' run-1.log > result-1.json; sed -n '/^{"schema"/p' run-2.log > result-2.json; cmp result-1.json result-2.json
jq . result-1.json > "$root/port/evidence/sentence-windows/results.json"
cd "$root"; rm -rf "$clone"
```
