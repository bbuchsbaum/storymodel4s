# Token-kernels JVM witness

This synthetic receipt measures production token-axis kernel weighting, edge behavior, missingness,
and lexical eligibility against the admitted lexical-parity source. It uses a disposable shared
clone and deletes it after preserving the formatted receipt.

Run from the repository root:

```sh
root=$(pwd); clone=$(mktemp -d /private/tmp/storymodel4s-token-kernels.XXXXXX)
git clone --shared --no-checkout "$root" "$clone"
git -C "$clone" checkout --detach bf6f571592f208064d65dc1f4c53bcaa5cf04d01
cp "$root/port/evidence/token-kernels/TokenKernelsJvmWitness.scala" "$clone/features/src/test/scala/storymodel4s/features/"
cd "$clone"
sbt "-Devidence.kernel.fixture=$root/port/evidence/lexical-parity/cases.tsv" 'featuresJVM/Test/runMain storymodel4s.features.TokenKernelsJvmWitness' > run-1.log 2>&1
sbt "-Devidence.kernel.fixture=$root/port/evidence/lexical-parity/cases.tsv" 'featuresJVM/Test/runMain storymodel4s.features.TokenKernelsJvmWitness' > run-2.log 2>&1
sed -n '/^{"schema"/p' run-1.log > result-1.json; sed -n '/^{"schema"/p' run-2.log > result-2.json; cmp result-1.json result-2.json
jq . result-1.json > "$root/port/evidence/token-kernels/results.json"
cd "$root"
rm -rf "$clone"
```
