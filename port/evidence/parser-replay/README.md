# Offline parser replay witness

This fixture is a corpus-free, provider-free Scala/JVM witness for the real parser wire boundary.
Its only source text is the existing synthetic `provider-parser` `TestFixtures` source
`The boy wants to go. A girl sleeps.`; it uses both admitted sentences and their exact `want-01`
and `sleep-01` PENMAN strings. `ParserReplayJvmEvidence.scala` derives their atlas sentence/token
axes from this existing fixture, then uses production `ParserEnvelope` to emit
`storymodel4s.parser.request/v1`. It uses production `AgentEnvelope` plus
`ReplyInterpretation` to emit `storymodel4s.parser.result/v2` from an authored local PENMAN string;
it never constructs a network client, reads a recording, or sees participant data.

`request.json` and `result.json` are exact UTF-8 fixture bytes (one compact JSON line, with no
final LF). The runner compares the emitted bytes exactly, then supplies the result to a local
`ParserTransport[Id]` and runs the production `JsonAmrCandidateProvider` admission court. It
requires two admitted proposals with `explicit-index-list/v1`, though their reply order is
intentionally reversed. The court must restore request-ID order and reproduce the observed
chart summaries (concepts `3,2`; relations `3,1`). It then mutates just the first `providerNodeId`
to an empty string and requires the court to keep the independent sibling admitted while refusing
the `want` row with `ProviderNodeIdInvalid(0)`.

`providerNodeId` is provenance, not graph identity: the producer derives it from every decoded
PENMAN marker. A concept uses its node variable (`w`); a role uses `role:<edge>`; an edge target
uses `target:<edge>`. The court treats the value as an opaque, nonblank, whitespace-free bounded
identifier while binding its ordered row and exact token indices to the request. This is distinct
from transport identity: request/result runtime fingerprints and config checksums bind the
exchange, whereas provider-node identifiers explain which parser-local marker produced each
accepted alignment.

Reproduce the fixture against Scala revision `657f98c0e` in a standalone clone.

```sh
probe_root=$(pwd)
probe_clone=$(mktemp -d /private/tmp/storymodel4s-parser-replay.XXXXXX)
git clone --shared --no-checkout "$probe_root" "$probe_clone"
git -C "$probe_clone" checkout --detach 657f98c0e
cp "$probe_root/port/evidence/parser-replay/ParserReplayJvmEvidence.scala" \
  "$probe_clone/provider-agent/src/test/scala/storymodel4s/provider/agent/"
cd "$probe_clone"
sbt "providerAgent/Test/runMain storymodel4s.provider.agent.ParserReplayJvmEvidence $probe_root/port/evidence/parser-replay"
```

The source text and graphs come from the existing Scala parser tests. The reported results cover deterministic local serialization and admission.
