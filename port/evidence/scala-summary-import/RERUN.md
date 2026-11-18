# Canonical Scala summary-import archives

All payloads use only the synthetic tokens `anchor`, `violetmarker`, and
`ambermarker`. They contain no narrative excerpt or participant data.

| archive | producer revision | Scala decode/re-encode result |
| --- | --- | --- |
| `model-0.5.0-stated.json` | `c3ba84bd9^` | canonical `0.5.0` |
| `model-0.6.0-stated.json` | `c3ba84bd9` | canonical `0.6.0` |
| `model-0.7.0-*.json` | `14f713ad4` | canonical `0.7.0` (all four) |

`stated` records source text `anchor`, selected value `violetmarker`, rival
`ambermarker`, raw rival credence `0.5`, and span-backed deterministic
provenance. The 0.7 archives additionally distinguish all three typed gaps:
`not-proposed`, `not-accepted`, and `not-emitted`.

To compare the 0.7 writer with the four committed files, run the following from the
repository root. Each fixture contains the canonical JSON string and the writer's final
line feed. The archive receipt hashes both.

```sh
set -e
repo=$(pwd)
evidence="$repo/port/evidence/scala-summary-import"
probe=$(mktemp -d)
git clone --shared --no-checkout "$repo" "$probe"
git -C "$probe" checkout --detach 14f713ad4
cp "$evidence/SegmentSummaryArchiveJvmEvidence.scala" "$probe/fixtures/src/test/scala/storymodel4s/fixtures/"
(cd "$probe" && sbt -Dsbt.supershell=false 'fixturesJVM/Test/runMain storymodel4s.fixtures.SegmentSummaryArchiveJvmEvidence' > writer.log 2>&1)
for outcome in stated not-proposed not-accepted not-emitted; do
  sed -n "s/^ARCHIVE:$outcome://p" "$probe/writer.log" > "$probe/$outcome.json"
  cmp "$probe/$outcome.json" "$evidence/model-0.7.0-$outcome.json"
done
```

For each older writer, use a fresh clone at the corresponding revision in the table.
Copy `SegmentSummaryArchive050JvmEvidence.scala` or `SegmentSummaryArchive060JvmEvidence.scala`
to `fixtures/.jvm/src/test/scala/storymodel4s/fixtures/`, creating the directory if needed.
Substitute that object's name in the same `runMain` command. Each older writer emits one
line beginning with `{`. Compare that line, including the final line feed, with its
`model-<version>-stated.json` fixture.

The matching Scala codecs also decoded and re-encoded each canonical JSON string
identically. For 0.7, `archives-0.7.0.json` records the file SHA-256 values.
