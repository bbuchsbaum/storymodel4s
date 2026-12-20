# ADR 0030 — Detail account and derived analysis projections

**Status:** Accepted — owner decisions of 2026-11-16 (direction) and 2026-12-10 (placement of
the account types, response frequency and producer wire). ADR 0031 decides held level.
The [account guide](../guide/detail-account.md) describes the recorded engineering path.

**Tracker:** bd-01M7J5Q5A9GXDK69JMZ2Q0FP7E. The measurement planning contract merged on main at
cb1a0b97a. The owner accepted the separation of content, fidelity and analysis, distinct-claim
span overlap, and conservative supported-only row coverage after discussion in this session.
This replaces the plan's blanket prohibition on atom overlap; the DL1 admission rule now links
this decision. The initial projection specification below remains distinct from the
implementation and wire-format choices, which are decided under "Implementation decisions".

## Account

A record has stable ID, exact recall UTF-16 support, content kind, address, source-reference
hypotheses, evidence/provenance, status and fidelity. Kinds include event, participant/action,
attribute, temporal, spatial, perceptual, dialogue, mental state, relation, semantic/general
knowledge, and discourse. Internal/external is never a kind.

Content, address, assessment status, observed discourse, reported phenomenology and fidelity are
orthogonal. Phenomenology requires explicit report or declared measurement; AI/content features do
not measure it. Fidelity never implies target address.

## Mandatory frozen packet

Every coding packet identifies stable film edition, authorized access route, frozen packet ID,
source-row/time evidence and provenance, recall units in canonical UTF-16 coordinates, and packet
version. Unavailable source evidence is recorded, not supplied by inference.

## Fidelity status and nine grades

Status is pending, completed, unavailable, or refused, each with reason. Completed substantive
assessment has exactly one of eight grades: **supported** (adequate source supports claim);
**gist-correct/detail-error(severity)** (central proposition supported, specified error);
**contradicted** (adequate source supports incompatibility); **recaller-inference** (expressed
conclusion rather than source claim); **external** (own knowledge/commentary, not source claim);
**invented** (presented as source content but absent from adequate record); **unverifiable**
(record inadequate); **misread** (reviewer misunderstood expression).

Pending, unavailable and refused carry **not-assessed(reason)**, are not completed, and are not
counted as substantive grades. Misread is reviewer error: correct/recode or exclude the invalid
fidelity judgement only from fidelity and coverage analyses; retain the independently admitted
atom/address unless it is separately adjudicated invalid. External does not replace address or
derived internal/external.

## References and cast

References are single, joint, broad, alternative, unresolved, or typed external destination.
Broad never credits every contained row. Alternatives hold supported single/joint/broad/external
hypotheses; unresolved is never an alternative member. Cast identity is source-local; participant,
action and speaker tags cite source row, speech span or frame receipt. Model proposals/role labels
supply no authority.

Reference status is separate from reference outcome: **attempted** may yield an unresolved outcome;
**not-attempted**, **failed**, and **search-limited** record their reason and never coerce an
unresolved reference. Reference status is distinct from fidelity assessment status.

## Separate projections

**DL4 is source-row coverage/omission derived from DL3**, not internal atom counting. It fixes an
eligible source-row universe and reports each row present, absent, uncertain, or not-assessable.
No automatic credit follows broad/alternative reference, contradicted/invented grade, or missing
evidence. “Absent” means no qualifying evidence in the record, never proven omission.

The initial DL4 policy fixes the eligible source-row universe. A definite single or joint binding
with a supported grade credits **present**. Gist-detail bindings are retained per grade and reported
separately pending owner decision on severity; they receive no default credit. If no qualifying
present binding exists, unavailable required evidence or assessment yields **not-assessable**;
candidate, broad, or alternative-only evidence yields **uncertain**; otherwise an assessable row is
**absent**. Mixed evidence precedence is present > not-assessable > uncertain > absent. Reports
retain per-grade bindings, denominators, and excluded/unavailable rows.

Internal/external is independent DL1-based analysis. The initial
target-episode-novel-content/v1 classifies address before countability: TargetSpecific is internal;
OtherSpecific, personal and general knowledge are external; discourse and unresolved are reported
separately. A counting view may exclude discourse/repetitions, but those exclusions never change
address. It has its own denominator and does not require fidelity completion.

