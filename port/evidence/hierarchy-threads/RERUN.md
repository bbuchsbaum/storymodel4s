# Hierarchy threads JVM witness

The witness calls `NarrativeHierarchy.auxiliaryOf`, `primary`, and `primaryParent` on the
researcher-reviewed War of the Ghosts fixture at
`f36bbe13687f60a6bd68536959f54827b5b70fa0`. Its JSON contains only identifiers, enum labels,
and numeric metadata: no fixture narrative text is emitted.

Run from the project root with `sbt` and `jq` installed. The clone is a standalone disposable
checkout because sbt does not build correctly in linked worktrees.

```sh
set -e
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-hierarchy-threads.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach f36bbe13687f60a6bd68536959f54827b5b70fa0
cp "$probe_root/port/evidence/hierarchy-threads/HierarchyThreadsJvmWitness.scala" \
  "$probe_clone/fixtures/src/test/scala/storymodel4s/fixtures/wog/"
cd "$probe_clone"
for run in 1 2; do
  sbt -Dsbt.supershell=false \
    'fixturesJVM/Test/runMain storymodel4s.fixtures.wog.HierarchyThreadsJvmWitness' \
    > "run-$run.log" 2>&1
  sed -n '/^{"referenceSha"/p' "run-$run.log" > "run-$run.json"
  jq -e '(.auxiliary | length) == 1 and .primaryParentCount == 1 and .hasExtraPrimaryParent == false' \
    "run-$run.json"
done
cmp run-1.json run-2.json
jq . run-1.json > "$probe_root/port/evidence/hierarchy-threads/results.json"
cd "$probe_root"
rm -rf "$probe_clone"
```

The evidence establishes only this pinned JVM observation of the fixture hierarchy. It does not
validate general hierarchy admission, semantic validity of the auxiliary theme, or a scientific
claim about the source story.
