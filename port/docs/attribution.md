# Context holders from recorded candidates

`resolve_context_holders(account, identity_annotations, holder_proposals)` derives holders
without changing the account, its contexts or occurrence IDs. Both recordings are exact JSON
strings. Identity annotations use the existing [text identity](identity.md) contract.
The result retains that complete identity result, the account digest, the exact proposal-byte
digest, attribution origin, export grant and a decision for every context.

```python
from storymodel import resolve_context_holders, verify_attribution, attribution_table

result = resolve_context_holders(account, forms_json, holders_json)
verify_attribution(account, forms_json, holders_json, result)
rows = attribution_table(account, forms_json, holders_json, result)
```

The holder-proposals envelope contains `schema_version: storymodel.holder-proposals/v1`,
`account_sha256`, `origin` and `contexts`. Each completed proposal names a context, a possibly
empty list of candidate **mention occurrence IDs**, and evidence contained in that context's
recorded attribution evidence. This text profile requires the context evidence and candidates
to belong to one document. Candidate mentions can precede the context or occur in another unit;
no nearest-speaker heuristic is applied. The record is an attributed interpretation, not proof
that an exact quotation entails a particular speaker.

The deterministic rule uses every candidate's verified identity:

| Input | Holder result |
|---|---|
| No candidates in a completed proposal | `unattributed / no-candidate` |
| At least one candidate has unresolved identity | `unattributed / unresolved-candidate` |
| All candidates resolve, but to several identity classes | `unattributed / several-candidates` |
| All candidates resolve to one identity class | `named`, with that referent ID |
| Proposal missing | `not-attempted` |
| Explicit processing outcome | `not-attempted`, `failed` or `unsupported`, with its reason |
| Narrated, hypothetical or counterfactual context | `not-applicable`; a holder proposal for it is invalid |

Several mentions of the same referent are one holder. A readable candidate beside an unreadable
candidate does not justify picking the readable one. Candidate order does not affect the result.
Invalid or foreign proposals refuse the whole batch; they are not converted into legitimate
abstentions. Result verification recomputes both identity and attribution from the original
recordings, checking typed Python objects before serialization.

`attribution_table` is a checked consumer for events and states. It preserves the full original
context record, role occurrences, evidence and holder decision. The holder addresses a
`TextReferent` in `result.identity.referents`; it does not replace any account-local entity.
Different recall sessions keep independent identities. A change to any account content,
including its export grant, invalidates the input binding. The API can compute privately on
denied accounts; CLI producers check the grant before opening the recordings. The verifier
can check denied artifacts but emits only a verification receipt.

For a situation inside a quotation, belief or imagined scene, request the enclosing holders
with `attribution_table(..., include_enclosing=True)` or `attribution-table --include-enclosing`.
`row.context` and `row.holder` describe the immediate frame.
`row.enclosing_holders` lists the holder decisions for its ancestors, nearest first. Each
decision carries its frame ID, status, and any supporting mentions and evidence. Use the
frame ID to retrieve the context kind and parent from the account. An empty list means that
no ancestor has a holder role. The default output omits this field.

For example, consider a counterfactual inside an unattributed memory inside a named report.
The counterfactual's own holder is inapplicable. The enclosing list contains the memory's
unresolved holder followed by the report's named speaker. First-person identity stops at
the memory. The named speaker remains available when inspecting who reported the passage.

Run the complete abstract construction example and its installed commands:

```sh
python examples/attribution_workflow.py data/attribution-example
cd data/attribution-example
storymodel resolve-holders account.json identity-annotations.json holder-proposals.json --output holders.json
storymodel verify-attribution account.json identity-annotations.json holder-proposals.json holders.json
storymodel attribution-table account.json identity-annotations.json holder-proposals.json holders.json --output rows.json
```

This profile supports `reported`, `believed` and `intended` text contexts in legacy accounts
and adds `desire`, `memory` and `imagination` in [v5 accounts](contexts.md). Hypothetical and
counterfactual frames are explicitly holderless. Existing construction prompts remain unchanged;
the full vocabulary uses an opt-in v2 construction contract. Playback attribution, automatic
chart/quotation candidate discovery and attribution-aware assessment remain required work.
[Attributed identity](held-identity.md) consumes holders in a separate second pass;
the example saves it alongside the unchanged base result, where first-person identity remains
open. Addressee and plural-group inference are still unavailable. No claims are promoted to narrated-world
truth, and no extraction accuracy or executed Scala runtime parity is claimed.
