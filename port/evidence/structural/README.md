# JVM WL oracle

`wl-grakern-jvm.json` records an actual run at StoryModel `60396c210c51e83b8729d79a30dec1c81e2500a3`
and grakern `0329c43c88a0b71e9aa4456723bb16bac2fa3841`. Both SHAs were checked out and printed before
the run.

To regenerate, make a standalone shared clone at the source SHA (not the primary checkout), check
out grakern at the pinned SHA, copy `OracleProbe.scala` to
`embed-grakern/src/test/scala/storymodel4s/embed/grakern/OracleProbe.scala`, then run:

```
sbt -Dstorymodel4s.grakern.build=/path/to/grakern \
  'embedGrakern/Test/runMain storymodel4s.embed.grakern.OracleProbe'
```

`jvm-run-60396c210.json` is the captured raw stdout of the exact checked-in probe after scalafmt.
Its kernel and distance fields are audited JVM outputs: `PreparedSources.kernelRow` and
`GrakernStructuralDistance.apply`, respectively. `wl-grakern-jvm.json` transcribes those fields
into typed golden cases. The multiplicity `subtreeDot`, `assignmentIntersection`, and self-total
fields are analytical round-zero checks (6, 2, 12, 8), not probe output. In particular,
empty/empty has kernel zero and distance one. `test_structural_jvm.py` replays the recorded
distance through the Python public API.
