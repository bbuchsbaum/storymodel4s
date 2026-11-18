/Users/bbuchsbaum/.rvm/scripts/rvm:29: operation not permitted: ps
# AMR export JVM witness

`AmrExportJvmWitness.scala` is a synthetic, corpus-free JVM witness for the AMR bridge at
the source revision recorded in `result.json`. It covers one chart/AMR cycle with a shared node,
an incoming inverse edge, an extension role, and nested embeddings. It also records a correction
case: removing lexicon-derived normalized roles from an otherwise valid chart is currently accepted
under `Strict` (with no loss reason), and reimporting the exported AMR regenerates `ARG0`/`ARG1`
from `StarterLexicon`. `Lossy` is also accepted, but is not needed to expose that omission.

Reproduce from a standalone clone (sbt cannot run in a linked worktree):

```sh
git clone --shared /Users/bbuchsbaum/code/scala/storymodel4s /tmp/storymodel4s-amr-export-witness
git -C /tmp/storymodel4s-amr-export-witness checkout --detach de5801e4f
cp port/evidence/amr-export/AmrExportJvmWitness.scala \
  /tmp/storymodel4s-amr-export-witness/amr-interop/src/test/scala/storymodel4s/amr/
cd /tmp/storymodel4s-amr-export-witness
sbt -batch 'amrInteropJVM/Test/runMain storymodel4s.amr.AmrExportJvmWitness'
```

The output is one JSON object. It is local synthetic engineering evidence for these conversion
properties only; it does not establish parser quality, corpus coverage, or semantic accuracy.
