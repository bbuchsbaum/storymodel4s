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

This path handles offline PENMAN proposals with the explicit-index-list marker dialect. Live model dispatch and other adapter dialects remain open. Checked chart export is described below. [Scala wire fixture](../evidence/parser-replay/README.md) · [Chart scoring](chart-alignment.md)

## Replay with a particular frame lexicon

A numbered role such as `ARG1` has a meaning specific to its frame. An explicit lexicon can supply a licensed participant role, an argument with no functional tag, or several senses of the same lemma. A custom tag retains its PropBank namespace. Tag parsing follows the reference lexicon’s ASCII case and padding rules. A nonbreaking space is part of a tag’s identity. The chart always retains the source argument number.

Supply a full lexicon on a v2 parser binding. The example accepts its JSON representation and uses it for both accounts. Run from `port/` with a fresh output directory.

```sh
python examples/parser_alignment.py data/parser-custom --frame-lexicon src/storymodel/starter-lexicon.json --structural-rounds 2
storymodel verify-parser-replay data/parser-custom/recall.json data/parser-custom/recall-binding.json evidence/parser-replay/request.json evidence/parser-replay/result.json data/parser-custom/recall-replay.json
```

For a study lexicon, pass a JSON file of the same shape. The same lexicon works in Python.

```python
from storymodel.amr import decode_penman
from storymodel.frame_lexicon import FrameArgument, FrameLexicon, FrameSpec

lexicon = FrameLexicon(version="study-1", frames=(
    FrameSpec(id="test-01", gloss="synthetic frame", arguments=(
        FrameArgument(index=1, description="participant", functional_tag="PPT"),
    )),
))
chart, markers = decode_penman("(f / test-01 :ARG1 (x / item))", lexicon=lexicon)
assert chart.relations[0].role.normalized.value == "patient"
assert lexicon.check(chart) == ()
```

The supplied definitions replace the starter for that binding. An absent frame or unlicensed argument leaves the numbered role unnormalized. Each proposed attempt records its schema findings, including an empty list for a checked proposal with no findings. Unknown frames and missing required arguments are warnings. Duplicate and unlicensed arguments have error severity in the schema checker. Both remain inspectable on the admitted proposal. Replay still enforces the graph and grounding requirements.

The binding embeds the definitions needed to reproduce the interpretation. Its output and each observation receipt bind their content digest, including glosses, aliases and untagged arguments. Frame and argument order are canonicalized. Repeating a frame ID or argument number refuses the lexicon. Two lexicons with the same version label can therefore be distinguished during replay and pool resolution. Earlier v1 bindings continue to use the bundled starter and their original receipt format.

## Export a chart to PENMAN

Use `encode_penman(chart, lexicon=lexicon)` from `storymodel.amr_export` to get a PENMAN string and a map from chart concept IDs to PENMAN variables. Strict mode reads the emitted graph back under the selected lexicon. It compares focus, concepts, polarity, relations with both source and normalized roles, and embedded propositions. Relation order and variable names do not affect the comparison. Present and absent declarations of unknown polarity carry the same chart meaning.

For instance, an input chart can have `want-01 ARG1` with no normalized role. Under the starter lexicon, the same PENMAN edge reads back with the role `patient`. Strict export raises `InexpressibleChart`. Its `differences` attribute identifies the original and recovered readings. To accept such changes, call `encode_penman(chart, lexicon=lexicon, policy="lossy")` and inspect `result.differences`. An empty graph or a disconnected component still prevents producing a single rooted graph.

For a recorded proposal, the account-bound command bundles the original observation, including its text spans and producer receipt, with the graph and audit. Use the observation ID from the replay inventory. Run these commands from `port/` after the parser example above.

```sh
storymodel replay-parser data/parser-custom/recall.json data/parser-custom/recall-binding.json evidence/parser-replay/request.json evidence/parser-replay/result.json --inventory-only --output data/parser-custom/inventory.json
obs=$(python -c 'import json; print(json.load(open("data/parser-custom/inventory.json"))["observations"][0]["id"])')
storymodel export-penman data/parser-custom/recall.json data/parser-custom/inventory.json "$obs" --frame-lexicon src/storymodel/starter-lexicon.json --output data/parser-custom/graph.json
storymodel verify-penman-export data/parser-custom/recall.json data/parser-custom/inventory.json "$obs" data/parser-custom/graph.json --frame-lexicon src/storymodel/starter-lexicon.json
python -c 'import json; print(json.load(open("data/parser-custom/graph.json"))["graph"]["penman"])'
```

The `graph.penman` field is the text for another AMR tool. The surrounding JSON preserves the occurrence-specific evidence that plain PENMAN omits. The verifier resolves the observation against its account again and recomputes the export using the supplied lexicon and policy.
