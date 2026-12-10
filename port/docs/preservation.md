# What the pilot preserves

The destination is full working StoryModel4s capability in idiomatic Python, not a permanently
reduced subset. Small slices sequence the work; they do not cut scope. Every capability must
be ported, improved, or excluded with evidence that it is broken, redundant or stale.
Deferred functionality remains owed; passing pilot tests are not proof of full parity.

The owner's instruction is to preserve the best of StoryModel and StoryAtlas. Existing
behavior earns a place by its scientific or practical value, not by its implementation
language. A different implementation must retain the behavior or explicitly defer its
replacement. A deferral is not permission to remove the old capability.

The following rows are acceptance obligations, not claims that the pilot already implements
them. The source files and their inspected revisions are listed in [references.json](references.json).
During S1.0, bind each Stage 1 row to a named test or browser case and literal expected result.

| Asset | Preserve or reuse | Stage 1 witness |
|---|---|---|
| Exact text/media evidence and source identities | Preserve UTF-16 span meaning, discontinuous support, half-open ends, source/edition binding, exact times and deterministic identity. Use standard hashing rather than porting the SHA-256 implementation. | Non-BMP and repeated-text roundtrip; wrong-source and surrogate-splitting refusal; stable hashes; exact boundary behavior. |
| Rich source and recall accounts | Preserve entities, occurrence identity, details, contexts, part-whole and typed temporal/causal relations. Source construction remains independent of recall. | Shared participant across distinct events; several details per event; context-isolated speech; positive and foreign-endpoint cases for each bounded relation family. |
| Separate reference meanings and outcomes | Preserve single, joint, broad and alternative reference, narrative versus referent interpretation, external destinations, unresolved reference and processing statuses. | Broad reference gives no automatic constituent credit; joint and alternative differ; failed processing never becomes external content. |
| Detail, fidelity and analysis separation | Carry forward ADR 0030 rather than inventing a new scoring ontology. Address, content kind, discourse, assessment status and fidelity are distinct. | Fidelity-only change leaves address-based internal/external counts unchanged; distinct overlapping claims survive; policy changes retain the same account. |
| Missingness and uncertainty semantics | Preserve raw scores, normalized/transport mass, model posterior, calibrated probability and self-report as distinct meanings where supported. Keep unknown values explicit. | Categorical fixture has no invented posterior; unknown confidence stays unavailable; no silent normalization or thresholding. Numerical algorithms are deferred, not flattened into categorical data. |
| Measurement and temporal projection | Retain native support, declared target/grain, aggregation, allocation, eligibility, denominators and provenance. | Recall-indexed, correspondence and source-indexed tables; point onset does not become duration; held level differs from distributed amount; CLI/API agreement. |
| Complete accounting and bundle readback | Reuse the Python reader, but port the Scala reader's external input binding and reconstruction checks before trusting it. Preserve what the provider stated separately from the admitted judgment. | Missing unit, swapped slots, changed source/run/participant and coordinated row/judgment tampering detected against independently pinned inputs. |
| Recorded execution and recovery | Preserve preflight, bounded calls, record-before-parse, profile-bound cache identity, exclusive writer, uncertain-attempt handling and atomic publication. | Existing 429/500/malformed-reply/budget/resume/replay scenario with exact call counts; zero dispatch after invalid preflight; no duplicate call after valid recorded completion. |
| Independent scientific checks | Reuse fixtures, scorer definitions and mutation cases; keep a genuinely independent expected-value path. | Mutation kills a named assertion; comparison does not call the same production validator on both sides and label that independence. |
| Atlas linked inspection | Retain recall/source selection, exact supports, alternatives, coverage, calibration status and provenance. Rebuild the narrow interaction in React with keyboard operation and a text alternative to visual encodings. | Open a real output bundle, select a detail by keyboard, inspect its source/context and a nonlocalizable outcome. Text and graphics describe the same selection. No inference in the renderer. |
| Atlas saved investigations and export | Preserve artifact identity checks, validated selection/view state, scientific value integrity, explicit view settings and producer-granted export permissions. | Save/reopen reproduces state; replacement artifact refuses; viewport/crop changes do not change exported scientific values. Denied export refuses before constructing a download; unsupported grants fail closed. |
| Study infrastructure and data custody | Reuse adapters, manifests, model pins, recording identities, evaluation splits and local acquisition paths when their workflow is taken on. | Stage 1 uses admitted synthetic data only; manifests record compatibility. No study rerun or moved/deleted data is required. |

## Policies carried forward

[ADR 0030](../../docs/adr/0030-detail-account-and-derived-analysis.md) is accepted direction;
the port must not simplify away its distinctions:

- The initial source-row coverage rule credits definite single/joint **supported** bindings.
  Other grades remain inspectable; gist-detail error earns no default credit.
- Coverage precedence is present, then not-assessable, then uncertain, then absent. Broad
  and alternative-only evidence does not become definite presence. Absent means no qualifying
  evidence in the account, not proven psychological omission.
- The address/counting policy partitions atoms into internal, external, unresolved or excluded,
  with its own denominator. Fidelity changes alone cannot change that partition.
- Overlap is permitted for distinct claims. Claim identity and the counting policy determine
  credit. Missing fidelity does not erase independently admitted content.
- Self-reported phenomenology is separate from inferred content and source fidelity.

The [measurement contract](../../docs/plans/2026-11-16-detail-mapping-plan.md) supplies the
three analysis views and declared projections. It prescribes neither an fMRI model nor one
fixed scalar summary. Keep that freedom in the Python API.

## Source map

| Concern | Existing implementation/specification |
|---|---|
| Coordinates and deterministic identity | [span.scala](../../core/src/main/scala/storymodel4s/core/span.scala), [hash.scala](../../core/src/main/scala/storymodel4s/core/hash.scala), [ordinary transcript guide](../../docs/guide/ordinary-transcripts.md) |
| Replay and study admission | [StudyExecution.scala](../../pipeline/src/main/scala/storymodel4s/pipeline/agentmapping/StudyExecution.scala), [StudyExecutionSuite.scala](../../pipeline/src/test/scala/storymodel4s/pipeline/agentmapping/StudyExecutionSuite.scala) |
| Bundle semantics | [StudyBundle.scala](../../pipeline/src/main/scala/storymodel4s/pipeline/agentmapping/StudyBundle.scala), [StudyBundleSuite.scala](../../pipeline/src/test/scala/storymodel4s/pipeline/agentmapping/StudyBundleSuite.scala), [Python reader](../../tools/agentmapping/study_bundle.py), [Python tests](../../tools/agentmapping/test_study_bundle.py) |
| Provider boundary | [TextExecutionSuite.scala](../../provider-agent/src/test/scala/storymodel4s/provider/agent/TextExecutionSuite.scala), [RecordingsSuite.scala](../../provider-agent/src/test/scala/storymodel4s/provider/agent/RecordingsSuite.scala) |
| Admitted policy example | [Synthetic worked example](../../docs/design/detail-coding/synthetic-worked-example.md) |
| Atlas import/restore | [WorkspaceImport.scala](../../../storyatlas4s/shell/src/main/scala/storyatlas4s/shell/WorkspaceImport.scala), [WorkspaceController.scala](../../../storyatlas4s/shell/src/main/scala/storyatlas4s/shell/WorkspaceController.scala), [WorkspaceImportSuite.scala](../../../storyatlas4s/shell/src/test/scala/storyatlas4s/shell/WorkspaceImportSuite.scala) |
| Atlas inspection/export | [WorkspaceInspector.scala](../../../storyatlas4s/app/src/main/scala/storyatlas4s/app/WorkspaceInspector.scala), [WorkspaceExport.scala](../../../storyatlas4s/shell/src/main/scala/storyatlas4s/shell/WorkspaceExport.scala), [WorkspaceExportSuite.scala](../../../storyatlas4s/shell/src/test/scala/storyatlas4s/shell/WorkspaceExportSuite.scala) |

## Retained outside the first implementation

The existing Scala code, specialized algorithms, scientific tests and historical artifacts
remain available throughout the pilot. In particular, defer reimplementing the full graph-HSMM,
AMR interop, WL kernels, all embedding backends, media acquisition, the entire interview API,
all temporal/trajectory views and Atlas's full rendering/layout stack.

Each later adoption records the user workflow it enables, its compatibility contract, reusable
assets and independent checks. Preserve graph extensibility, sparse representations and
scientific meaning now; implement additional algorithms when the workflow needs them.

No preservation claim is established by a line-count reduction or by copying a type name.
Judge the retained behavior at its input, saved artifact and researcher-visible output.

## P2.1 source construction contract

Bead `bd-01M7KKCY94B9NWXAQSFM15EQ66` supplies an anchored-row construction path rather than
translating a finished Scala compiler. The bounded Scala lookup found hand-built graph fixtures
and admission primitives, not a working observation-to-rich-graph caller. This does not exclude
any graph capability from the later phases.

| Retained behavior | Scala source / caller / test evidence | Python path and independent witness |
|---|---|---|
| Proposal and accepted claim are distinct; missing, unresolved and rejected outcomes survive. | `acquire/resolve.scala` `Resolution`, `ClaimFamily`, `Resolver`, `CandidateLedger`; `ResolveSuite`, `D1aAcquireSupportSuite`. | `compile_source` and per-row `SourceRowResolution`; explicit row-status expected vector and atomic sibling-survival tests in `test_source.py`. This extractive profile does not claim Scala's critic/agreement/calibration policy. |
| Situations carry contexts; endpoints, roles, identities and evidence are checked. | `story/nodes.scala`, `StoryValidator` in `story/validate.scala`, `StoryModel.draft`; `story/Gens.scala` and `fixtures/wog/WarOfTheGhostsModel.scala` construct graph values directly. | Shared `_admission.admit_graph` plus ordinary `Account` admission. Source and recall context-promotion refusals, foreign row/role/quote guards and independent exact graph expectations. |
| Exact source edition and anchored observations remain independent of recall. | `core/textsource.scala` text-source/atlas construction; supplied atlases do not invent missing units. | `prepare_source` with exact UTF-16 rows; saved source digest reused by two distinct recall sessions; surrogate, overlap and foreign-side refusal. |
| Source evidence packets do not establish graph truth. | `pipeline/agentmapping/FilmOutline.scala`, `FilmOutlineSuite`; `AgentBundleSource.dictionary` joins annotations/media/targets and omits rows with missing joins. | Source result retains every requested row, including unsupported, failed and missing work. No silent row omission. `AgentAnswers.Field`/`AgentBundleSuite` are precedents for explicit processing states, not an equivalent source compiler. |

Compatibility: `storymodel.source-{request,proposal,result,recording}/v1` are new profiles;
the output uses unchanged Account v3. Existing extraction schemas, legacy Account v1/v2/v3
rules and accepted extraction graph identities remain unchanged. Public extraction proposal
imports are retained after moving shared implementation into a private module. Existing
recorded execution is reused without a second provider engine.

Independent checks: hand-stated expected source predicates, roles, UTF-16 supports and row
outcomes; JSON/account readback; two-session source reuse; source and recall attribution-guard
mutations; offline CLI/API agreement; installed example and schema drift checks. These prove
engineering behavior on admitted diagnostics, not extraction accuracy or scientific benefit.

Limitations still owed: state/place/time/playback evidence, relations, discontinuous proposal
quotes, cross-row coreference, scene/episode grouping, source construction diagnostics in the
inspector, semantic proposal evaluation and operational source adapters. Source completeness
is a receipt in `SourceResult`; exporting Account alone intentionally does not assert it.

## P2.2 first relation construction slice

Bead `bd-01M7KKF5KXSN6V0MA8KRSF7XF5`: `admit_relations` binds raw typed proposals to an exact
account, validates the complete edge union atomically, and exposes `relation_table` for an
executed notebook/CLI consumer. `verify_relations` recomputes the receipt. No existing source
or recall identity changes, and no extraction/source prompt schema changes.

Scala evidence: `story/relations.scala` distinguishes canonical Allen temporal relations,
causal kinds, reference kinds and entity relations; narrative containment lives separately in
`story/hierarchy.scala`. `StoryValidator` checks endpoints and context/interval constraints.
`ValidatorSuite` exercises temporal inverses, context scope and state targets; `ReviewFixesSuite`
exercises interval composition and membership cycles. `story/consistency.scala` separates
structural admission from narrative consistency and requires a cited cue for surface-explicit
causal claims. These are richer than the initial Account relation contract.

