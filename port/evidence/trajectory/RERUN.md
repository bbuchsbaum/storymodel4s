# Discourse trajectory JVM witness

This witness calls production `DiscourseTrajectory.derive` at Scala revision
`491b3a1fff88a4bb9f5f951d1f328490ef47018a`. It uses the admitted War of the Ghosts graph and
surface atlas. Its second and third calls are bounded variants: one supplies an incomplete-cast
predicate; the other appends a synthetic boundary belief. Output contains only identifiers, enum
labels, numeric measurements, and a surface-unit identifier—no story excerpts.

The port analogue is a synthetic trajectory case with these exact observations:

| Scala case | Python analogue | Expected observation |
|---|---|---|
| `ym2-enters-canoe -> ym1-goes-home` | adjacent expanded casts | sets `{ym2,canoe,young-men}` and `{ym1,young-men}` yield Jaccard `0.25`, turnover `0.75` |
| same pair with destination unresolved | incomplete cast flag | turnover is missing with `InputUnresolved`, not a partial-cast number |
| `let-us-go-home -> reported-shot` | reverse local temporal edge | speech-local context `wog:ctx:speech-warriors-3`, `JumpBackward(None)` |
| synthetic boundary after destination sentence | sentence-window predicate | the boundary is included although the destination begins mid-sentence; this records the current Scala predicate's overreach |

Run in a disposable standalone clone to isolate the JVM build from the shared checkout.

```sh
set -e
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-trajectory.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 491b3a1fff88a4bb9f5f951d1f328490ef47018a
cp "$probe_root/port/evidence/trajectory/DiscourseTrajectoryJvmWitness.scala" \
  "$probe_clone/fixtures/src/test/scala/storymodel4s/fixtures/wog/"
cd "$probe_clone"
for run in 1 2; do
  sbt -Dsbt.supershell=false \
    'fixturesJVM/Test/runMain storymodel4s.fixtures.wog.DiscourseTrajectoryJvmWitness' \
    > "run-$run.log" 2>&1
  sed -n '/^{"schema":"storymodel4s\/discourse-trajectory-jvm-witness\/v1"/p' \
    "run-$run.log" > "run-$run.json"
  jq -e '
    .jaccard == 0.25 and
    .turnover == {kind:"observed", value:0.75} and
    .incompleteCastTurnover == {kind:"missing", reason:"InputUnresolved"} and
    .reverseTemporal.worldTimeContext == "wog:ctx:speech-warriors-3" and
    .reverseTemporal.transition == "JumpBackward(None)" and
    .boundaryOwnDestinationSentenceIncluded == true
  ' "run-$run.json"
done
cmp run-1.json run-2.json
jq . run-1.json > "$probe_root/port/evidence/trajectory/results.json"
cd "$probe_root"
rm -rf "$probe_clone"
```

This is a pinned behavioral witness for the stated fixture and synthetic variants. It does not
validate a general boundary policy, complete cast resolution in real data, or any scientific claim
about the source story.
