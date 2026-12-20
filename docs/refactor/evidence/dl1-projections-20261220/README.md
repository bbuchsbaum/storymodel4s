# DL1 scoring on the replayed inventory

The [Sherlock checkpoint](../dl1-sherlock-detail-20261211/README.md) established inventory
replay. This check covers the two scoring policies in [ADR 0030](../../../adr/0030-detail-account-and-derived-analysis.md).
At `5098bdf58808de1ed4eb077e8f88ae2f3e85326c` the inputs were the offsets in the
[worked example](../../../design/detail-coding/synthetic-worked-example.md) and the
[admitted fixture](../../../../pipeline/src/test/resources/agentmapping/detail-bundle/ADMISSION.txt).
No new participant data, model calls or human judgements enter this check.

| Input | Counting policy | Internal | External | Unresolved | Excluded | Internal fraction |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Worked example | target-episode-novel-content/v1 | 3 | 0 | 0 | 0 | 3/3 |
| Worked example | target-event-only/v1 | 2 | 0 | 0 | 1 | 2/2 |
| Replayed bundle | target-episode-novel-content/v1 | 6 | 2 | 0 | 2 | 6/8 |
| Replayed bundle | target-event-only/v1 | 2 | 1 | 0 | 7 | 2/3 |
| Mixed placement test | Either | 1 | 3 | 3 | 2 | 1/4 |

The worked example keeps the same three identities under both policies. The attribute
shares words with an event. The event-only policy excludes the attribute. In the saved
bundle seven atoms are in fully answered units and three more were admitted in a partial
unit. The original inventory retains its complete-unit meaning. Both policies use the ten
admitted atoms. Refused entries and units without measured coverage keep their own states.
An empty resolved denominator gives no fraction.

Run from a standalone clone at this revision.

```sh
sbt -batch 'set ThisBuild / tlFatalWarnings := true' \
  'recallJVM/testOnly *DetailCount*' 'pipeline/testOnly *DetailBundleSuite'
```

All six counting and construction checks and all 29 bundle checks passed. Three independent
changes each compiled and failed only the indicated assertion.

| Temporary change | Test that failed | Passing siblings |
| --- | --- | ---: |
| Accept any target-specific episode ID | a foreign target cannot disappear behind the event-only filter | 4 |
| Classify extended and repeated episodes as external | unresolved and excluded atoms stay visible outside the resolved denominator | 4 |
| File only complete units in the admitted inventory | both policies account for partial admissions in the replayed bundle | 28 |

For the separate span and segmentation controls run
`sbt -batch 'recallJVM/testOnly *RecallDetailUnforgeableSuite'`.
No inference about agreement with human detail coding follows.
