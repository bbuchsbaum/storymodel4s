# Frame lexicon JVM evidence

`FrameLexiconJvmEvidence.scala` executes the Scala `StarterLexicon`, `ToChart`, and
`SchemaChecker` in one synthetic, deterministic JVM probe. It emits the complete starter
lexicon (sorted by frame ID and argument index), normalization observations for known, non-breaking-space-padded,
custom, untagged, unknown-frame, and abstract `-91` cases, plus checker observations for duplicate,
unlicensed, missing-required, and unknown frames.

The probe is copied into a standalone shared clone for the reference run. The package data is the `starter_lexicon` value. The file `frame-lexicon-jvm.json` preserves the complete JSON line emitted by the JVM.

The run used StoryModel revision `19f4a18f4fe38378481115a0030e9511fec375a7`, sbt 1.12.14 and Java 25.0.1. Two independently started sbt processes emitted identical JSON, with SHA-256 `cf6c91e2b05ff55f597aee461efb6259fb1fe60c8bb8a78e517406cd421b77a6` including the final newline. The Python test reads this file and checks the 63 frame definitions, all 149 arguments, the six role outcomes and four schema findings. The non-breaking-space-padded tag is retained as a custom `propbank` label rather than normalized as `Agent`.

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-frame-lexicon.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 19f4a18f4fe38378481115a0030e9511fec375a7
cp "$probe_root/port/evidence/frame-lexicon/FrameLexiconJvmEvidence.scala" \
  "$probe_clone/amr-interop/src/test/scala/storymodel4s/amr/"
cd "$probe_clone"
sbt 'amrInteropJVM/Test/runMain storymodel4s.amr.FrameLexiconJvmEvidence' > run-1.log 2>&1
sbt 'amrInteropJVM/Test/runMain storymodel4s.amr.FrameLexiconJvmEvidence' > run-2.log 2>&1
diff -u <(rg '^\{"schema"' run-1.log) <(rg '^\{"schema"' run-2.log)
```

The identifiers in the probe are synthetic. This is local engineering evidence for these
specific Scala behaviors; it does not establish a complete PropBank inventory, corpus validity,
or complete Scala/Python behavioral parity.