`Extended` and `RepeatedOrCategoric` do not establish target membership: the initial policy puts
them in unresolved target membership pending a narrower address. The inventory partitions every
atom into internal, external, unresolved, or excluded; countability exclusions (including discourse
and repetitions) are excluded rather than reclassified. Its headline fraction is
internal / (internal + external), reported only with both counts; unresolved and excluded remain
visible. Changing fidelity alone must not change this classification or fraction.

Distinct claims may share support. Overlap neither proves duplication nor permits arbitrary
splitting. Preserve claim identities and apply explicit counting rules instead of forcing
disjoint text spans. This policy was accepted by the owner on 2026-11-16.

## Rejected alternatives

- Internal/external as primitive kinds.
- Detail equals source event.
- Finished graph before span/evidence/source-row output.
- One probability for joint/broad/alternative reference.
- Word timing as memory timing.

## Implementation decisions

This ADR left four choices open on 2026-11-16.
[ADR 0031](0031-reference-measures-and-held-level-projection.md) has since decided two of them:
held-level allocation and the placement of reference measures. The owner decided the rest on
2026-12-10: the placement of the account types, the response frequency and the producer wire.
They bind the DL1-DL4 and contract implementation. ADR 0031's reference measures and onset
projection already exist in `align`.

### Type placement (owner, 2026-12-10)

There is no new module. Each type goes to the lowest module that already owns its subject.

- **`recall`:** the recall detail atom (exact span, content kind, address and discourse
  function). It describes recall alone and needs no source.
- **`recall`, moved down from `interview`:** the address vocabulary, that is `MemoryAddress` and
  the types it refers to, except identifiers, which go to `core`. `interview` sits above
  `align`, so nothing below it can use the vocabulary today. `interview` goes on using it from
  `recall`.
- **`align`:** the source reference (single, joint, broad, alternative, unresolved or typed
  external destination), reference status, fidelity status and grade, and the detail binding.
  They relate recall to source. The source reference replaces `ProvisionalReference`, which
  the ADR 0031 slice put there as a stand-in.
- **`core`:** the identifiers that lower modules must name: the cast identifier, and the
  identifiers of a recall unit, a detail atom and a source row. A binding in `align` cites a
  cast member and `align` does not depend on `document`; `features` depends only on `core`.
  `RecallUnitId` therefore moves down from `recall`.
- **`document`:** the cast and row record with its citations. Identity links follow ADRs 0024
  and 0027, whose identity types and resolver `document` owns.
- **`features`:** appended `FeatureTarget` cases for a recall unit, a detail atom and a source
  row, keyed by those `core` identifiers.

Derived analyses stay functions over the account and are never stored fields, as decided on
2026-11-16. The DL1 implementation
in `recall` derives `DetailCounts` from an admitted inventory, the session target and a
`DetailCountingPolicy`. It reports one `DetailBucket` per atom. Both policies exclude
repetitions and talk about the telling. An episode claim with an additional discourse function
keeps its stated address. The event-only example also excludes every non-event kind.
The bundle keeps its complete-unit inventory and exposes the admitted atoms of partial units
alongside it for both scoring and binding. Unit states and refusal reasons stay separate.

Rejected for DL1 was using `interview.scoring.AiScoringPolicy.Standard` unchanged. That policy
works on assessed interview facets and address distributions. It assigns extended and repeated
episodes to external classes. The film policies share its address vocabulary but leave target
membership unresolved in both cases. They use no facet or probability inferred from a film tag.

Wire tokens for a reply protocol stay in `pipeline`, where the existing reply protocols keep
theirs, and convert to these types on admission.

The DL3 implementation places `DetailReference` and its checked source in `align`. Each
admitted atom has one record. Each competing hypothesis has its own destination, cast decision,
context, assessment and reason. The adapter to the existing ADR 0031 measures carries that
structure without adding weights. Rejected was using a flat vector of source rows. That vector
cannot distinguish joint evidence, alternatives and a broad reference to one episode.

`detail-binding/v1` permits a single recorded attempt per question group. The answer has no
authority to declare its own scope, evidence of absence or identity links. The annotation-only
packet cannot establish invention. A proposed invention is refused. The grade remains in the
vocabulary for a future independently adequate record. Rejected was interpreting silence in
the current packet as evidence of absence.

Rejected: a new `detail` module, which adds a compile unit and a release artifact for types
that already have homes; the vocabulary in `pipeline`, which is JVM-only, so the portable view
and codec modules could not read it; and a second address vocabulary beside `interview`'s.

