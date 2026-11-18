# Calibration JVM witness

The source under test is pinned to `55f022fbf66f6b2be8e74f1ed65dedb45d7a5c36`.

From a standalone shared clone at that revision, copy `CalibrationWitness.scala` to
`align/src/test/scala/storymodel4s/align/CalibrationWitness.scala`, then run:

```sh
sbt 'alignJVM/Test/runMain storymodel4s.align.CalibrationWitness'
```

Capture its single JSON line as `results.json`. It also records the selected temperature and
score-0.8 prediction for the exactly flat fit `(0.5, true), (0.5, false)`. The runner aborts
unless the empty metrics are zero and equal-mass ECE is `0.5` for TTFF and `0.0` for TFTF at the
same tied scores and two bins.
The ordered difference is deliberate evidence that equal-mass bin membership inherits the input
order for score ties; it is not an accuracy or scientific-calibration claim.
