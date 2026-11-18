# JVM chart-pricing oracle

The Scala/JVM probe runs against `storymodel4s` commit `bb91417c6`. It builds seven compact checked charts, records their source and normalized role
representations, runs both the historical chart comparator and its order-free core, then uses the
existing `AnnaFixture` to emit the source-ordered `ChartDistance` leaf reductions and `ModeGate`
receipts.

`twin-*` proves that both comparison modes prefer a clean head over an otherwise identical negated
head, independent of IDs. `tie-*` is the interesting exact tie: its two `find` heads have equal
content and one gate each. Historical scoring chooses one forward partner by ID. Order-free
scoring retains both. Combining the forward and reverse comparisons gives one joint reading
with polarity and embedding conflicts in this fixture.

To reproduce the JSON, run these commands in Bash from the project root.

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-chart-pricing.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach bb91417c6
mkdir -p "$probe_clone/align/src/test/scala/storymodel4s/proposition"
cp "$probe_root/port/evidence/chart-pricing/ChartPricingJvmEvidence.scala" \
  "$probe_clone/align/src/test/scala/storymodel4s/proposition/"
cd "$probe_clone"
sbt 'alignJVM/Test/runMain storymodel4s.proposition.ChartPricingJvmEvidence' > run-1.log 2>&1
sbt 'alignJVM/Test/runMain storymodel4s.proposition.ChartPricingJvmEvidence' > run-2.log 2>&1
diff -u <(rg '^\{"schema"' run-1.log) <(rg '^\{"schema"' run-2.log)
```

`chart-pricing-jvm.json` is the one-line emission prettified without changing its values or field
order. The recorded values describe this synthetic fixture.