### Response frequency (owner, 2026-12-10)

An empirical response frequency is not a `MeasureKind`. It is a separate counted record:
attempts, valid responses, abstentions, failures, the count for each distinct answer, the rule
that makes two answers the same, and the model, prompt and sampling procedure. A rate is
derived on read from named counts and is never stored alone. A temporal query cannot be given
one, because it is not a measure. The record is built when a repeated-call study first needs
it; DL1-DL4 do not.

Rejected: a `MeasureKind` case. A measure kind labels one number, so the denominators that
ADR 0022 requires would travel separately or not at all, and every consumer that matches on
`MeasureKind` could treat the number as mass.

### Held level (ADR 0031)

[ADR 0031](0031-reference-measures-and-held-level-projection.md), section 3, decides this. An
onset-point projection and a held-interval projection are specified as separate types in
`align`, not `TemporalQuery.Allocation` cases, so an amount and a level cannot be mistaken for
each other. Nothing is added here.

### Producer wire (owner, 2026-12-10)

Detail replies (the DL1 inventory, and the DL3 binding with its fidelity) are new reply
protocols in the existing agent-mapping family. They use its record and replay path, which
already carries the Sherlock and FilmFestival scene runs. Fidelity grades use the tokens
`supported`, `gist-detail-error`, `contradicted`, `recaller-inference`, `external`, `invented`,
`unverifiable` and `misread`. Assessment status uses `pending`, `completed`, `unavailable` and
`refused`. The Python pilot on branch `codex/port-stage1-plan-20261116` already uses these
tokens, so one vocabulary serves both. A producer-written authority field is refused with a
reason, as the owner decided for NMP on 2026-10-24. The NMP proposal profile (planned ADR 0029)
is decided with the event-graph milestone and is not needed for DL1-DL4.

Rejected: waiting for the NMP profile before any detail output, and a third token set.

The DL4 implementation uses `DetailCoverage` in `align` and appends recall-unit, detail-atom
and source-row targets in `features`. The recall import remains an alias of the identifier in
`core`. Reusing a surface-unit identifier was rejected because equal text spans can name
different claims and a film row can lack a transcript span. A standalone story therefore
cannot validate those account targets.

The [readout](../guide/detail-views.md) keeps the complete checked account and its derived
views in separate fields of a delivery envelope. It retains per-grade citations separately
from supported-only presence. Storing coverage on a film row was rejected because coverage
depends on the session, its assessments and the policy. With no attempted binding the
session provides no assessable row outcomes. A failed search without a citation stays in
the processing totals. It cannot identify which particular row should be unavailable.

### Still open

Gist-detail coverage credit keeps the initial policy, reported separately with no default
credit, until a severity rule is decided. No human pilot or scientific validation is implied by
these decisions.

**Proposed by the implementing agent on 2026-12-10; accepted by the owner on 2026-12-11.**
(1) An atom's discourse is always stated: `Content`, `Function(f)` or `Repetition(earlier span)`;
rejected: an `Option` field, whose `None` could also mean "not assessed". (2) A `Discourse`-kind
atom's address is derived as `MemoryAddress.Discourse(f)` and no other kind has one; rejected: one
asserted independently of kind. (3) A repetition names an earlier unit and span, joined to atoms
on read; rejected: citing a `DetailId`, which no single reply can state.

**Proposed by the implementing agent on 2026-12-11; accepted by the owner on 2026-12-11.**
(4) One total map (`DetailTokens`) turns wire tokens into recall types. Kind `discourse` goes
with address `telling` only, whose address is derived from the function; an episode address with
a non-content function keeps the episode, and the atom's `DetailDiscourse` carries the function.
Rejected: routing such an atom to `MemoryAddress.Discourse`, which would erase its episode.
(5) `target` names the session's target episode, derived from participant, session and units
hash, since a detail export records no source; `other`, `extended` and `repeated` name one
unidentified episode per mention, derived from segmentation, unit, scope and span. Equal ids
are the only sameness claimed; unequal target ids do not mean different episodes, since two
sessions recalling one film get unequal ids until the export records the source (follow-up
filed). Rejected: one shared episode per scope, which would assert that unrelated mentions are
one episode.

The [synthetic rescore](../design/detail-coding/synthetic-worked-example.md) illustrates two
analyses of one unchanged detail account. It is a policy witness, not a human coding result.