The [bounded relation guide](relations.md#bounded-compatibility-contract) records deliberate
narrowing: event-only `part_of` does not replace entity membership or narrative hierarchy;
`before` does not implement full Allen reasoning; the current same-context causal DAG does not
reproduce Scala's warning-based cross-context causal semantics. Those working capabilities stay
owed, together with epistemic status and entailed/hypothesized relation evidence. They are not
excluded by passing the bounded event-relation tests.

Independent witnesses: explicit endpoint/context/evidence tables, all existing four kinds on
source and recall, exact discontinuous quotes, atomic cycle/duplicate-identity refusals, preserved input
IDs, foreign recording and changed result refusal, offline CLI/API agreement and installed token
graph example. No causal/temporal truth or scientific validity is inferred from quoted text.

## P2.3 first text identity slice

Bead `bd-01M7KKFRRB3PRM7GK9QE9F6M4Z`: `resolve_text_identity` consumes account-bound,
quoted form annotations; `identity_role_table` verifies and consumes its sidecar while retaining
original event, role, mention and context IDs. Open mentions receive no canonical referent.

Scala source evidence: `document/coreference.scala` `EntityIdentity.resolve` and
`EntityIdentitySuite` implement introducing-label/type, unique preceding number-compatible
antecedents and a second holder pass. `mentionform.scala` infers a nominal only after receiving
a checked entity-like chart concept; Python labels alone do not supply that proof. `coref.scala`
derives canonical identity from member sets. ADR 0012 records why nearest-antecedent selection
and singleton referents for unresolved pronouns were rejected. ADRs 0024–0028 distinguish
licensed cross-modal identity, source construction, speech promotion and recall assessment.

Compatibility/improvement: retain local Python entity occurrences and put canonical text classes
in a versioned sidecar, rather than changing existing Account/recording schemas. Explicit form
and optional entity-type annotations replace unavailable checked-chart metadata. No automatic
nominal fallback or invented shared unknown type; missing earlier metadata blocks manufactured
uniqueness. Source and recall documents resolve separately. Exact supports establish discourse
order conservatively, including overlap refusal, instead of relying on ID/array order.

Checks use independently stated expected membership and open outcomes: repeated introducing
labels versus repeated pronouns, zero/one/several antecedents, unknown/missing input, no future
resolution, Unicode supports, document separation, unchanged contexts/IDs, source class stability
after pairing, forgery refusal and a saved installed CLI/role-table consumer. These are engineering
fixtures, not evidence of grammatical accuracy or empirical coreference performance.

Remaining capabilities: chart/quantity-based number, form acquisition, accepted context holders
and the full two-pass speech rule, cross-modal sufficient/distinctness licences, ambiguous source
identity classes, canonical graph projection and richer study consumers. The current identity
sidecar does not replace those working Scala paths; they remain explicit P2/P5 obligations.

## P3.1 first recorded direct mapping slice

Bead `bd-01M7KQ3B417J2ZP2165WSC3PJH`: [unit-only mapping](direct-mapping.md) adds a recorded,
graph-free row/scene route that consumes existing details and produces checked reference and
hypothesis-conditional fidelity. Existing bindings, addresses, inventories and graph IDs remain
unchanged. The same three analysis views consume its output.

Source evidence: Scala `pipeline/agentmapping/AgentPrompts.scala` renders all recall and global
target indices; `tools/sherlock_mapper/verify_claims.py` implements the graded assessor and uses
neighbor context. Python's separate versioned condition removes that recall-order information,
uses local aliases and exact quotes, and accounts for missing or invalid detail responses instead
of silently dropping them. `align/claimassessment.scala` is the richer fixed-population receipt
reference and remains owed, including conflicted support/counterevidence and reviewed absence.

Checks distinguish single/joint/broad/alternative/external, narrative/referent slots, conditional
evidence attribution, pending fidelity, all retained grades, invalid sibling isolation, discontinuous
support gaps, exact raw replay, changed-input refusal, collection/order invariance and three-view
readback. They establish deterministic admission and input conditions, not model quality.

Still owed: recurring-scene semantic validation, embedding channels, event/episode targets,
the fixed-question claim receipt and full P3 exit demonstration. This first route does not close P3.

## P2.4 first state and circumstance slice

Bead `bd-01M7KQ3022CTAA6M5AH1ZVCESA`: [v4 rich construction](rich-accounts.md) preserves states,
location roles and literal time/manner circumstances through independent recorded source/recall
construction, complete row receipts, pairing and a situation-table consumer. Shared validation
also permits state endpoints in the current relation and detail contracts. Legacy wire records
and prompts stay stable; old consumers reject v4 until explicitly upgraded.

Scala source: `story/nodes.scala` distinguishes events/states, polarity/modality and context-scoped
situations. Location is an entity type rather than a separate place node. `story/relations.scala`
models time/manner circumstances as supported phrases, not numeric clocks. Python preserves
those distinctions in this bounded profile; full typed entities and event qualifiers remain owed.

Evidence includes frozen pre-refactor legacy schema/request/prompt/result hashes, source reuse
across two recalls, exact state/role/context/circumstance refusals, recorded raw readback and a
consumer of every added collection. Recall inventories remain not-attempted because this graph
constructor does not extract details. This is not full P2, nor full Scala `TypedSupport` parity:
playback, richer contexts/relations/hierarchy, rich recall details and consumer integration remain.

## P2.5 rich detail-to-mapping integration

Bead `bd-01M7KSBXC2J91W0FNS5XS7K960`: the [recorded rich workflow](rich-detail-workflow.md)
admits expressed recall details into existing v4 situations, then consumes them through direct
mapping and the same analysis policies. Explicit inventory states distinguish completed zero,
missing, failed and valid partial work. Address/discourse proposals stay separate from reference
and fidelity; source situations cannot own recall details. Discontinuous text retains visible gaps.

This reuses `Detail`, `Inventory`, ADR 0030 policy and the earlier P3.1 resolver instead of adding
another estimator. V2 mapping envelopes retain v4 collections; frozen v1 schemas, requests,
prompts and outputs remain identical. Two recalls reuse one unchanged source in an installed-shape
example, with state-linked detail readback and all three views. The detail acquisition prompt is
snapshot-bound, so only the later mapping step has the unit-only input condition.

No existing details or completed inventories are silently replaced. Revision workflows, rich
grouping/summaries, remaining graph families, full structured alignment and the rest of P3–P6
remain owed. A connected bounded workflow is not full parity or a scientific accuracy result.

## P4.1 supplied-transition sequence inference

Bead `bd-01M7KVBD5K6101NP5DG2P2QK1M`: [sparse sequence inference](sequence-inference.md)
ports the numerical forward/backward, adjacent-flow and Viterbi path from `GraphHsmm.run`
in `align/hsmm.scala`. It consumes explicitly supplied per-unit states, finite costs and sparse
stochastic transition distributions. `align/matrix.scala` supplies the faithful/distorted/
external distinctions; `align/facets.scala` supplies the ten distortion facets. Input checking
does not assert that an anchor belongs to a scientific account or has passed `LocalEvidence`.

The three-unit seven-state `StructuralWeightSuite` oracle enumerates all 343 paths independently
of dynamic programming. Additional direct-path cases cover varying layers, unreachable states,
zero edges, numeric ties and wide cost cancellation. The installed example saves exact inputs
and results; CLI readback recomputes the complete result. Checked posterior/flow marginals and
source-state identity do not alone prove the inference result, hence input-bound verification.

Python improves cancellation handling with Decimal log messages and centered binary64
transcendental summation. A small versioned numerical tie tolerance and a digest fallback for
ambiguous rendered state keys are explicit differences from Scala's raw float/key comparison.
Old categorical and mapping artifacts are unchanged. Scientific posterior calibration and
the value of graph priors are not established by this engineering port.

Still owed: graph-feature transition construction, local-evidence and mode gates, refinement,
reconstruction/decision policies, richer alignment methods and feature/measurement consumers.
This kernel preserves the numerical path-weight model, not full Graph-HSMM workflow parity.

## Rich relation consumer integration

Bead `bd-01M7KYDXPJ4ZE61RWENP3GTWYG` connects v4 accounts to `admit_relations`,
`verify_relations`, `relation_table` and their existing CLI commands. The shared account validator
already checks both events and states; this slice makes them constructible and inspectable
through the same atomic admission engine. Explicit v2 proposal/result envelopes retain every
rich collection. Legacy v1 schema and output hashes are frozen before the extension.

Scala reference: `story/nodes.scala` defines both event and state situation nodes;
`story/validate.scala` checks situation endpoints for temporal, causal and reference edges.
The independent Python witnesses cover each bounded kind on source/recall and mixed/state
endpoints, foreign context/evidence refusals, union cycles, processing status, copied-object
tampering and exact account preservation. The installed rich relation example starts from
construction proposals and compares CLI/API readback. It is an engineering control.

This does not implement Scala's full temporal algebra, causal/reference subfamilies,
state-change edges, entity relations or `NarrativeHierarchy`. Pilot situation-to-situation
`part_of` is explicitly distinct from situation/segment membership under a narrative segment.
Identity and structured candidate consumers still need their own rich-account integration.

## Rich identity consumer integration

Bead `bd-01M7KZ12DNTKHFN1KSV5PNDKSG` extends `resolve_text_identity`, `verify_identity`,
`identity_role_table` and the existing CLI commands to complete v4 accounts. State participants
join event participants in context placement; rich role rows retain situation ID/kind, original
context, mention, role evidence and identity decision. No graph objects are rewritten.
The existing annotation/result schemas remain valid because they bind the full account digest
and address mentions, not event-only containers. Legacy schemas and output hashes are frozen.

Independent witnesses distinguish state-only root, attributed, missing and mixed placements;
the latter includes a root event and attributed state sharing a mention. First/second-person
mentions stay open with the appropriate missingness reason. Unique third-person resolution,
full-rich-account binding, forged-object refusal, nonempty detail/mapping preservation and
installed CLI role readback have executable controls. These extend the existing ADR 0012
bounded text-identity path; automatic acquisition, quantity, accepted holders, cross-modal
identity and canonical graph projection remain owed. Structured candidates are the next rich
consumer integration.

## Rich sparse candidate integration

Bead `bd-01M7KZENYZ218MH8RKSC8QDPYY` extends `align_account` and `verify_alignment` to
rich situation/detail graphs through one sparse engine. See the [rich candidate contract](alignment.md).
Same-kind predicate/role retrieval precedes the budget; the result exposes both declared source
universes. Qualifier and circumstance evidence is inspectable but does not decide reference or
fidelity. Old policy/result schemas and deterministic outputs are frozen before the extension.

The retained Scala distinction is consequential: `align/cost.scala` documents contradiction
while retaining an anchor under distorted mode, and ADR 0030 separates reference and fidelity.
The existing Python role-conflict veto remains a narrower heuristic. This integration does not
claim to port all Scala local evidence, mode gates or candidate methods.

Discriminating witnesses cover state-linked details, same-kind budget limits, wrong-kind
distractors, matching/differing/unknown qualifiers, alternatives and same-row ambiguity,
deterministic repeated-label circumstance evidence, prior assessments and complete graph
preservation. The installed example constructs one source and two recalls, admits details,
localizes both while exposing their polarity difference, and leaves fidelity pending in analysis.
The broader recurring-scene correspondence, semantic channels and full P3/P4 exits remain owed.

## Fixed-population attributed claim assessment

Bead `bd-01M7M0916GDS07X2Q0M0TCRQTK` ports the text ownership and complete-accounting path
from `align/claimassessment.scala` through `prepare_claim_assessment`, `assess_claims` and
`verify_claim_assessment`. The separate plan fixes recall-unit/source-target/facet questions
against the complete account snapshot before assessment success. Existing mappings are unchanged.

Scala's `ClaimAssessmentReceiptSuite` supplies independent requirements: seven derived states,
all questions retained in the denominator, five expressed/two resolved in the seven-state control,
support with unresolved context, conflicting evidence, unknown reference, source-origin ownership,
review/claim scope and complete submission accounting. Python improves semantic identity by
deriving question/citation IDs and refusing duplicate descriptions. Citations may originate from
a different source target than the assessed question; only physical ownership is certified.

The [claim-assessment contract](claim-assessment.md) exposes statuses/counts and the attribution
limits. Chart-element/provenance checks and media-bundle anchored support from the Scala suite
remain explicit outstanding seams: this first text profile refuses those fields rather than
accepting unchecked placeholders. Automatic semantic comparison, graded assessment integration
and full P3 correspondence remain owed. No question count is presented as accuracy or calibration.

## Separate recorded conditional fidelity

- **Reference behavior:** `tools/sherlock_mapper/verify_claims.py` is the retained graded study
  verifier: first compare extraction with recall, then distinguish supported, gist/detail error,
  contradicted, inference, unverifiable, invented and misread. It is a standalone script, not a
  production Scala caller of `ClaimAssessmentReceipt`. Accepted ADR 0030 adds the explicit
  external grade, hypothesis conditioning, missing statuses and supported-only analysis policy.
- **Python entry points:** `prepare_fidelity`, `fidelity_prompt`, `resolve_fidelity`,
  `verify_fidelity`, and recorded import/replay with four CLI commands. The actual consumer is
  the existing `project` analysis; the connected rich two-recall example exercises that path.
- **Improvement:** exact pending-slot selection, stable hypothesis identity, no implicit
  overwrite, per-question outcomes, strict raw/typed boundaries and input-bound offline replay.
  A single validator serves both direct mapping and subsequent grading. New public envelopes
  use the existing account union instead of a parallel legacy/rich result class hierarchy.
- **Compatibility:** existing mapping prompt/result/schema behavior stays unchanged; the moved
  quote/proposal definitions retain their old imports. Rich graph collections, details, address,
  inventories, source artifacts and reference values survive grading unchanged.
- **Changed condition / remaining work:** no neighboring recall or previous labels are shown;
  source quotes remain inside the chosen hypothesis. The study script's neighbor-aware and
  whole-film cross-target citation behavior needs a separately versioned profile. This slice
  does not convert fixed-question assessments into grades, infer semantic truth, establish
  assessor accuracy or finish recurring-scene correspondence. Event/episode targets, remaining
  semantic channels and reassessment history remain owed.

## Recurring-cast correspondence and source scene grouping

- **Actual path:** `examples/correspondence_workflow.py` constructs source and recall accounts,
  uses new `group_source_rows`, admits details, computes sparse structural diagnostics, replays
  direct mapping and conditional graded fidelity, and consumes results with `project` and
  separate fixed-question claim accounting. Two reordered recalls reuse the same source.
- **Behavior checked:** repeated cast with different actions, repeated actions with different
  manner, role swaps, changed manner, joint/broad/alternative references, explicit external
  destinations, revisits with distinct occurrence IDs, and unit-only prompt equality under
  reordering. Graph absence remains not-attempted; it is not converted to unresolved/external.
- **Source grouping:** uses the existing row/scene and parent contract from `Unit`; exact unions
  preserve gaps, prior membership is not overwritten, and the receipt exposes reidentified row
  IDs. Source-only preconditions prevent implicit migration of already mapped accounts. Full
  Scala `story` hierarchy remains a separate retained capability, not claimed by this helper.
- **Consumer evidence:** recorded source-row coverage is present/present/uncertain/absent.
  Removing definite supported credit leaves uncertainty; incomplete inventory withholds absence.
  Fidelity changes do not change address or recall classification. Original source bytes,
  non-unit graph collections and existing reference choices survive the full path.
- **Limits:** the sparse reference algorithm is executed; direct-reference and grading replies
  are scripted engineering controls, not an accuracy comparison. Semantic/embedding channels,
  event/episode grain, richer graph families and whole-film/neighbor-aware assessment remain owed.

## P4 source-layer and transition producer (2026-11-17)

`source_transitions.py` connects checked independent source/recall accounts and declared local
states/costs to the existing sequence kernel. Reference implementations: `align/hsmm.scala`
`TransitionFeatures.between` and `transitionRow`; `bridge/StorySourceView.scala` primary
containment, precedence cover and bounded entity continuity; `source.scala` declared scoring
coordinates. Relevant Scala witnesses: `TransitionFeaturesSuite`, `WorkedExampleSuite`,
`LocalEvidenceSuite` (the latter's complete producer remains owed).

Python entry points: `project_source`, `build_source_sequence`, their recomputing verifiers,
and `build-source-sequence`/`verify-source-sequence`. Independent evidence: analytical feature
and mixture assertions, tiny path enumeration, missingness/ownership/forgery refusals and
installed offline example. Mote: `bd-01M7M3WSMQ8VA0CPGSFQN54VK9`.

Preserved: source/distorted anchor transitions, external/unranked mixtures, declared-position
missingness, hierarchy directions, causal OR versus direction, sparse relation layers and
account-bound receipts. Explicit new recipe: first-occurrence discourse ordering, canonical
text opt-in per document, bounded cross-coordinate entity ordering, and external-population
refusal. Full local evidence/mode gates/cost production, chart-aware comparisons, semantic
providers, complete narrative construction, refinement and readouts remain owed. No new Scala
execution or scientific accuracy claim. [Contract and limits](source-transitions.md).

## P4 account-derived local evidence (2026-11-17)

Reference: `align/contentcost.scala`, `contentscore.scala`, `cost.scala` (default weights,
ModeGate, FunctionPrior, external costs, measured support), `evidence.scala` (gates before
pricing and unranked distinction), `lexicalscore.scala`, `recall/lexical.scala`, and the
segment summaries in `story/alignment.scala`/`bridge/StorySourceView.scala`. Existing witnesses:
`CostSuite`, `ContentLexicalSuite`, `LocalEvidenceSuite`, `GateProofSuite`, `WorkedExampleSuite`.

Python: `local_evidence.py` and `_lexical.py`; `derive_local_evidence`, `infer_accounts` and
their recomputing verifiers; CLI equivalents and `examples/account_inference.py`. Receipt
separates sparse nominations, gated modes, priced/default/imputed/missing/eligible terms,
weighted support, graph transitions and posteriors. Mote: `bd-01M7M59R5F72YYFCDEW1A4ZDB2`.

Preserved: shallow role/polarity/context/modality gates, all-engaged-member segment rule,
default weighted costs/priors, lexical fallback, semantic abstention versus ineligibility,
zero-support exclusion, all-zero weight support absence and external/unranked populations.
Explicit Python changes: aggregate same-role names, sensory term sets, declared automatic
recall sketch selection with ambiguity refusal, strict nomination ownership, sparse lexical
retrieval recipe, and wide scaling arithmetic. Lexical assets are copied exactly; recursive
y-consonant evaluation is replaced with an iterative calculation.

Remaining: charts/structural evidence and providers, outcome/cause slots, nominal parsing,
multi-proposition composition, retained candidate/refinement/reconstruction algorithms and
scientific readouts. No semantic accuracy, calibrated probability or full Scala workflow
parity follows from these engineering controls. [Contract](local-evidence.md).

**Role exchange, 2026-11-18.** Scala's `ContentScoring.sketchRules` in `contentscore.scala`
uses token overlap for both directions of a reversal. Python v1–v3 preserve that rule.
In v4, two distinct whole labels must exchange agent and patient on a common predicate.
The graph gate records both directions and distinguishes missing roles. The installed
`chart_role_alignment.py` control connects chart construction, sparse retrieval, local
pricing and decoding. Identical reflexive roles and a shared surname reproduce the old
false positive. Full chart pairs retain their proposition comparison.
[Recipe and replay](chart-alignment.md#role-exchange-gate)

## P4 explicit reconstruction (2026-11-17)

Reference: `align/reconstruction.scala` (`Grouping`, `FillRequest`, `DecisionPolicy`, `decide`),
`matrix.scala` anchor/state maxima, `source.scala` leaf semantics, `MappingPipeline` and
`ReconstructionPolicySuite`. Python `reconstruction.py` exposes checked supplied-weight decoding
and a complete account-inference wrapper, verifiers, CLI and an extended account example.
Mote: `bd-01M7M8507GW8DF5H62F27A4JHR`.

Preserve hierarchy-derived membership; disjoint ranked roots; unconstrained, nondecreasing and
penalized-backward policies; distinct raw/selected maxima; explicit input-bound fill;
noncandidate zero mass; immutable evidence and diagnostics. Historical transition scaling is
expressible through the existing explicit evidence weights, without a parallel profile model.
Python improvements: memoized ancestry, accurately summed mass and wide score intermediates,
strict object/JSON admission and complete input-bound recomputation. No automatic reference or
fidelity promotion. [Contract](reconstruction.md). Refinement, complete evidence providers and
organization/scientific readouts remain owed; source review is not executed Scala parity.

## P4 conditional organization readout (2026-11-17)

Reference: `align/organizationreadout.scala`, `OrganizationReadoutSuite`, and `MappingPipeline`
organization/reference-organization consumers. Python `organization.py` provides source-bound
supplied numerical rows with explicitly declared independence or adjacent joints, coherent
product-space bounds and an account-inference joint-flow wrapper. Original input adjacency,
processing outcomes and external/unranked/incomparable distinctions remain present. Source
and recall ownership, actual joint marginals and all saved results are checked.
Mote: `bd-01M7M9T5WGNDFDBRDRD4SMY4FT`.

Deliberate improvements: exact streaming binary64 product aggregation before output conversion,
a global joint-total check in addition to per-marginal tolerance, and explicit availability
terminology instead of implying independently measured units. Faithful and distorted modes
collapse by target for this readout, while the original inference remains available. Coupled
bounds refuse. Native media part-order/source composition and the registered independent
measurement-eligibility pipeline remain owed. [Contract](organization.md); no scientific
accuracy or executed Scala runtime comparison is claimed.

## P2 checked context-holder resolution (2026-11-17)

Reference: `story/nodes.scala` (`ContextHolder`, `HolderGap`), `document/compiler.scala`
(`holderOf`), `document/placement.scala` (candidate versus identity distinction),
`ContextPlacementSuite`, `EntityIdentitySuite`, story validation and codec holder export.
Python `attribution.py` resolves recorded candidates through verified text identity and
provides complete context decisions and a checked event/state inspection consumer.
Mote: `bd-01M7MC4BJN40SX70B369FPT6QB`. [Contract and executable example](attribution.md).

Preserve distinct no-candidate, unresolved-candidate and several-candidates outcomes;
deduplicate by resolved identity, not mention count; an open candidate blocks naming even
beside a resolved one. Context placement and all account IDs remain unchanged. Python
adds explicit omitted/unattempted/failed/unsupported outcomes and input-bound recomputation.
No nearest speaker or source-to-recall identity inference is introduced. Old construction
recordings remain readable. Full context vocabulary, automatic candidate acquisition,
first-person/addressee identity rules, playback and assessment consumption remain owed.

## P2 holder-dependent identity (2026-11-17)

Reference: `document/coreference.scala` (`EntityIdentity.resolve`, passOne, holderClusterOf,
SpeechHolderRule), `EntityIdentitySuite` first-/second-person and holder-pronoun controls.
Python `held_identity.py` implements the second pass over unchanged verified attribution.
Explicitly singular first-person mentions join the holder class; plural speakers and addressees
remain open with holder candidates. All final classes retain their base-class mapping, and
all final references/candidates address the new classes. Event/state role inspection and the
extended construction example consume the result. Mote: `bd-01M7MD01FMK3AFJK1M78BRYZHN`.

Preserve two-pass (nonrecursive) derivation, original occurrence/context identities and every
upstream result. Deliberate correction: unknown number remains open rather than being treated
as singular. Ambiguous placements and cross-document holder identity refuse attachment.
[Contract](held-identity.md). Addressee/group inference, richer number acquisition and
third-person compatibility, full context vocabulary, playback and assessment remain owed.

## P2 full context vocabulary (2026-11-17)

Reference: `story/nodes.scala` ContextKind/heldBy and `document/compiler.scala` speechHolderOf
nearest held step, with the existing context placement and two-pass identity suites.
Python extends one `RichAccount` model to v5 with disjoint additional context records and an
explicit v2 recorded constructor. Mote: `bd-01M7ME0KMK58W71YTPKTD7FEGY`.

Desire, memory and imagination accept checked holder proposals; hypothetical and counterfactual
are holderless. Identity skips holderless ancestors but stops at unresolved held frames.
The existing Python refusal of ambiguous actual placements is retained, rather than Scala's
first-placement selection. Context IDs remain unchanged under explicit v4-to-v5 upgrade.
Pairing preserves every collection, selects v5 for any v5 input and keeps independent sides.
Public JSON/object boundaries enforce vocabulary versions. The pre-change v1 recording and
prompt replay unchanged; legacy Account/Context/proposal schemas are frozen.

The [example](../examples/context_workflow.py) constructs one source and two recalls, derives
holders/identity, admits details and runs local alignment with non-root diagnostics. Every new
kind has a producer and inspection consumer. Combined rich JSON Schemas broaden; cross-field
version correlations remain runtime checks. [Contract](contexts.md). Playback, automatic form/
holder acquisition, attribution-aware assessment and other P2–P6 obligations remain owed.
Earlier gap lists above are historical slice boundaries; this entry closes their context-kind
gap only. No executed Scala runtime comparison or semantic accuracy is claimed.

## P2 supplied native playback construction (2026-11-17)

Reference: core `source.scala` MediaTime/MediaPoint identities and `support.scala` canonical
interval/point unions; `document/filmInput.scala` exact observation-envelope containment;
`story/model.scala` text/film support boundaries. Relevant Scala witnesses include
`D1bPointSupportSuite`, `D1aSupportSuite`, `D1aEnvelopeAdmissionSuite` and `TemporalSupportSuite`.
Mote: `bd-01M7MFZVEDNCEGYVD5MCDP92DT`.

Python extends the existing rich graph under v6. `playback_construction.py` admits supplied
observations without text documents; `playback_workflow.py` records/replays through the existing
engine; `situation_table` and `situation_playback` consume actual native evidence. Preserve full
edition/stream/clock identity, discontinuous unions, explicit points, context isolation,
role-support containment, independent account pairing and complete processing outcomes.
Exact rational readouts distinguish interval exposure from point observations. Historical
wire schemas remain in an adapter; text-only consumers refuse native accounts explicitly.

The [example](../examples/playback_workflow.py) reuses one native source across two recorded
text recalls. [Contract and limits](playback.md). Media-aware identity/assessment, clock maps,
composition, shots/tracks and acquisition remain owed. Supplied abstract controls do not
establish audiovisual accuracy, executed Scala parity or completion of P2–P6.

## P2 row-qualified cross-unit construction links (2026-11-17)

Scala reference: `document/compiler.scala` `CausalAttempt`, `TemporalAttempt`,
`NarrativeCandidateAddress` and missing-upstream materialization. Endpoints address actual
proposed occurrences, not matching labels. Pair evidence can come from either endpoint's
observation; unsupported upstream situations do not create default edges. The deterministic
provider's adjacent-root temporal proposal is `Unclear`, not inferred strict chronology.
Relevant tests: `CompilerSuite` missing/accepted causal and temporal candidates, and
`TrajectoryCompilerSuite` endpoint/observation restrictions.

Python `construction_links.py` translates verified row/key references into existing rich
relation admission, preserving occurrence IDs, exact evidence and complete construction
receipts. An installed [example](../examples/connected_construction.py) reuses one source across
two recalls and feeds relation inspection, source projection and account inference.
Mote: `bd-01M7MJS40DZ972EAYPGBQZYT0G`. [Contract](construction-links.md).

This closes the local-reference construction seam for the four existing Python relation kinds.
It does not claim Scala's complete candidate/gap taxonomy or relation algebra: canonical Allen
relations, deeper shared temporal scopes, causal epistemic/cross-context semantics, generic
entity relations, primary hierarchy, native links and grouping remain owed. Generic part_of
never becomes primary containment. No new Scala execution or semantic accuracy is claimed.

## Primary narrative hierarchy and computational grouping

Bead `bd-01M7MMADTJKM1AJ0C6A7MMGK7Y`: [primary hierarchy](hierarchy.md) constructs nested
source/recall groups from explicit account-bound membership. New segments derive exact text/
native support unions and stable member-based identity; original account occurrences stay
unchanged. Checked queries and v2 source projection/local evidence consume the same hierarchy.

Scala references: `story/hierarchy.scala` primary parents/roots/ancestors/descendants/situations;
`story/relations.scala` primary containment separate from generic relations; `StoryValidator`
hierarchy section and `ValidatorSuite` root, empty-segment, reachability, cycle, level and
single-parent cases. Python derives levels and improves text containment from a hull check to
exact-union containment. Existing unit-parent assertions remain binding. Partial forests retain
roots/unrooted anchors and a reason; structural completeness never certifies upstream extraction.

Acceptance witnesses: independent expected tree/query results, native gaps/points/foreign axes,
occurrence/label stability, incomplete and invalid forests, saved artifact forgery refusal,
generated segment nomination/scoring and independently calculated hierarchy transition weights.
Preserve v1 projection replay; qualify installed API/CLI through one source and two recalls.
Historical boundary beliefs, segment summaries, remaining credence semantics, native numerical consumers
and full relation vocabulary remain owed; none is excluded by this slice.

## P2/P4 retained story-world chronology

Scala references: `story/relations.scala` retains the directional Allen vocabulary and canonical
converse rules; `story/validate.scala` checks exact context scopes, equalities and strict interval
constraints; `story/alignment.scala` consumes explicit before/meets as WorldTime edges.
`core/claim.scala` supplies all six epistemic statuses. These are source-inspected references,
not an executed Scala parity comparison.

Python path: `chronology.py` supplies canonical attributed claims and sparse interval consistency;
`chronology_workflow.py` supplies input-bound admission, exact-context tables, conditional pair
queries and independent-input verification. V7 extends the existing rich account; v4-v6 serialization
and the legacy four-kind relation recipe remain unchanged. V3 source projection feeds explicit
narrated before/meets into the existing account-derived inference path.

Independent evidence: `tests/test_chronology.py` classifies all triples of proper intervals on
six ordered endpoints and compares all 13³ atomic relation combinations against actual account
admission. It also distinguishes equality contradictions, cross-world leakage, cited versus
uncited structural premises, missing proof, and dependency-sensitive status filtering.
`tests/test_temporal_version.py` checks upgrade/pairing preservation and the captured v6 schema
digest without relying on ignored local files. `examples/chronology_workflow.py` reuses one source
across two recalls and includes native construction/query. Installed and mutation commands live
in `evidence/temporal-installed.py` and `evidence/temporal-mutations.py`.

Deliberate corrections: structural status requires actual entailment from cited exact-context
temporal premises; equivalent new during/contains assertions are semantic duplicates. Filtering
a temporal premise excludes dependent conclusions transitively rather than upgrading their
epistemic strength. Linguistic/world-knowledge judgments remain attributed declarations.

Remaining: richer causal/referential/entity relations, calibrated credence, automatic temporal
proposal generation, remaining measured clock maps, imported trajectory views and native numerical
mapping/assessment. Native tables/queries are real consumers, but do not establish those later
capabilities. [Contract](chronology.md).

## P3 context-aware conditional fidelity

The existing Scala `align/claimassessment.scala` separates unresolved context from support and
contradiction, but checks attributed ownership rather than semantic entailment. The Python
holder/identity path previously stopped at inspection. The contextual fidelity profile connects
those checked outputs to the existing pending-slot update and recorded execution path. It is
a deliberate integration improvement, not a claim of an already connected Scala equivalent.

Python entry points remain `prepare_fidelity`, `fidelity_prompt`, `resolve_fidelity`, import/replay
and verification. `ContextEvidence` opts into v2; the v1 schemas/prompt/result/recordings remain
unchanged. V2 recomputes exact identity and holder recordings, renders hypothesis-contained source
situations and explicitly linked recall situations with their contextual evidence, then validates
per-question dependency accounting. Named holders do not automatically resolve plural,
unknown-number or addressee identity. Unresolved or withheld required dependencies cannot support
a substantive grade; declared context-independent judgments remain possible and attributed.

`tests/test_context_fidelity.py` supplies independent positive/refusal controls for missing
placement, expanded recall evidence, unrelated/private data withholding, unresolved holders and
mentions, withheld referent members, foreign accounting and preservation of protected bindings.
`examples/context_fidelity_workflow.py` runs real construction/detail/mapping/recording producers
for one unchanged source and two recalls, saving all three fidelity outcomes and analysis views.
The installed and mutation scripts are under `evidence/context-fidelity-*.py`.

Retained limits: text-only evidence; hypothesis-owned grade citations; attributed semantic
dependence and grades, not certified truth; no cross-document identity bridge, generic neighboring
recall profile, native assessment or reassessment-history operation. [Contract](context-fidelity.md).

## P3 native-source/text-recall assessment and coverage

Scala reference: `core/support.scala` (`PlaybackSupport`, `PrimaryProjection`) retains exact
interval/point unions and explicit axes. `align/claimassessment.scala` retains separate
availability, support/counterevidence and unresolved comparison outcomes. This slice connects
native supports to the Python conditional-grade path; it does not claim an executed Scala
native grading equivalent or change the fixed-question claim-assessment profile.

Python path: explicit `upgrade_assessment_account` to v8, native request/result profiles through
`prepare_mapping`/`resolve_mapping` and `prepare_fidelity`/`resolve_fidelity`, existing import/replay,
and `analysis.project`. `native_assessment.py` renders source-only symbolic observations and
checks situation citations. Every media origin participates in modality checks and recipe
binding. Native recall remains refused even when a selected unit is textual. Source row
coverage now consumes lawful native grades; duration coverage is a separate computation.

The same graph/binding implementation supports both modalities. V8 permits playback assessment
evidence; v6/v7 reject it on copied objects and raw wire input. Frozen v7 schema remains available;
current mixed rich-envelope schemas additionally declare v8. Existing text prompt/reply/data
behavior remains compatible. The exact reply retains source-situation citations while stored
assessments preserve canonical support unions, including explicit points.

Evidence paths: `tests/test_native_assessment.py`, `tests/test_native_assessment_version.py`,
`examples/native_assessment_workflow.py`, and `evidence/native-assessment-{installed,mutations}.py`.
The example extends playback construction and independently admits recall details before pairing;
one unchanged source feeds two recalls and actual mapping/fidelity/three-view consumers.
Tests distinguish a situation gap from a target gap, wrong sources, point-to-duration invention,
shared joint-target support, protected completed slots and hidden recall media. No raw
participant material or provider call is involved.

Remaining: native recall details; native holder/identity-dependent assessment; native numerical
inference; actual perception/acquisition; complete semantic, feature, study and inspection
coverage. Supplied observations and scripted grades establish engineering contracts, not
scientific truth or audiovisual accuracy. [Contract](native-assessment.md).

## Recorded surface semantic evidence (P3/P4)

- **Scala reference:** `embed-core/.../identity.scala` (spaces and GeometryPair), `vector.scala`
  (validated values, raw cosine), `cache.scala` and `receipt.scala` (observed cache/material
  identity); `align/.../embeddingmetric.scala` (explicit half-cosine), `surfaceembedding.scala`
  (endpoint pairing/outcomes), and generic semantic candidate/cost consumers in `candidates.scala`
  and `cost.scala`. Strict production ONNX profiles are a separate retained capability.
- **Python entry points:** `prepare_semantic`, `semantic_prompt`, `resolve_semantic`,
  `import_semantic`, `replay_semantic`, `verify_semantic`; `embedding.py` contains space, pair,
  vector and cache contracts. [Contract](semantic.md); [connected example](../examples/semantic_inference.py).
- **Actual consumer:** bounded semantic nominations supplement lexical nominations and produce
  `LocalEvidenceSpec` semantic cells; unchanged `infer_accounts` applies gates/costs and the
  sequence kernel. Source and recall occurrence identity and explicit target universes survive.
- **Intentional improvements:** scale-safe cosine for huge/subnormal coordinates; stable L2
  cache validation; one indexed cache pass instead of repeated per-item validation/scanning;
  explicit per-unit comparison budget, cutoff and undefined-distance diagnostics. These are
  versioned recorded-surface semantics, not a claim of complete Scala strict-profile parity.
- **Evidence:** independent equal/orthogonal/opposite vector expectations, extreme-scale and
  cache-roundtrip controls, explicit-universe-before-budget checks, source immutability,
  malformed/missing/ineligible/failed outcomes, gate preservation and recorded replay. The
  qualification receipt is [semantic.json](../evidence/semantic.json).
- **Still owed:** real provider/model execution, ONNX and the remaining semantic
  profiles, privacy/HMAC cache policy, complete upstream material/truncation contracts, broader
  scalable retrieval, native numerical consumers and scientific evaluation. This slice is
  recorded text-surface integration, not full embedding-module parity.

## Connected saved construction-to-analysis replay (P2/P3/P5)

- **Behavior retained:** independent source/recall construction, explicit pairing, recorded detail
  inventories, reference mapping, hypothesis-conditional/contextual/native fidelity and three
  analysis views. Existing domain functions remain the semantic implementation; this slice
  replaces repeated example orchestration, not a Scala algorithm or graph representation.
- **Python entry points:** `AnalysisPlan`, `replay_analysis`, `replay_analysis_file`,
  `verify_analysis`; CLI `replay-analysis` / `verify-analysis`. [Contract](analysis-workflow.md).
- **New checked relation:** each stage's full request account equals the preceding result before
  any recording read. Equal provider prompts do not establish occurrence/snapshot identity.
  Context evidence is never silently rebound. Actual file/import hashes and typed receipts remain
  inspectable. Explicit pre-pair details support the native-source/text-recall path.
- **Consumer/evidence:** [connected example](../examples/analysis_workflow.py) extends existing
  contextual, native and nine-case correspondence examples. One source is reused across two
  recalls in each branch, with pending gaps and completed grades preserved. Independent refusal
  cases cover stale/reordered stages, foreign recordings, pins, missing input and export grants.
  [Qualification](../evidence/analysis-workflow.json).
- **Still owed:** study-specific intake, interrupted-import recovery, live providers, remaining
  graph/algorithm families and Atlas interaction. The manifest consumes saved construction
  requests/replies; it does not claim automatic raw observation production or scientific accuracy.

## Raw-input-bound study preparation (P2/P5)

- **Reference behaviors:** the existing Python `recall_intake.py` preserves the retained Scala
  text canonicalization/segmentation distinction. `SherlockAnnotations.scala` and
  `SherlockSourceAtlas.scala` establish source row identity, native part-qualified support and
  presentation order; `RecallDisclosure.scala` and `AgentMappingRecord.scala` establish the
  separate word-CSV receipt and segmentation path. The new generic annotation profile is an
  integration boundary, not yet those complete study-specific parsers.
- **Python entry points:** `prepare_source_utf8`, `prepare_construction`,
  `compile_prepared_construction`, `import_prepared_construction`,
  `replay_prepared_construction`, `verify_prepared_construction` and their CLI commands.
  [Contract](prepared-construction.md), [connected example](../examples/prepared_workflow.py).
- **Retained distinctions:** exact raw bytes versus canonical document; original recall
  occurrence spans versus separator coverage; declared part/row order versus native clock
  values; unknown duration versus explicit point; source annotation metadata versus admitted
  graph claims. Raw source JSON order remains inspectable while declared order determines text.
- **Deliberate design:** derive the existing rich request from checked intake. Keep its result
  untouched, then bind the prepared input and inner result in the downstream account recipe.
  Analysis-plan/v2 explicitly consumes that account. Same canonical content does not authorize
  recording reuse across different raw inputs. Rich v1/v2 replay remains available unchanged.
- **Consumer/evidence:** one independently built source feeds two raw-distinct/canonically equal
  recalls through actual detail, mapping, conditional fidelity and view production. One grade
  is admitted; a mismatched citation is refused and leaves grading pending. Receipt recomputation,
  UTF-16 supports, part order, clock bounds and legacy recording refusal have executable controls.
  [Qualification](../evidence/prepared-construction.json).
- **Still owed:** actual Sherlock annotation TSV and word-timestamp CSV adapters (including all
  timing columns and lineage), FilmFestival/Friends, native timing-driven analysis from these
  annotation sidecars, interrupted-import recovery, and the remaining P2–P6 families. Keeping
  timing in a receipt is not proof of a timing-analysis consumer or complete corpus parity.


## Retained Sherlock TSV and word-timestamp CSV intake (P2/P5)

Source `43c2f7e13`, corrected by `ac9926c26`, consumes the actual retained file schemas
through `prepare_sherlock_source`, `prepare_sherlock_recall` and prepared-construction/v2.
The producer uses `SherlockAnnotations`, `TimebaseRepair`, `RecallDisclosure` and
`RecallTimingIntake` as behavior references. Original bytes, repair/lineage declarations,
part order, scenes, point/extent loci, lexical occurrences and selected missing/exact onsets
survive into receipts. Prepared construction binds the full intake, then existing saved
analysis consumes detail admission, reference mapping, conditional fidelity and views.
One source is reused unchanged across two canonically equal, raw-distinct recall inputs.

Python intentionally supports exact rational onsets outside Scala's 64-bit range, within
the retained lexical length/exponent bounds. No origin, recording identity, duration or
scanner equivalence is guessed. Source annotation text remains text evidence; its metadata
does not certify observed audiovisual content. Default export permission remains denied.

[Contract](sherlock-intake.md) and [evidence](../evidence/sherlock-intake.json) retain installed
commands, 1,029 passing tests on the isolated corrected commit, 17 installed CLI comparisons,
three schema comparisons and independent review. Four separately compiling guard removals
each fail one named assertion with two controls passing. Review corrected actual-row boundary,
scan-break continuity and mandatory provenance checks that an initial passing suite missed.

Still owed: native composed-axis/evidence consumers, general recording/clock/scanner links,
measured-time analysis, other study adapters, interrupted-import recovery and the full P2–P6
exits. This is synthetic contract qualification, not extraction accuracy or scientific proof.


## Exact-input offline import recovery (P5)

Source `ed99b50fd` extends the existing recording executor and all ten offline importer
functions/CLI commands with explicit recovery. Durable import intent binds actual profile,
ordered prompts, raw supplied replies and origin/manifest before profile or reply writes.
Complete recordings and partial recordings both revalidate before filling missing artifacts;
completed bytes remain untouched. Prepared construction, details, mapping and fidelity rejoin
the saved analysis with byte-identical results. Multi-chunk time studies use the same mechanism.

This recovers known local imports; it does not retry an uncertain remote dispatch. Legacy
recordings remain readable but cannot acquire invented intent. Existing importer permission
behavior is preserved, including source/extraction/time-study local import semantics. POSIX
advisory locks release on termination; do not mix with live old-version PID-file writers.

[Contract](import-recovery.md) and [evidence](../evidence/import-recovery.json) retain the
1,056-test full run, subsequent 64-test check after a journal-type correction, 12 installed
CLI checks, 10 independent probes and cold review. Process-kill controls interrupt actual
atomic writes. Two compiling guard removals each fail four independent assertions while
six controls pass. The installed analysis hashes equal those qualified before recovery.

This closes the interrupted offline-import gap noted above for new intent-bearing imports.
Remote execution/retry qualification, native composition and clock linkage, remaining studies
and computational families, and full P2–P6 closure remain owed. No Windows, network-filesystem,
power-loss or scientific-validation claim follows from these local checks.

## Exact playback composition and Sherlock exposure (P4/P5)

Source `21a8d5f2e` adds a separate content-addressed playback composition, preserving physical
media identity and distinguishing repeated occurrences. Ordered selected native intervals map
onto an exact rational common clock. Forward support retains both axes; inverse support splits
at occurrence boundaries and refuses coordinates between native ticks. Join points belong to
the next half-open segment. Existing physical playback and composition share measurement code.

The retained Scala reference is `core/.../source.scala` (`CompositionSegment`,
`TrackComposition`) and its D1a/D1b support tests, plus
`corpus-intake/.../SherlockSourceAtlas.scala`. This is a bounded Python concatenation profile;
no Scala runtime comparison was executed for this slice. Python derives offsets and occurrence
identities rather than accepting caller assertions, and uses unbounded integers and exact
rational arithmetic rather than rounding to a fixed common clock.

`compose_sherlock_source` consumes the actual checked raw TSV and repair receipt, concatenates
full media extents in declared part order, and retains native/composed anchors for every row
and scene. `project_sherlock_composition` measures selected unions with explicit points;
overlapping row/scene selections do not double count. Saved result verification recomputes
from the actual intake and selection. The API and three CLI commands preserve the explicit
export grant. The synthetic control has 42.4 seconds of media, 42 seconds of annotation
support and a 0.4-second gap; a point has zero duration.

See [contract](composition.md), [executable example](../examples/composed_playback.py) and
[qualification evidence](../evidence/composition.json): 1,079 full-suite tests passed, seven
installed CLI success/refusal checks agreed with the API, and four schemas matched. Independent
review checked 92 points and 153 interval pairs; two compiling guard removals each failed their
named assertion while two controls passed. Full P2–P6 parity remains open,
including general clock maps, edit plans with target gaps, nested composition, cross-edition
correspondence, composed evidence admitted directly into accounts, recording/scanner links
and measured recall-time consumers. No actual media availability or scientific accuracy claim
follows from declared-coordinate checks.

## Lexical windows, caption evidence and Friends intake

At source `c2f5c9363`, the [worked examples](feature-workflow.md) exercise three
computational paths and a local artifact inspector. The retained behaviors and limits are:

| Scala reference | Python entry point | Checked distinction |
|---|---|---|
| Feature measures, `MeasureSuite` and `WindowSuite` | `feature_windows` | Repeated occurrences retain their own UTF-16 spans and observed ticks. A measured zero contributes to the mean. A missing score contributes only to the missing count. |
| Caption scoring and sparse alignment | `run_alignment_method` | Changing only supplied caption evidence can change the decoded path with the same retrieved candidates. The decoder requires one recall document and orders units by transcript position. Physical caption localization remains open. |
| `FriendsIntake.scala` | `prepare_friends_study` | Both storyboard scales and clocks survive replay. Tied presentation-time matches retain all candidates. Whole-recall duration supplies no within-recall clock. The input is decoded rows. Workbook parsing and scoring-code interpretation remain open. |

Local qualification used synthetic inputs. All 1,107 Python tests passed in 44.82 seconds.
Ruff and mypy passed. The installed wheel's 73 Python modules matched the reviewed source.
Five CLI outputs matched the Python examples byte for byte (two feature tables, one caption
alignment, one Friends preparation and its saved analysis). The CLI also refused denied
export before writing a preparation. The production React build passed, and the inspector's
TypeScript reader loaded four installed artifacts. Browser interaction and a matched Scala
runtime comparison remain untested in this slice.

### Native caption correspondence and lexical measurement

Sherlock analyses now resolve native caption declarations against the actual prepared
source rows. Each observation retains its physical stream and interval. The resulting row
ID comes from the construction receipt. Caption and lexical costs still enter the existing
sparse decoder. The v2 output binds the ordered input and records every target assignment,
including captions whose rows were outside a recall unit's retrieval budget.

Removing the physical-source key from the join in an isolated Python copy failed both the
wrong-part case and the two-part equal-tick case. The seven other coordinate cases passed.
A local routing check matched 10,000 reversed captions against 10,000 rows on two axes in
0.019 seconds with 2,530,220 bytes peak Python allocations traced during the join. This
timing covers coordinate matching only. Installed CLI replay reproduced the API result and
refused a one-tick-short input before writing output. The existing target-keyed alignment
and both v1 feature-window artifacts reproduced their prior bytes.

At `2ffacbd99`, all nine [coordinate cases](../evidence/caption-parity/README.md)
agreed with the production Scala caption session. Both implementations also consumed
one [lexical fixture](../evidence/lexical-parity/README.md) and agreed on six token
forms and their 18 length, frequency and lexicon outcomes. The JVM probes ran on
reference `3171f5b07`. The Python suite passed 1,120 tests in 40.12 seconds. Ruff,
mypy and independent review passed. Media acquisition, cross-edition correspondence,
general feature tracks and relation-aware refinement remain on the roadmap.

## Directed relation refinement in account inference

[Run the account example](refinement.md) or call `infer_refined_accounts`. The base
local evidence, admitted recall claims, reasons for exclusions, final costs, posterior,
adjacent flow and best path can all be inspected from the same saved result.
Scala's references are `GraphHsmm` and `RelationPreservation` in `align/hsmm.scala`
and the positive-edge traversal in `align/source.scala`.
The Python kernel queries one candidate anchor at a time to bound traversal memory.

On the [Scala/JVM reference fixture](../evidence/refinement/README.md), both implementations
returned world-time agreement of 2/3, causal agreement of 4/15, and the same six corrected
costs. A two-unit test independently enumerates all 49 paths, including external alternatives.
Accumulating adjustments across passes in a temporary copy broke all 49 path probabilities
while both control tests passed. The Python diagnostic also conditions each endpoint
individually so that small positive source masses survive a product that would underflow.

A local installed-wheel run used a 48-situation source chain and 24 recall units, each
with two nominated source candidates. At weight 2, two refinement passes evaluated 23
causal claims. The tractable input had 96 projected nodes, 545 layer edges, 168 admitted
states across rows and 1,127 adjacent transitions. One full API call took 0.68 seconds
with 5.56 MiB peak Python allocations under tracemalloc, excluding fixture construction.
This measures the declared workload on one machine.

Installed API and CLI artifacts matched byte for byte. The CLI exported the original
base request, and replay verification rejected an edited policy. At commit `14de29ca8`
all 1,134 Python tests passed in 65.95 seconds. Ruff, mypy and independent code review
passed.

### Organization and reconstruction consume refined inference

At `5dcff403d` both account commands accept the original or refined inference spec.
Reconstruction consumes the final unit marginals. Organization consumes final adjacent
flow and collapses fidelity modes to destinations. The v2 outputs embed all original
evidence, the refinement policy and the final model. Supplied inference is verified by
recomputation before either readout. The installed wheel reproduced the API output bytes
both with and without the saved inference. The ten baseline example artifacts reproduced
their pre-change bytes. [Example and CLI commands](refinement.md#read-the-refined-alignment)

With a stay weight of 3, the coupled synthetic example gave a forward probability of
0.0244114. Replacing the adjacent joint with marginal products in a temporary copy
produced 0.159051. The forward-probability assertion failed and its two siblings passed.
The full Python suite passed 1,137 tests, and lint and type checking passed. Independent
review of the implementation commit also checked cross-family substitution, changed
accounts, and agreement with the baseline at zero passes.

The next timing gap identified at this checkpoint was exposure per recall unit in a declared recording window.
Scala's `TemporalExposure.checked` and `TemporalProjection.exposure` bind a mapping
to the timing inventory and clock. `TemporalQuerySuite` distinguishes uncovered time,
within-unit overlap, between-unit sharing, onset-only events and failed processing.
Python's `timed_recall` and interval allocator already serve detail-level queries.
The workflow below now connects the replayed mapping to unit exposure.

### Recording-window exposure from a replayed mapping

The [exposure workflow](recall-clock.md#time-attributed-to-each-recall-unit) at
`faefb60b3` joins the prepared Sherlock lexical inventory to constructed recall units
and the decisions for a named mapping interpretation. The result retains unmatched
words, measured time without complete mapping, uncovered time and onset-only events.
The clock and interval provenance identify the physical recording. Exposure arithmetic
uses exact ticks and rational shares. An endpoint sweep counts a unit once however many
of its words overlap, and credits time at unit exits.

The [executed Scala/JVM oracle](../evidence/recall-exposure/README.md) covers six cases
in `TemporalQuerySuite` at `cdb432cf9`. Python reproduced unit durations, onset events,
missing counts, uncovered time and overlap refusal. The Scala suite passed all 26 tests.
The Python stage adapter retains individual detail decisions, including failed and
unrequested work. In the two-unit workflow the measurements were 19/8 and 9/8 seconds,
including the second unit's failed mapping, with 1/2 second uncovered. Dividing by the
number of active word intervals instead of distinct units failed the duration assertion
while both neighboring controls passed.

The installed CLI and API produced identical bytes. Replay verified the result, and the
earlier timed-recall example reproduced its original bytes. The Python suite passed
1,151 tests in 47.53 seconds. Ruff, mypy and independent implementation review passed. A local sweep over 30,000 disjoint
intervals in 10,000 units took 0.816 seconds and peaked at 18.26 MiB of traced Python
allocations, excluding input construction. It accounted for all 330,000 ticks.

The next numerical consumer is a conditional grid over source playback regions and bins.
Scala's `TemporalQuery`, `TemporalGrid` and `TemporalProjection` distinguish the source
measure, external mass, unavailable support and the optional recall exposure window.
The Python exposure result supplies the recall side of that calculation.

### Source-time grids from a replayed posterior

At `f2576c502`, [source-time-grid](recall-clock.md#which-film-regions-does-a-recall-unit-refer-to)
projects a baseline or refined model posterior onto bins in a Sherlock film part or its
complete ordered presentation. The grid conserves supplied mass across placed, unavailable,
support-only and external alternatives. Cropping preserves the outside quantity. A separate
optional exposure query supplies the measured recall duration by constructed unit ID.
Declaring an extracted situation as a descendant of a timed row withholds placement of the
parent if that situation lacks timing. Probabilities, bounds and durations remain inspectable.

The [JVM witness](../evidence/source-grid/README.md) at Scala revision `a311f9b50`
reproduced byte-for-byte in two executions. Python matched all 13 computable rows starting
from the same resolved components of Scala's normalized-score measure. These cases cover
disjoint intervals, explicit point mass, incompatible allocation, clipped occurrences as
already unresolved inputs, and an integer tick beyond binary64's exact range. The fourteenth
row records failed processing. The synthetic Python workflow independently exercises source
and recall construction, inference, coordinate selection, hierarchy, cropping and duration.
It does not establish Scala parity for those upstream operations.

The installed wheel reproduced the API grid bytes, verified the saved result and reproduced
the preceding wheel's exposure bytes. Dropping allocated outside mass in a temporary copy
failed the crop assertion while both containment controls passed. A local CPython 3.12
probe built an index of 100,000 disjoint bins in 0.79 s with 55.76 MiB peak traced
allocation after creating the input intervals. On that index 100 projections of 50 short
intervals and 50 points took 0.26 s with 0.18 MiB peak additional traced allocation.
The full Python suite passed 1,181 tests in 47.16 s. Ruff and strict mypy passed.
Independent review compared the sparse kernel with an exhaustive calculation on 1,000
deterministic randomized inputs. These controls concern computation on synthetic data.

The next connected producer is Scala's `LocalReference`: normalize measured local costs
over their declared population and preserve excluded or unmeasured rows. `MappingPipeline`
already feeds its supplied-destination measure to `TemporalProjection.compile`. A measure
conditional on source targets has a different denominator. Transport row budgets, native
account geometry, occurrence-specific cropping, and remaining P2–P6 work also stay open.

### Independent local reference scores and their film grid

At `2fd5c9a96`, [local-reference and its grid](recall-clock.md#where-does-local-evidence-place-a-recall-unit)
compute an independent per-unit distribution before sequence inference. Both consumers
use the same account content, gates and measured local prices. The score producer chooses
one complete level, completes ties, records missing and ineligible evidence, and checks
the candidate union budget. It keeps raw prices for all admitted states. An unavailable
unit retains its measured recall duration with an explicit reason for the absent grid.
Target-conditional comparisons require comparable measured semantic costs and assign a
single prior share per target. The temporal grid accepts the supplied-destination population.

The [proposition-reference workflow](local-evidence.md#proposition-local-reference) applies
the same pricing rules to each evidenced situation in a recall unit. Each claim can
refer to a different source event. The parent retains its identity, chart and utterance
boundary. The result supplies independent local scores. Within-utterance joint inference
and allocation of the parent's duration across its claims remain open.

The [Scala JVM oracle](../evidence/local-reference/README.md) at `ea146bbb7` ran twice
with identical output. Two independent synthetic accounts reproduced the seven-state
prices and weights for supplied destinations, including a polarity-distorted state.
The target-conditional case reproduced the 2/3 and 1/3 weights with external cost 100.
Three additional cases reproduced the Scala row refusals. The source and recall IDs,
table representation and full provider provenance differ between implementations. Python
uses the supported content sketch for equal-content comparisons, preserves occurrence
identity and rejects conflicting equal-content measurements.

In a two-unit control, the target sets, local prices and external alternatives matched.
The second unit had external weight 0.568671 from local scores and 0.999999807 from sequence
inference with a deliberately strong external transition. Permuting the input units
preserved their local distributions. A mutation assigning the full target share to each
of its equal-cost modes failed the split-share assertion while two controls passed.

The installed wheel reproduced API bytes for both score and grid commands, verified
both results and preserved the preceding wheel's posterior grid and exposure bytes.
The full Python suite passed 1,198 tests in 45.14 seconds. A subsequent regression test
confirmed that opposite-polarity members distinguish two same-text row segments. Independent
review also matched the previous producer's complete sequence-evidence outputs across 48
input variations. Ruff and strict mypy passed.
A local CPython 3.12 sparse-table probe processed 24 recall units against 240 targets
with five observations per unit in 0.101 s and 1.85 MiB peak traced allocation after input
construction. It priced the best three candidates per unit, 72 in total.

The next independent alignment method is Scala's `UnbalancedSinkhorn.solve` and its
account alignment adapter in `align/.../sinkhorn.scala`. Its row and column marginal
penalties, forbidden edges, and convergence status require their own checks. It has a
distinct mass budget. Source-time concentration, richer semantic representations and
the remaining P2–P6 capabilities also stay open.

### Unbalanced transport from accounts to source time

At `bc9494874`, [the transport workflow](transport.md) uses the shared account
projection and candidate retrieval. Each unit can send mass to any admissible member
of the nominated union. The baseline preserves observed, imputed and forbidden
comparisons and exposes achieved marginals alongside requested budgets. Its source-time
grid consumes those masses directly. Missing candidates and unfinished estimation remain
visible. [Scala source](../../align/src/main/scala/storymodel4s/align/sinkhorn.scala)

The [executable JVM witness](../evidence/transport/README.md) reproduced its output twice
and passed all 17 Scala Sinkhorn tests. The Python adapter matched all eight cells,
both marginals and the 27 iterations of the four-unit baseline. Reclassifying a forbidden
comparison as missing assigned 0.477594 to a cell with known zero mass. The named
regression failed and two controls passed. One intentional numerical correction keeps
a viable component when another is removed by a zero prior. A one-cell analytic
optimum checks it. Ill-conditioned inputs can exhaust the iteration budget or produce
an explicit precision error.

Independent review of the implementation commit compared 65 small mixed-support cases
against a 55-digit Decimal solver. Maximum relative cell discrepancy was 3.47e-9 at
solver tolerance 1e-10. The largest relative discrepancy across 477 converged one-cell
analytic cases was 9.09e-7 at default tolerance. On CPython 3.12, 5,000 diagonal edges
with zero distance on two 5,000-element axes took one iteration, 0.292 s and 4.77 MiB
of peak traced allocation. A shared cost across 2,000 by 2,000 cells took 66 iterations,
0.712 s and 1.20 MiB. These single-run measurements exclude construction of the input.
Partially overridden rows or columns can still take quadratic time per sweep.

The installed wheel reproduced both API artifacts through the CLI and verified both
from the original inputs. The preceding wheel's local scores, score grid, posterior grid
and exposure remained byte-identical on the same example. The full Python suite passed
1,232 tests in 47.45 s. Ruff and strict mypy passed. All comparisons used synthetic inputs.

The next temporal operation is concentration on a specified axis and measure. Scala
supports best fixed-width windows, shortest windows attaining a threshold and a
potentially disconnected set of grid bins. Its thresholds distinguish absolute amounts,
fractions of supplied mass and fractions of locatable allocated mass. Arbitrary-window
queries need the original interval and point supports. Bin totals alone lose that geometry.
[Scala implementation](../../align/src/main/scala/storymodel4s/align/temporalconcentration.scala)

### Source-time concentration across three account measures

At `f2c7735be`, [source concentration](concentration.md) answers three questions for one
recall unit. It finds the strongest fixed-width window, the shortest window attaining an
absolute or fractional target, and the fewest caller bins needed to reach that target.
The connected searches use original point and interval support across the axis, including
mass outside the displayed bins. Both threshold methods keep the distinction between
supplied mass and mass that can be allocated on this axis. Alternative weights, the
bounds of a selected window, unlocated and external mass, and the original transport fit
status remain available. Repeated questions can share a prepared account and tick index.

The [pinned JVM witness](../evidence/concentration/README.md) reproduced byte-identically
twice, and 25 Scala temporal query tests passed. The shared-case comparisons include
an axis spanning 40 ticks, two separated intervals, a point at 4, and two unavailable or
external alternatives. The best one-tick interval starts at 4. The shortest connected
window reaching 0.5 mass spans five ticks. Disconnected selection with unit bins picks
indexes 0, 1 and 4. A crop to the first two bins leaves 0.5 allocated mass outside.
The separate exhaustive Python oracle checked all window widths on 80 seeded small axes.

In the installed synthetic account workflow, the strongest window capturing half the
located mass is 12,500 ticks wide. Fixed, shortest and disconnected queries share one
prepared measure. The wheel reproduced the CLI result byte-for-byte and verified it
against both accounts. Five earlier artifacts retained their bytes, including transport
and both other source grids. A mutation allowing inaccessible cropped mass to satisfy
the target falsely returned a bin set. The refusal assertion failed and two controls
passed. The full Python suite passed 1,251 tests in 50.33 seconds. Ruff and strict mypy
passed. Cold review confirmed the window search and denominator handling. A subsequent
focused check records the Scala refusal precedence for zero absolute targets on
positive-mass support without an allocation. Signed origins and mixed supports have
kernel-level coverage. The public Sherlock example supplies one primitive per row.

A local CPython 3.12 run placed 300 intervals across ten billion ticks with an origin
of 2⁵⁴. Index construction took 0.0056 s, a fixed-width query 0.0068 s, and a
shortest-window query 0.2302 s with 0.16 MiB peak traced allocation after constructing
the input. On the synthetic installed-workflow inputs, preparing one transport row took
0.090 s and running all three questions against it took 0.0014 s. These are engineering
measurements for those inputs. Imported inspection records, multi-unit trajectories and
additional clock maps remain open.

### Proposition charts and their evidence

Commits `b996555b7` and `a7bae75d9` connect a checked proposition graph to source and recall accounts, event and scene pricing, and both inference paths. The synthetic example exports the role assignments and the exact text spans supporting a role-reversal decision. It preserves a whole-row citation when that is all the accepted account supplies. An entity reused in another occurrence keeps its identity while its local mention evidence can be empty. [Chart workflow](chart-alignment.md)

The executable Scala/JVM witness at `bb91417c6` supplies seven chart inputs, 14 comparisons, a role-reversed leaf and a three-member scene. Two independently started JVM runs emitted identical JSON. The Python tests consume the emitted values and check matched predicates, joint gate readings, distances, admissibility and source coverage. Removing the compatibility check from the minimum changed an excluded identical-looking event into a measured distance of zero. Removing original-document validation accepted a span that split a UTF-16 surrogate pair. Each mutation failed its named assertion with two controls passing. [JVM probe and receipt](../evidence/chart-pricing/README.md)

The integer assignment solver matched exhaustive solutions on 500 seeded matrices spanning 1–5 rows and columns. On CPython 3.12.11, 120 source states and 12 recall units yielded 36 nominated pairs. Across five local runs of the grounded workflow, building both chart inventories and the spec took a median 0.019 seconds. Producing the local prices took a median 0.042 seconds, with 2.57 MiB peak Python allocation traced in a separate pricing run. It supplies no comparison of development effort across languages.

The installed wheel reproduced account inference and the strict local reference byte-for-byte. Projection v2 preserved the 12 earlier local prices, terms and modes while adding inspectable element evidence. The wheel also replayed the earlier v1 projection artifacts. Five chart-free reference, grid and transport-related products reproduced their prior bytes on the original chart-pricing change. The full suite after grounding passed 1,285 tests. Ruff and strict mypy passed. Cold reviews of the two implementation commits found no blocking defect.

The offline parser intake below adds grounded chart proposals with typed provenance and alternatives. Confidence metadata and broader AMR interchange remain open. The graph content key is for strict local scoring. It refuses unresolved symmetry beyond 4,096 permutations. Broader chart identity and interchange remain separate capabilities.

### Recorded parser exchanges

Commits `0a4b0bc57` and `6b44e0c52` connect Scala parser request v1 and response v2 to independent Python accounts, checked charts and the alignment scorer. A supplied binding pins exact file bytes and maps each parser request to a document and occurrence. Model-input text and token coordinates must match the original account. An omitted word, including an internal gap, invalidates the request. Proposals, refusals, abstentions and competing readings survive replay. Separate runs can reuse request IDs because pool selection uses occurrence-bound observation IDs. [Runnable guide](parser-replay.md)

The Scala JVM emitted 1,555 request bytes and 1,785 response bytes for its existing two-sentence test fixture. The replies arrived in reverse order. Both implementations admitted the two charts in request order, with three and two concepts and three and one relations respectively. Changing the first proposal's provider node ID to an empty string excluded that proposal and preserved its sibling. Removing Python's marker-vector comparison allowed a chart to cite positions different from its own PENMAN markers. The named test failed and six controls passed. [JVM producer and fixture](../evidence/parser-replay/README.md)

The installed wheel regenerated the Python replay and inference files byte-for-byte. On an exact synthetic recall the two matching pairs had chart distance zero and both crossed pairs had distance 0.85. A cold review caught three semantic discrepancies. The corrected converter preserves held abstract rolesets, distinguishes a node-valued domain from a literal attribute, and licenses the entered place in `enter-01` as a patient. The reviewed table agreed with all 70 licensed starter-lexicon arguments. A 512-level nested graph decoded without changing the Python process recursion limit. The full Python suite passed 1,313 tests in 58.47 seconds. Ruff and strict mypy passed.

On CPython 3.12.11 a synthetic batch of 150 sentences and 450 tokens, returned in reverse, took a median 0.024 seconds across five runs of account-to-replay admission. A separate run peaked at 2.58 MiB of traced Python allocation. The measurement covers the explicit-marker replay path on small graphs. It supplies no live parser throughput or accuracy estimate.

Live parser transport remains on the phase plan. Injected lexicons and graph export are covered below.

### Structural graph distance in local pricing

The Python scorer now consumes grounded charts from the replay above. Its independent WL program uses sparse colour counts and directed incidence lists. Both normalized kernel components share the same histogram. The account scorer prepares an occurrence profile once per call when needed. On the two-sentence replay, exact copies had structural distance 0 and crossed pairs had distance 1. Eight chart-only example artifacts reproduced their earlier bytes. The installed wheel also reproduced and verified the v3 inference. [Runnable workflow and evidence rules](structural.md)

The pinned Scala/JVM witness supplies 14 distances, including role reversal, edge direction, unknown and literal targets, query-only colours, empty graphs and unequal multiplicities. For the latter, three equal vertices compared with two equal vertices and one distinct vertex give distance `1 - 8 / sqrt(12 * 8)` at depth zero. The raw wrapper returns 1 for two empty charts. Local pricing v3 records missing structural evidence for those charts, preserving a measurable maximum distance for nonempty disjoint pairs. [Probe and receipt](../evidence/structural/README.md)

On CPython 3.12.11, 12 synthetic recall units each nominated three of 120 source events. All 36 pairs were measured at depth two, with 48 profiles prepared across the two inventories. With a predicate and agent per event, pricing took a median 0.221 seconds across five runs. A separate run traced 3.91 MiB peak Python allocation. This measures the local scorer on those inputs. Persistent sensitive-data receipts and cross-call structural caches remain open.

At implementation commit `58b6f67d3`, the verification run passed 1,340 Python tests. The focused 27 structural and pricing tests also passed after checking the 14 transcribed reference values against the captured JVM output. Removing the contradiction guard made the scorer prepare a profile for a polarity conflict. The named regression failed and its two controls passed. Ruff and strict mypy passed.

Cold review of that commit passed 73 targeted tests and found no blocking defect. Strict table references may compute a profile before nomination to check content equivalence. Pair scoring still excludes a contradiction before measuring its distance. A mixed-scene regression gives the contradicted member raw distance 0.5 and the compatible member 1. The emitted scene distance is 1. The final suite including this case passed 1,341 tests in 130.47 seconds.

### Frame lexicons and executable argument checks

The AMR decoder, offline parser replay and chart alignment now accept an explicitly supplied lexicon. The Scala reference is `amr-interop/schema/Lexicon.scala`, together with `interop/ToChart.scala`. Python models a frame sense and its licensed arguments once. The same definitions support lookup by ID, lemma or alias, role normalization after canonicalizing inverse edges, and checks for unknown frames, missing required arguments, unlicensed arguments and repeated argument slots. The checker groups expressed arguments in one traversal. [Replay usage](parser-replay.md#replay-with-a-particular-frame-lexicon)

The pinned JVM export contains 63 starter frames and 149 arguments. All 70 previously normalized frame/argument pairs retained their exact role. Python replayed the JVM's six role outcomes and four schema findings. Identical version labels with different definitions have different receipts, including when only a gloss changes. Removing the lexicon digest from the observation receipt caused that regression to fail, with two controls passing. [Executable JVM evidence](../evidence/frame-lexicon/README.md)

The installed wheel verified the stored parser result and the downstream structural alignment. Its starter flagged the unlisted frame `sleep-01` in the second proposal while retaining that proposal and its evidence. All eight historical v1 example files reproduced their prior bytes. The bundled inventory is Scala's starter. A complete PropBank release and role-level credence interchange remain open.

Cold review identified a custom-tag collision. Python’s Unicode trimming interpreted a tag containing nonbreaking spaces as Agent. The corrected parser preserves those characters and reproduces Scala’s custom role. Restoring the broad trim failed its regression with two controls passing. In installed replay, changing only the recall-side `want-01 ARG0` tag from agent to patient moved its structural distance from 0 to 0.46497. The historical chart distance and the other exact match stayed at zero.

The corrected implementation at `a29aa0d1b` passed the independent review and all 1,349 Python tests. Ruff and strict mypy passed. Two JVM runs emitted the same custom-tag result, and the final wheel reproduced the v1 and v2 workflow artifacts byte for byte. Finding categories and severities agree on the checked examples. Python orders findings by node ID for deterministic output.

### Checked chart export to PENMAN

A checked proposition chart can now be exported under its frame lexicon. The output records a bijection from original concept IDs to PENMAN variables. Strict mode reads the text back and checks concepts, focus, polarity, directed relations and embedded propositions. The account-bound command keeps the original observation, its spans and producer receipt alongside the graph. [Installed workflow](parser-replay.md#export-a-chart-to-penman)

The pinned Scala JVM round-tripped a shared actor, inverse location, extension role, and nested speech and desire. On a second chart, Scala strict export accepted two deliberately unnormalized arguments of `hit-01`. Reimport silently assigned both roles. Python refuses this change by default. Explicit lossy export records both the removed relations and their replacements in original chart coordinates. Plain PENMAN carries no occurrence evidence. Live parser transport and additional marker dialects remain open. [Probe and JVM output](../evidence/amr-export/README.md)

At `0802afe0d`, the installed wheel verified both sides of the recorded two-proposal workflow. All four exports preserved their observation and compared equal on graph readback. Eight earlier parser/alignment artifacts matched byte for byte. The full Python suite passed 1,368 tests in 50.00 seconds. Ruff and strict mypy passed. Cold review passed 68 targeted tests and exercised inverse-only self-edges and forward references. Removing the comparison of embedded propositions failed the named strict-export regression, with both controls passing.

On CPython 3.12.11, a synthetic chart with 501 nodes and 1,000 directed edges took a median 0.0358 seconds for strict export across five calls. A separate call peaked at 5.56 MiB of traced Python allocation. The graph had 500 direct children of the root and a ring joining those children. This measures the local export/readback operation. The reader accepts nesting through 512 levels.

### P4 calibration and evaluation across stories

The Python API preserves the temperature grid, default Platt fit and custom optimizer settings, Brier score, summed clipped NLL, and both ECE binning modes in Scala’s `align/calibration.scala`. Its story-held-out workflow recomputes account-derived state scores and keeps each fitted binary prediction, label and original posterior together. Each fold identifies the stories and observation count used for fitting. Baseline and fitted summaries count the same evaluable judgments. [Runnable study](calibration.md)

On the 200 distinct-score Scala observations, both implementations produced the same four-decimal parameter names, test predictions and diagnostics within the recorded numerical tolerances. On four identical scores of 0.5, Scala’s equal-mass error changed from 0.5 to 0 when two positive and two negative labels were reordered. Python reports 0 for both. A population without labels produces count zero and unavailable diagnostics. These cases test implementation behavior. Empirical calibration of a story model still requires independently labelled held-out data. [Pinned JVM evidence](../evidence/calibration/RERUN.md)

A second JVM witness trained on scores 0.5 and 0.5 with opposite labels. Every tested temperature has the same likelihood. Scala picked the first temperature, 0.0550, and predicted 0.9999999999885694 for a new score of 0.8. Python selects the nearest minimizer to the identity in log-temperature units. Here it retains 0.8. Restoring Scala’s tie selection failed the flat-likelihood regression while the informative JVM comparison and analytic metric controls passed.

The installed package evaluated and verified both temperature and Platt studies. For the synthetic two-story temperature study, each fold trained on four state judgments from the other story. Pooled Brier scores across eight predictions were 0.128181 before fitting and 0.124633 after fitting. These values are a reproducible example. On CPython 3.12.11, 16 synthetic stories, 32 recall units and 64 judged states took a median 0.0816 seconds across five end-to-end temperature runs. A separate run traced 1.59 MiB peak Python allocation.

The full suite passed 1,386 tests in 53.03 seconds. The final JVM-bound regression also passed after the new probe output was captured. Ruff and strict mypy passed. The independent reviewer passed the corrected implementation at `4997c2965` with all 18 targeted tests and confirmed the flat-likelihood mutation failed only its intended regression among the three probes.

### P5 interview turns, probes and participant recall

The transcript, protocol and selected participant now produce an account consumed by ordinary recall alignment. The Python reader reuses the recall clause splitter and distinguishes the current protocol phase, most recently delivered probe and explicitly answered probe. It reports admitted and excluded utterances in original canonical UTF-16 coordinates. It keeps partial timing coverage and sums the union of observed turn intervals. [Installed workflow](interview.md)

The pinned Scala/JVM preserved participant turns before and after a general probe on ordinary punctuation. Its transcript-based segmenter also accepted an uncovered word lying between two spans of the same turn, accepted a trailing uncovered word, and dropped an entire clause when its two ends belonged to different speakers. On these four inputs the Python transcript policy matched the ordinary and crossed-turn cases and refused both falsely credited clauses. Its default turn policy recovered the supported participant fragments. Traditional scoring from supplied episode placements is covered below. [Probe and results](../evidence/interview-turns/README.md)

At `3f0d56c09`, the installed example reproduced the complete intake and participant account byte for byte and verified downstream alignment of both participant responses. The full Python suite passed 1,401 tests in 50.35 seconds. Ruff and strict mypy passed. Reinstating first-speaker attribution failed the named unsupported-interior-word test while two controls passed. Independent review checked 300 synthetic protocols under both policies and compared the existing recall result against the parent commit on 100 generated texts.

On CPython 3.12.11, 1,200 alternating synthetic turns produced 600 participant units and 600 excluded utterances. Preparation took a median 0.0348 seconds over five runs. A separate run traced 5.05 MiB peak Python allocation.

### P5 traditional interview scoring from supplied placements

Python projects admitted participant details to the nine traditional categories and retains count coverage, unresolved and policy-excluded mass alongside each phase and pooled ratio. Nine synthetic cases compare against the pinned JVM scorer. Python preserves a tiny placed contribution lost to subtraction in Scala, gives an observed zero no modal vote, and returns undefined placement fractions when total observed mass is zero. Interview ratings, automatic detail and episode induction, profiles and pseudonymized interchange remain open. [Executable workflow](interview.md#score-supplied-detail-placements) · [JVM witness](../evidence/interview-scoring/RERUN.md)

### P5 unit-level interview profiles

An installed profile reads the same bound assessments as traditional scoring and returns target, other-specific, semantic and repetition membership with contributing detail IDs. It measures unit rates, event purity, target density and the share of target responses after free recall or after recorded prompts. A pinned JVM mixed case covers 11 participant units, eight assessed units and four target units. An empty case checks all seven shared estimates. Partial timing yields an unavailable per-second density. Situation-level anchoring, integration and fragmentation, modality and mental-state summaries, phenomenology and ratings remain open. [Workflow](interview.md#profile-participant-responses) · [JVM input and measurements](../evidence/interview-unit-profile/RERUN.md)

### P5 interview situation structure and modality profiles

Bound structural readings now produce situation-level anchoring, integration, fragmentation, perceptual and mental-state measures. The installed workflow preserves relationship direction and the supporting detail IDs. A pinned mixed JVM case exercises repeated anchors, temporal/causal/elaboration links, an isolate, a subthreshold distractor, both perceptual grains and repeated mental-state evidence. An empty case checks missing measures. Python exposes an unavailable target mass when no counts were observed. Automatic atom extraction, episode induction, phenomenology/ratings and pseudonymized interchange remain open. [Workflow](interview.md#measure-situation-structure) · [Witness](../evidence/interview-structure/RERUN.md)

### P5 interview phenomenology and participant reports

The transcript workflow produces a first-person cue rate, a source-cue rate and per-kind response counts. Missing coding is specific to each strand. Reliving, vividness and confidence reports retain their scale, source and availability status. The English scan records every supported match on selected responses. The JVM comparison exercises repeated statements, overlapping source kinds, an explicitly unknown source, a zero reliving rating and a rating with no assessed responses. Import of arbitrary Scala estimate/credence metadata, automatic detail and episode induction, and pseudonymized interchange remain open. [Experience profile](interview.md#profile-experiential-evidence) · [JVM comparison](../evidence/interview-phenomenology/RERUN.md)

### Interview episode induction from unit readings

The Python API and CLI cluster participant responses and rank candidate target episodes using supplied discourse and proposition readings. Each ambiguous response retains both candidate clusters and the earlier units supporting them. Exact target-score ties retain all leaders. The remaining induction work includes optional semantic-distance continuity, episode models enriched with detail atoms, detail-address distributions, specificity and repetition. [Workflow](interview.md#induce-episode-membership) · [Scala witness](../evidence/interview-induction/RERUN.md)

### Induced interview detail addresses and conditional scores

The installed workflow now routes admitted details from induced episodes into traditional pooled and phase-specific scores. Each tied leader gets a separate hypothesis. The output supplies ordinary assessment records for downstream profiles. Seven pinned Scala cases cover firm target and other placements, ambiguous and unattached responses, habitual and general knowledge, discourse and uninterpretable units. Python keeps the stated primary target mass when there is no challenger and shares the competing mass across eligible challengers. Remaining work includes automatic atom extraction, evidence-backed repetition detection, specificity, configurable routing masses, optional semantic continuity and pseudonymized interchange. [Workflow](interview.md#score-details-under-inferred-episode-hypotheses) · [JVM evidence](../evidence/interview-routing/RERUN.md)

### Interview repetition detection

The installed interview router now finds earlier detail occurrences under an optional, account-bound repetition reading. It retains Scala's predicate, classification and lemma-overlap checks, adds episode and detail agreement, and preserves new content inside a partly repeated response. Detected links, surface-only proposals, ambiguous antecedents and supplied links remain distinguishable in replay. Paraphrase matching requires supplied fact coding. Automatic fact coding, atom extraction, specificity and optional semantic continuity remain open. [Workflow](interview.md#detect-repeated-details) · [JVM comparison](../evidence/interview-repetition/RERUN.md)

### Interview detail projection from evidenced recall graphs

The Python projector feeds induced-address scoring and structural profiles from validated events, states, roles, circumstances and direct causal or temporal claims. Supplied unit place/time readings can also yield literal anchors without a predicate. Three JVM cases distinguish structured facts, standalone anchors and Scala's fallback count for an empty sketch. Python records an empty, search-limited response when no fact projects. Raw-text semantic parsing, lexical sensory and mental cues, and projection of embedded proposition charts remain separate capabilities. [Workflow](interview.md#project-a-recall-graph-into-interview-details) · [Witness](../evidence/interview-projection/RERUN.md)

### Interview experience predicates

An opt-in English predicate rule projects sensory and mental content from a graph situation with one evidenced experiencer. The receipt identifies the actual holder, and the scored situation keeps one count. The default v1 projection remains replayable. Synthetic checks trace both facets into traditional scores and their separate structural grains. Raw-text cue interpretation and embedded-chart projection remain open. [Workflow and supported predicates](interview.md#score-sensory-and-mental-predicates-with-an-identified-experiencer)

### Embedded mental propositions in interview charts

Response charts from offline parser replay now feed embedded-proposition counts, mental-state profiles and traditional thought/emotion scores. Projection retains the chart-local holder and its utterance evidence. Desire and intention have distinct structural readings. The method covers positive focus predicates with grounded complements. Nested attitudes, unresolved holders and ungrounded content retain explicit outcomes. [Chart workflow](interview.md#score-beliefs-desires-intentions-and-memories-in-response-charts)

### Sliding lexical feature windows on source and recall documents

Scala's `SurfaceSequence.windows`, `TokenTracks.measure` and `Windowed.apply` feed
the executable `docs-site/examples/WindowFeatures.scala` workflow. The Python API and CLI
now produce a replayable account-bound track with actual token observations, UTF-16 ranges,
coverage and sliding reductions. Exact integer accumulation preserves finite window means
after a large preceding sample and distinguishes a genuinely unrepresentable result.
The [JVM witness](../evidence/surface-windows/RERUN.md) covers five synthetic recipes
including a measured zero, missing lexical entries and punctuation-only support. A local
Python 3.12 run on 16,000 tokens produced 12,000 slope windows in 0.305 s at width 4 and
0.296 s at width 4,096. Peak process RSS across both runs was 113.4 MiB. The input
repeated `AA _ BB CC ` 4,000 times and used whole-document type frequency at step 1.
These timings cover account validation, tokenization, reduction and in-memory results.
Sentence and narrative-unit bases and smoothing kernels remain open. The next section covers supplied scalar weights.
[Python workflow](feature-workflow.md#sliding-windows-over-a-document)

### External scalar measurements on individual tokens

`TokenFeatureTrack` binds supplied values, reasons and weights to complete UTF-16 token
occurrences of a named document. The Python workflow uses the existing window reductions
for these inputs and adds a weighted mean. The window basis and eligibility population
are separate, as in Scala's `FeatureTrack.raw` and `Windowed.apply`. Declared zero weights
preserve observation counts. Exact arithmetic also computes a finite weighted mean when
intermediate products exceed binary64 range. The producer's supplied receipt identifies
the input. A local Python 3.12 run with 100 measured occurrences spaced every 100 tokens
in a 10,000-token document produced 10,000 weighted windows in 0.206 s at width 100 and
0.213 s at width 5,000 (step 1, unit weights). Peak process RSS across the two runs was
102.9 MiB. These timings include account validation and result construction.
General vector tracks and recording-time weights
derived from actual exposure still require separate work.
[Measured-track workflow](feature-workflow.md#windows-over-supplied-token-measurements) ·
[Scala comparison](../evidence/measured-token-track/RERUN.md)

### Scalar features on graph-owned text evidence

Scala's `Aggregate.overTargets` and `SurfaceSequence.coveringIndices` reduce over the
union of tokens overlapping a target's spans. In Python, a target ID resolves to its
original citations in the supplied account. A single document index serves all selected
owners and the same scalar reductions serve sliding windows and discontinuous graph
supports. In a local Python 3.12 run, 500 two-span situations across an 8,000-token
document produced 500 slopes in 0.102 s, including account validation and result
construction (76.8 MiB peak process RSS). Each situation cited two tokens 7,000 positions apart.
Slopes retain original token coordinates. Python distinguishes a citation
overlapping no tokens from one covering tokens with no eligible readings. Native media
features remain separate work.
[Account example](feature-workflow.md#features-of-graph-evidence) ·
[JVM comparison](../evidence/evidence-features/RERUN.md)

### Centered windows over an ordered narrative basis

Scala `Windowed.overBasis` consumes an explicit order of units. Python preserves that
order through output and resolves each selected occurrence in the account. Shared
tokens contribute once at the distance to the closest citing unit. The pinned JVM
probe covers clipping, overlapping citations, coverage, original-position slope,
three kernel shapes, nearest-distance ties and compact-support missingness.
Python checks all 24 output rows against it, including one deliberate correction. Python v1 rejects negative bandwidths
and rescales Gaussian weights before averaging. A positive bandwidth with a missing
center and very distant observations can therefore return a finite value where
direct exponentiation would lose all the weights. At bandwidth 0.01, the JVM reports
no support for two equally distant observed values of 1 and 9. Python returns 5. Independent tests exercise both
this case and a tiny weight multiplied by a large finite observation. When two
readings of 0 and 1e308 are one unit apart, the mean centered on 0 at bandwidth
0.01 is strictly positive and smaller than binary64 can represent. Python reports
`unrepresentable`. Opposing readings at the same distance can still cancel to
an observed zero.
A local Python 3.12 run measured 1,000 situations each citing one of 1,000 tokens.
All 1,000 ordinary means took 0.030 s at half-width 1 and 0.049 s at half-width 499.
The triangular kernel took 0.077 s at half-width 5, with 80.5 MiB peak process RSS
across the three runs. Each timing includes account validation and result construction.
For sentence-boundary induction, see [boundary scores and feature use](#boundary-scores-and-feature-use).
[Python workflow](feature-workflow.md#windows-over-ordered-narrative-units) ·
[JVM comparison](../evidence/narrative-windows/RERUN.md)

### Sentence-level feature measurement

Scala's `pipeline.Features` calls `TokenTracks.perSentence`, and `SurfaceSequence.windows`
plus `Windowed.apply` reduce sliding groups of sentences. The Python API uses one
window planner for lexical tokens, all tokens and sentences. Width one reproduces the
per-sentence measurements. A punctuation-only sentence keeps its place. Sentence
boundaries use the existing recall-intake segmentation, so a source feature and a
recall feature can be measured under the same convention. The result locates each
sentence by document and UTF-16 span. Import of Scala surface-unit IDs remains a
separate exchange concern. Existing v1 and v2 recipes retain their wire form. Older
readers require an upgrade to accept the added sentence basis. The pinned JVM
comparison covers nine sliding windows and three sentence targets. Two repeated
sentences have the same text and different measured means, 3 and 13. The final
punctuation-only sentence has zero eligible tokens. A twelve-sentence comparison
also exposes a Scala ordering defect. `TokenTracks.perSentence` sorts by the string
ID and emits sentence ordinals 0, 1, 10, 11, 2, …, 9. Python emits document order.
All twelve means agree when joined by occurrence. When reading a Scala feature
track, resolve its targets before associating measurements with sentences.
On a local Python 3.12 run,
2,500 two-word sentences (7,500 tokens) produced all 2,500 means in 0.092 s for
width one and 0.083 s for width 1,000, including account validation and result
construction. Peak process RSS across both runs was 87.2 MiB.
[Python example](feature-workflow.md#measure-each-sentence-or-group-of-sentences) ·
[JVM comparison](../evidence/sentence-windows/RERUN.md)

### Token-distance kernels on surface windows

Python accepts a kernel as the reducer in v1 built-in and v2 supplied-measurement
recipes. Plain scalar recipes retain their serialized form. The kernel distance is
measured in document token ordinals for every window basis. The pinned Scala
`Windowed.apply` comparison covers 31 rows, with agreement on all token bounds,
UTF-16 supports and coverage counts. Four estimates differ intentionally. In two
windows Scala's zero-bandwidth fallback selects the first of two equally near
observations. In the same two windows a positive narrow Gaussian loses all
support to underflow. Python returns the symmetric means 10 and 21 in both cases.
All 27 other outcomes agree (relative tolerance 1e-14 for the ordinary Gaussian). Narrative and token kernels share the rule for
ties and the numerical handling of Gaussian tails and cancellation.

Rectangular and triangular windows query prefix counts, sums and first moments.
A local Python 3.12 run computed 5,000 triangular means in 0.077 s for width
100 and 0.103 s for width 2,500 (step 1), including account validation and output
construction. Gaussian windows visit observed positions inside each interval.
Their cost depends on the number of those observations. The high-precision
fallback reuses weights at repeated distances.
[Worked example](feature-workflow.md#smooth-measurements-by-distance-in-tokens) ·
[JVM comparison](../evidence/token-kernels/RERUN.md)

### Feature dependency graph and artifact replay

Scala's `DerivationGraph` records direct inputs, transitive ancestors and stale
descendants. Python builds a forward and reverse adjacency index once and walks
the reachable edges for each query. The pinned JVM diamond with an overlapping
second branch agrees for all four queries on all six declared nodes. Both
implementations reject cycles. Scala treats every absent name as raw. Python
requires raw inputs to be declared and refuses queries for unknown keys.
A local 90,000-node, 90,000-edge index took 0.328 s to construct. Asking for the
three descendants of each of 30,000 raw nodes took 0.025 s total (158 MiB peak
process RSS including the source mapping and the collected answers).

The Python workflow computes lineage from actual window and graph reductions.
It preserves order-sensitive recipes, joins canonical artifact digests to
measurement identities, and distinguishes changes to measurement inputs from
changes to the enclosing account. A common document is a computational
dependency. Determining whether a feature was used to induce a boundary
requires a feature-use record. The sentence-boundary workflow below constructs
that record. Import of historical Scala feature-space and derivation IDs remains open.
[Runnable workflow](feature-workflow.md#trace-a-measurement-to-its-inputs) ·
[Scala comparison](../evidence/feature-lineage/RERUN.md)

### Boundary scores and feature use

Python v1 scores adjacent sentence occurrences on source or recall documents.
Every level records the sources and coefficients used and the scientific inputs
they share with requested analysis features. The five-case JVM fixture preserves
the ordinary score (2.6), missing-level outcome, and feature use for an observed
zero. Two differences are deliberate. Withholding the semantic input reduces
the score to 1.0 and clears its overlap. Scala clears the warning while retaining
2.6. A zero-weight-only rule yields an absent score in Python and 0.0 in Scala.
This covers raw sentence-gap scoring. Other boundary axes and general
stage/purpose ledger import remain open.
[Runnable workflow](feature-workflow.md#score-sentence-boundaries-and-audit-feature-reuse) ·
[JVM comparison](../evidence/boundary-use/RERUN.md)

### Selection of nested sentence segments

Scala retains candidate boundary beliefs alongside the selected primary containment
edges. The Python selection workflow retains every measured gap and can produce
a primary hierarchy for the existing projection consumer. The caller supplies the
thresholds, nesting levels and missing-score policy. Threshold selection is a
Python method. The engineering checks cover inclusive cutoffs, coarser decisions
propagating to finer levels, withholding, singleton and empty texts, attachment
to source and recall occurrences, and replay. The [archived boundary inspector](#scores-and-selected-extents-in-archived-hierarchies)
reads historical scores and reported calibration values. Evaluation against
independently annotated event boundaries remains open.
[Runnable hierarchy workflow](hierarchy.md#select-a-hierarchy-from-sentence-boundary-scores)

### Overlapping narrative memberships

A goal arc, entity thread, location thread, or theme can cross primary scene
boundaries. The Python index resolves its actual endpoints and exposes direct
evidence in both directions for source and recall accounts. Distinct readings
retain their origin, epistemic status, membership grade and separate credence.
The primary hierarchy continues to determine ancestry and source projection.
The pinned JVM witness reads an actual fixture theme through Scala's hierarchy
queries. Full historical claim codec import remains open.
[Thread workflow](hierarchy.md#trace-overlapping-narrative-threads) ·
[JVM comparison](../evidence/hierarchy-threads/RERUN.md)

### Discourse trajectory

The Python trajectory derives adjacent situation steps on canonical text and
edition playback axes. It preserves expanded-cast Jaccard turnover, nearest
common context, directional temporal claims, unresolved outcomes and exact
support. Cast completeness must be declared. Scored gap attachment uses the
actual sentence division between occurrences. A pinned JVM case included the gap
after a mid-sentence destination. Python excludes that later gap. Both workflows
produced 0.75 turnover on the expanded-cast comparison. Python retains the temporal
claim IDs that license a transition and applies the existing premise-aware
chronology policy. The result supports independent source or recall accounts
and explicitly selected situations. Historical flow record import, supplied
feature-change and location views remain open.
[Runnable trajectory](trajectory.md) · [JVM comparison](../evidence/trajectory/RERUN.md)

### Segment summaries in lexical recall alignment

The v4 source projection binds a summary catalog to a particular account snapshot and
checks every entry against the segments in that projection. A description can change
without changing the segment's identity. The scorer indexes its selected wording alongside
the segment's support and participant names. Rivals and the three reasons for a missing
summary remain inspectable. The catalog can be reused across participants.

In a pinned JVM comparison, a query for the selected description had distance 0.5 and
a query for its rival had distance 1.0. Each missing-summary case kept distance 0.0 for
the exact support token. The Python test compares all twelve distances through the public
local-evidence workflow.
[Python example](local-evidence.md#segment-summaries) · [JVM comparison](../evidence/segment-summaries/RERUN.md)

Python can also produce this catalog from recorded proposals or an attributed story title.
The ordinary summary resolver binds a calibrated decision to the candidate wording, source,
call and scorer. Raw ratings remain distinct from acceptance. Repeating one provider's
observation leaves a tie open. In the pinned Scala comparison the same repeat changed the
winner. Both implementations recognized the genuinely independent third provider.

The title rule carries the caller's attribution and the scope of the source document.
An unestablished title and a missing title produce distinguishable abstentions. Neither
turns an input filename into a searchable claim. Other claim-family resolution policies and execution of new external readers remain
separate capabilities.
[Resolution example](local-evidence.md#resolve-recorded-proposals) · [Production checks](../evidence/summary-production/README.md)


### Reuse archived Scala summaries

The text-model importer reads actual Scala segment records against an independently
supplied Python source document and projection. Version 0.5 stores one resolved
claim on the segment. Versions 0.6 and 0.7 distinguish the segment's own claim
from the accepted description or its recorded gap. The receipt retains these original
records, provider provenance, scores, alternatives and exact evidence coordinates.
Coextensive or absent occurrences, unbound premises, unattributed adjudication and
conflicts with an existing description remain visible to the caller.

The numerical check imports JVM-authored models and retrieves the bound source row
at lexical distance 0.5 for the selected description. Rival wording alone yields
no hit, and every archived gap retains distance 0 for an exact support match.
Python now also constructs the source account, contextualized situations, supported
participants and primary hierarchy directly from the archive. A Scala-validated
two-situation case distinguishes coextensive story and scene occurrences, a source
agent, and a negative hypothetical state. Group declarations can preserve a
producer's wider extent while checking exact child containment. The version 2
source importer recovers scoped interval claims and directly evidenced, same-context
explicit causes. It keeps other causal claims individually inspectable with their
original subtype and provenance. Live support for these causal subtypes, other
archive relation layers and qualified events remains open. Source import v3 carries explicit group memberships into
entity continuity and retains `PartOf`, `SameAs`, custom relations and qualified
membership claims for inspection. The same expanded cast drives trajectory turnover
and sparse source transitions. Version 4 recovers literal time and manner phrases
and translates summary premises to the actual recovered graph records. Archive
claims with no corresponding live owner remain unresolved.
[Source-account example](local-evidence.md#build-a-source-account-from-a-scala-archive) ·
[Scala graph validation](../evidence/scala-source-import/README.md). [Runnable import](local-evidence.md#import-a-scala-text-model-archive) · [Scala archive writers](../evidence/scala-summary-import/RERUN.md)

### Auxiliary memberships in archived source hierarchies

Source import v5 recovers graded goal arcs, entity threads, location threads
and themes into the existing Python thread index. The original primary parent
remains available beside each reading. A source-built request can use grounded
account claims and other imported memberships as premises. Withheld readings
retain their metadata and reason. Boundary beliefs are a separate archive layer.
[Runnable thread workflow](hierarchy.md#query-threads-from-a-scala-source-archive)

### Scores and selected extents in archived hierarchies

The installed Python boundary inspector reads each candidate from the original
Scala hierarchy and resolves its unit on the archived UTF-16 surface axis. It
lists same-level segments ending at the cut and segments continuing beyond it.
Overlapping supports, gaps, repeated candidate readings and reported calibrated
zero have distinct outputs. The source account and its inference projection can
be reused independently of this report.

On the War of the Ghosts fixture, Python and the pinned JVM query agreed on all
nine candidate unit IDs, ordinals, offsets, levels, raw scores and segment IDs.
Eight candidates coincide with a same-level segment end. The candidate at
sentence ordinal 25, level 1 and raw score 0.3 is inside a continuing scene.
This comparison tests reconstruction of the producer's candidates and geometry.
Predictive accuracy against independently annotated boundaries remains open.
[Workflow](hierarchy.md#inspect-a-scala-archives-candidate-boundaries) ·
[JVM reproduction](../evidence/scala-source-import/README.md)

### Entity roles across construction, projection and inference

Python account v9 adds theme, stimulus, instrument, beneficiary, source,
destination, cause and result as evidenced entity roles. The new chart
construction profile and Scala source import v6 preserve them through entity
lookup, graph projection and recall comparison. The v8 account schema and
older import recipes retain their previous contract. The installed participant
inspector matched the Scala identifiers, endpoint roles, order and epistemic
status of all 96 participant claims in the War of the Ghosts fixture. Full
source reconstruction on that fixture reached qualified events, which the next
entry carries.
[Source and scoring example](local-evidence.md#follow-an-entity-through-two-different-roles) ·
[Chart construction](chart-alignment.md)

### Event polarity, modality and aspect

Python account v10 lets an event carry declared polarity, modality and an
optional aspect. Scala source import v7 reads them from the archive. A
declaration is part of the event's identity; an event without one keeps its
earlier identity and wire form. The `chart/v1` construction profile builds a
qualified event from a declaration recorded on the chart's focus and refuses
content governed by a focus declared with a modality other than asserted or
unknown. Alignment, local evidence, the situation table, assessor questions,
experience projection and chart projection v4 each read the declaration.
Without charts, an undeclared attribute raises no facet and compares as
unknown. With charts on both sides, chart comparison decides polarity and
context, as it does for states, and the structural term compares the declared
polarity as a chart label, so a declared positive or negative polarity differs
there from an undeclared one. Accounts through v9, import recipes through v6
and chart recipes through v3 keep their contracts.

The Scala codec validated the synthetic fixture and reproduced its bytes. On
the War of the Ghosts fixture the Python node reader matched the identifier,
context, polarity, modality and aspect of all 57 events. Eight of them carry a
declaration other than positive and asserted, and the v6 reader refuses them.
Full source reconstruction on that fixture now stops later, at an inferred
temporal claim recorded without upstream claims. No scoring rule uses aspect.
[Reading and consumers](local-evidence.md#read-what-an-event-declares) ·
[JVM reproduction](../evidence/scala-source-import/README.md#event-polarity-modality-and-aspect)
