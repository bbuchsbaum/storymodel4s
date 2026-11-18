# From a recorded parser exchange to scored charts

Given a Scala parser request, its recorded response and the original account, Python can reconstruct the proposition charts used to score recall. The binding identifies the account revision, both exact files, the declared recording origin, and the document and occurrence for each request ID. A successful replay verifies what those bytes produce. Establishing who supplied the recording depends on how the original checksums were obtained.

Run this example from the port directory with the package installed. It uses the existing two-sentence Scala test fixture twice, once as the source and once as a synthetic verbatim recall. It writes the accounts, bindings, replay receipts and inference result into a new directory.

```sh
python examples/parser_alignment.py data/parser-example
storymodel replay-parser data/parser-example/source.json data/parser-example/source-binding.json \
  evidence/parser-replay/request.json evidence/parser-replay/result.json \
  --output data/parser-example/cli-source-replay.json
storymodel verify-parser-replay data/parser-example/source.json data/parser-example/source-binding.json \
  evidence/parser-replay/request.json evidence/parser-replay/result.json \
  data/parser-example/cli-source-replay.json
storymodel infer-accounts data/parser-example/source.json data/parser-example/recall.json \
  data/parser-example/spec.json --output data/parser-example/cli-inference.json
```

The parser can return items in a different order. Replay joins them by request ID and keeps the original response order. Inspect `attempts` for each expected sentence's proposal, provider failure, abstention, or admission error. An absent or duplicated answer leaves that request without a chart. An unexpected ID is recorded in the batch receipt. A mismatched runtime or configuration, a changed file, or a request that cannot be tied to the original text invalidates the replay.

For an admitted proposal, the chart preserves predicate frames, role direction, shared participants, negation and embedded propositions. Alignment markers identify the exact UTF-16 token spans that support a concept or relation. The model-input echo, token IDs and text, sidecar ordinals, marker indices and dialect are checked. The issuer's node label is opaque and stays recoverable in the original hashed reply. Python also checks that the supplied token axis covers the non-whitespace sentence text, so omitting a word on both sides of the exchange cannot erase it from the account.

## Multiple readings

`replay_parser(account, binding, request_bytes, response_bytes)` returns every attempt. Its `charts` property contains the resolved inventory that can be passed to `ChartEvidence`. The CLI can emit this inventory directly with `--inventory-only`. If multiple requests propose a chart for one occurrence, the binding can select a request ID for that occurrence. With no choice, its alternatives appear in `unresolved` and its score has no parser chart.

For runs from different parsers or repeated samples, pass the recorded triples to `replay_parser_pool(account, recordings)`. Each run retains its own request IDs and byte receipts. The pool lists the observation IDs for each unresolved occurrence. To select one, pass `choices={owner_id: observation_id}`. A loss or reversal in the scorer can be traced through these IDs to the original exchange. The pool does not estimate the probability of any proposal.

This path handles offline PENMAN proposals with the explicit-index-list marker dialect. The charts consume the built-in role lexicon. Live model dispatch, custom frame lexicons, graph-to-PENMAN export and other adapter dialects remain separate. [Scala wire fixture](../evidence/parser-replay/README.md) · [Chart scoring](chart-alignment.md)
