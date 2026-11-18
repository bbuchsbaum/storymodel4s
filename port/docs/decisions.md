# Stage 1 design decisions

These are provisional choices for the authorized pilot, dated 2026-11-16. They do not
supersede the production ADRs. Revisit a choice when a concrete fixture or workflow refutes
it, and record the reason here. The owner decides changes to the product commitments.

| Decision | Rationale | Rejected alternative |
|---|---|---|
| Keep all pilot material in `port/`, with the existing Mote store. | Gives the experiment a visible boundary and preserves one source of work status. | Scattered scripts in existing modules or a second tracker. |
| One Python distribution and one React/TypeScript app in one repository. | Lets a behavior change carry its computation, schema, tests and inspection together. | Translating every Scala module into a separately released Python package. |
| Preserve contracts and behavioral fixtures before simplifying implementations. | The valuable scientific and operational lessons already exist. | Treating smaller code or a clean rewrite as evidence of correctness. |
| Python owns admission and analysis; TypeScript owns interaction. | Keeps one authority for scientific values. | Independent frontend estimators, renormalization or hidden confidence filtering. |
| Build computational API/CLI paths first, with a static inspector to follow. | Owner prioritizes representations and algorithms; offline inspection needs no service. | Spending the initial slice on UI polish, FastAPI, a job queue or database. |
| Strict wire schemas plus explicit contextual validation. | Field types cannot prove source identity, containment, context or provenance relationships. | Assuming Pydantic, a frozen object or generated TypeScript makes data valid. |
| Retain legacy identity/coordinate meaning through an explicit compatibility adapter. | Existing recordings, outputs and tests are assets. | Silently replacing UTF-16 with Python indices or rewriting all artifact IDs. |
| Version rich pilot bundles separately from the legacy categorical profile. | Enables new semantics without misrepresenting old-reader compatibility. | Adding fields to legacy v2 and assuming all consumers understand them. |
| Preserve source/recall event structure in the first discriminating fixture. | Tests whether the redesign can carry the actual product ambition. | A scene-only mapping demo that avoids contexts, relationships and detail grouping. |
| Use files and deterministic snapshots as the initial persistence boundary. | Existing bundles and receipts support offline replay and inspection. | An ORM or graph database as a prerequisite for the first useful result. |

Tooling defaults for S1.0: `uv` with a locked Python environment; typed Python with one
type checker; pytest and focused property tests; Ruff for formatting/lint; React, TypeScript
and Vite; npm with a committed lockfile. The first slice uses Pydantic 2 for strict wire
records, with ordinary contextual validators, and mypy for static checks. Alternatives
rejected for this slice: hand-maintained JSON Schema and duplicate validation with a second
model library. Exact installed versions are recorded in `uv.lock` and `web/package-lock.json`.
Pydantic is not a relational proof system.

The initial rich account uses a small experimental `storymodel.account/v1` vocabulary and
content-derived IDs, separate from legacy Scala IDs. Rejected alternative: pretending a
new representation is byte-compatible with StudyBundle v2. Legacy reads retain raw fields
and require an independent caller-supplied byte digest; rich-to-legacy writing is deferred.
Explicit per-unit extraction inventories distinguish completed zero-detail results from
missing processing. Missing inventories must not become evidence of source omission.

Generated JSON Schema and TypeScript declarations cover exchanged shapes. Keep generation
deterministic and check drift. Offline browser loading also needs runtime validation and
the applicable artifact/relationship checks; TypeScript's erased types cannot validate a file.
Their acceptance fixtures come from the same contract, with independent expected values.

Python cannot reproduce the existing Scala compile-refusal guarantees. The experiment uses
checked admission and update operations plus validation at trusted consumption boundaries,
including notebook-generated objects. Private names and frozen models are conventions, not
security or unforgeability. This tradeoff is explicit and limited to the pilot.

Domain records should be concrete and small. Prefer immutable IDs and ordinary record
collections over a universal graph framework. Use sparse supported hypotheses, never all
possible referent sets. Errors at public boundaries have stable categories and useful
locations; do not force every internal function into a new monadic framework.

Freeze expected behavior before timing. Keep exact parity cases separate from deliberately
changed schemas/estimators. An unsupported legacy feature is a typed refusal with a reason,
not dropped data or an invented neutral value.

The owner has authorized expansion toward full working capability; the roadmap sequences it.
Pilot speed criteria no longer gate that commitment. Evidence still determines correctness
and scientific/productivity claims. Expansion does not itself authorize merging, publication,
API retirement, data moves or replacing the deployed Atlas.

First computational workflow (2026-11-16): port the strict film/time interpretation using
supplied recall units and independent numerical source registries, with recorded raw text
and exact arithmetic. Rejected alternative: converting derived golden rows back into supposed
input replies. The fixture copies the original Scala raw answer constants; computation never
reads expected outputs. A distinct result profile preserves coarse categorical semantics
without inventing detail atoms, fidelity or source-row coverage. The new prompt/framing recipe
rejects duplicate JSON keys and nonfinite values; historical harness prose extraction is not
silently claimed as compatible. Source/recall keys and all execution settings bind replay.

Input preparation (2026-11-16): add a checked preparation artifact containing native source
timing and a raw recall receipt, with a derived property that produces the existing replay
request. Rejected alternatives: a second mapping pipeline, or trusting a stored request next
to unrelated raw inputs. Keep the earlier supplied-request schema/digest unchanged. Native
timing accepts exact numeric strings and derives film/scene target membership from rows;
reject final intervals reversed by zero anchoring even where Scala's pre-anchor guard permits
them. Port only surface/clause segmentation now, with an explicit recipe and retained gaps;
do not turn lexical heuristics into asserted event/detail semantics.

Recorded extraction (2026-11-16): use an extractive, unit-local proposal contract with exact
quotes, explicit context scopes and atomic per-unit admission. Rejected alternatives: model
responses containing trusted complete accounts, or guessing missing roles/contexts/addresses.
The resolver establishes structural and evidence consistency, not semantic entailment.
Retain unresolved claims outside the accepted graph and withhold completed inventory status.
Source graphs remain independent; extraction makes no source identity or fidelity assertions.

Account v2 expands the existing entity origin to recall documents; retain the historical
`source_document` field and content IDs. Rejected alternatives: silently weakening v1,
renaming identity-bearing fields, or adding a parallel recall-entity class hierarchy.
V1 admission remains unchanged. Recall-origin entities must remain in their originating
session's events; the extractor only accepts local mention references. Scope belongs in the
extraction proposal/receipt, separately from the account context's attribution evidence.

Partial alignment (2026-11-16): invert predicate/role indexes and admit only candidates with
declared predicate, participant, root-context and unique-row support. Preserve every qualifying
alternative; withhold resolution after retrieval overflow. Rejected alternatives: dense pair
matrices, a confidence-looking weighted score, automatic synonyms, or top-one selection that
hides ambiguity. Alias groups are explicit application inputs and not validated linguistic
equivalences. The method is a named heuristic, not a calibrated inference engine.
Reuse existing bindings and projections without changing address or fidelity; never infer
external content from no-match. Preserve existing references rather than overwriting decisions.
Keep event ambiguity unresolved when the row-level reference vocabulary cannot express it.

Python consolidation (2026-11-16): one domain model gains v3 independent accounts and an explicit
pairing operation; v1/v2 remain readable under their existing rules. Rejected alternatives:
dummy opposite-side worlds in new APIs or parallel SourceAccount/RecallAccount class trees.
Use an honest Python entity-origin name with a compatibility wire name, and explicit stable
identity namespaces rather than deriving identity from class names. Share strict JSON handling
and reuse already validated snapshots for hashing. Keep the existing common RecordedRun engine;
do not introduce another generic workflow layer solely to unify superficially similar profiles.

P2.1 source construction (2026-11-16): add anchored source requests and atomic per-row
extractive proposals, sharing quote/role/context admission with recall. Rejected alternatives:
hand-assembling more trusted fixture graph objects, accepting a provider-generated Account,
or coupling source construction to a participant. Keep source processing receipts in the
versioned SourceResult rather than silently changing Account v3's recall-inventory meaning.
The result and raw recording are the construction artifact; the account is its reusable graph.
This profile checks declared evidence/scopes, not semantic entailment, model agreement or
calibrated acceptance. States, relation families, identity and richer evidence remain P2 work.

P2.2 first relation slice (2026-11-16): a separate input-bound batch admits existing event
relation vocabulary over a checked account. Rejected alternatives: silently adding fields to
old provider schemas (which changes content-keyed replay prompts), or picking the first edge
when a proposed batch contains a cycle. Atomic batch rejection keeps contradictions visible.
The separate profile is a graph-enrichment operation, not a second account hierarchy or a
provider engine. Richer Scala interval/entity/hierarchy/causal semantics require a later explicit
version boundary; the current four kinds are not advertised as replacements for them.

P2.3 first text identity slice (2026-11-16): consume explicit form/type annotations in an
account-bound sidecar and expose verified identity through role rows. Rejected alternatives:
renaming local mentions in place, treating every non-pronoun label as a nominal without Scala's
checked chart classification, or treating omitted antecedent metadata as evidence of uniqueness.
Unknown types introduce separate singletons; unresolved mentions mint no referent. Identity is
within a document and does not move events between contexts. Number acquisition and accepted
holder inputs remain separate required extensions; this profile makes their absence explicit.

P3.1 recorded direct mapping (2026-11-16): private account-bound recordings and a separately
versioned unit-only prompt, with local detail aliases and conditional fidelity. Rejected alternatives:
whole-recall/global-index prompt leakage, graph-required localization and a second execution engine.
Indistinguishable visible details refuse rather than using hidden content to order their aliases.

P2.4 first rich accounts (2026-11-16): a distinct v4 envelope shares flat fields and relational
validation with v1–v3; explicit v3 upgrade preserves occurrence IDs. Rejected alternatives:
conditional serialization of new fields into old versions, duplicated validation engines, silently
dropping states in legacy consumers, or converting literal time phrases into plausible clocks.
Locations remain entity roles; time/manner are situation circumstances. Existing consumers must
explicitly support or refuse v4. This provisional migration boundary is not a permanent second
scientific model or a claim that all rich consumers have already been ported.

P2.5 rich detail integration (2026-11-16): admit recorded detail inventories against an existing
rich graph, keeping address/discourse and later reference/fidelity independent. Explicit v2
mapping envelopes share the resolver while preserving the v1 wire contract. Rejected alternatives:
downgrading away states, replacing prior details implicitly, labeling limited work complete, or
concatenating discontinuous quotes into words not present in the input. The acquisition profile
declares its full-snapshot input; it does not borrow the later mapper's unit-only claim.

P4.1 sparse sequence kernel (2026-11-17): separate supplied numerical states/costs/transitions
from account-specific evidence and graph transition builders. Use typed anchored modes and
external states, sparse edge lists, and content-derived state identity. Rejected alternatives:
requiring another graph framework or translating Scala's collection/typeclass hierarchy.
Keep wide Decimal log messages with centered binary64 log-sum-exp so a costly prefix can recover
after later evidence; float conversion precedes neither that cancellation nor Viterbi comparison.
Rejected alternative: ordinary float log-space alone, which erases 3:1 odds when equal-total-cost
paths trade a cost of 1e20 across units. This improves a numerical weakness without changing the
path-weight model. The versioned recipe declares near-tie handling, roundoff normalization and
finite binary64 absolute-log output limits. Posterior output is not calibrated confidence;
account mode gates, graph-derived transitions and refinement remain separate required work.

Public object validation (2026-11-17): validate supplied Pydantic instances recursively with
`model_validate` before serialization, then check canonical JSON and UTF-8 representability
through one private helper. Raw JSON retains duplicate-key/nonfinite parsing and strict schema
validation. Rejected alternative: serializing copied/constructed objects and
then validating the JSON. That can coerce Boolean numeric fields into integers/floats and drop
unknown fields before a validator sees them. The earlier sequence review exposed the defect;
`AlignmentPolicy.max_candidates=True` reproduced it in an older consumer. This repair changes
invalid-object refusal, not valid artifact schemas, identities or replay hashes. Typed mapping
instances retain their declared version instead of disguising a forged version through JSON.
Direct Python validation alone was also rejected: bare strings can contain lone surrogates that
the previous JSON reader refused, so type-only admission could reach recording I/O before a
later UTF-8 failure. Valid ASCII and supplementary Unicode remain accepted.

Rich relation consumers (2026-11-17): extend the existing admission/verification/table path
using explicit v2 proposal and result envelopes for v4 accounts; reuse the same atomic graph
checks. Rich inspection rows distinguish event and state endpoints. Rejected alternatives:
silently broadening the v1 event vocabulary, dropping rich collections to fit legacy receipts,
or maintaining a second graph engine. The four pilot relation rules remain deliberately
bounded; situation `part_of` does not replace Scala narrative segment hierarchy. Its full
construction and semantic contract remain owed.

Rich identity consumers (2026-11-17): include event and state participants in the existing
context classification and verified role readout. Annotation and identity-result schemas stay
unchanged because they refer to mentions and bind the full account digest without embedding an
event-only graph. Rich role rows explicitly name situation kind. Rejected alternatives: a second
identity resolver, dropping state placement, calling a state an event, or adding a new sidecar
version with no changed identity rule. Full accepted-holder, quantity and cross-modal contracts
remain owed; this extension does not infer them from nearby roles.

Rich structural candidates (2026-11-17): reuse the sparse local engine with same-kind predicate
and role postings before the retrieval budget. Expose separate state-attribute and circumstance
diagnostics without using them to choose reference or assign fidelity. Rejected alternatives:
filtering wrong-kind candidates after they consume the budget; treating unknown/unknown as
agreement; choosing an alternative by matching qualifiers; or labeling equal time phrases as
equal measured times. Rich v2 receipts preserve situation IDs/kinds and complete accounts while
legacy v1 artifacts stay unchanged. The conservative role/context/row gates are a named local
recipe, not a replacement for Scala distorted anchors or full semantic alignment.

Fixed-population claim assessment (2026-11-17): bind a separately declared question population
to the complete checked account snapshot, including existing mappings; derive accounting states
from attributed recall availability, support, counterevidence and unresolved reasons. Rejected
alternatives: deriving the denominator from successful extraction, changing existing fidelity,
turning an evidence-ownership check into semantic truth, or inventing accuracy fractions. Source
citation origin may differ from the assessed target; the semantic link remains attributed.
Content-derived question/citation IDs reject duplicate descriptions; adjacent citation spans
share identity while original UTF-16 boundaries are still checked. The first explicit text profile
refuses chart/playback fields pending their checked representations. Their Scala capabilities
remain owed, not retired. This avoids copying the Scala mapping class hierarchy into Python.

## Separate conditional fidelity over existing hypotheses (P3, 2026-11-17)

Provisional implementation choice: add a unit-local graded review that fills only absent/pending
assessment slots in the existing account. Reuse the same quote/grade validator as direct mapping,
with new request/reply/result/recording envelopes and the existing recorded executor. Expose
extracted claim content for the misread check, hide prior grades, and preserve reference and all
nonpending assessments. Rejected alternatives: converting fixed-question claim statuses into
grades, remapping during assessment, overwriting prior judgments, copying the validator, or
silently relaxing evidence ownership to reproduce a whole-film study script. Neighbor-aware and
cross-target graded assessment remain explicit future contracts. See [fidelity](fidelity.md).

## Explicit source scene grouping and correspondence control (2026-11-17)

Provisional implementation choice: group existing unparented source rows into exact-support
scene containers before pairing. Return an input-bound receipt with old-to-new row IDs because
parent membership is already part of unit identity. Preserve non-unit graph collections and
expose the resulting account to existing mapping/analysis consumers. Rejected alternatives:
manually building internal units in every workflow, using a hull that invents gap evidence,
changing the existing identity rule, or silently rewriting paired/mapped artifacts. This is a
small source grouping operation; full narrative hierarchy remains owed. The connected
[correspondence control](correspondence-workflow.md) executes both reference routes separately
and records which results are computed versus scripted.

## Source-derived transitions (P4, 2026-11-17)

Provisional implementation choice: one checked projection/transition module feeds the existing
numerical kernel, binding independent source and recall snapshots and supplied local costs.
Preserve explicit primary containment and optional canonical-text scoring; distinguish
discourse order from the narrated-world precedence cover. Use sparse dictionaries and
bounded-memory reachability rather than copying Scala's stored transitive closure. Rejected
alternatives: inferring hierarchy from generic part-of, implicitly using evidence offsets as
scoring features, comparing unrelated document coordinates, rebuilding the sequence kernel,
or claiming supplied costs establish admissibility. The versioned projection names its
first-occurrence ordering and cross-coordinate entity-neighbor rule. Refuse destination
populations missing the external component required by the mixture rather than silently losing
mass or changing the model. See [source transitions](source-transitions.md).

## Account-derived local evidence (P4, 2026-11-17)

Provisional implementation choice: one content producer derives sparse nominations, shallow
mode gates and support-aware costs, then reuses the existing transition producer and sequence
kernel. Reuse Scala lexical assets and default arithmetic; record unknown slots and imputation
explicitly. Aggregate all same-role participants and use set-valued sensory terms to remove
incidental ordering and duplicate-term effects. Use wide intermediates for weighted scaling.
Rejected alternatives: requiring hand-built cost matrices, admitting faithful modes through
a cost override, selecting the first of multiple recall situations, treating absent charts as
zero distance, equating candidate failure with categorical external reference, or adding an
embedding/service dependency before the content contract works. The named profile and its
remaining capability obligations are in [local evidence](local-evidence.md).

## Explicit reconstruction (P4, 2026-11-17)

Provisional implementation choice: one pure additive decoder serves checked supplied weights
and the account-inference convenience path. Ordinary functions and records replace the Scala
profile/factory hierarchy. Keep grouping, order assumptions, fill intent and original posterior
separate; require input-bound fill and recomputation at public consumption boundaries. Use
memoized ancestry, sparse weights and wide score intermediates. Rejected alternatives: mutating
reference/fidelity bindings from posterior choices, normalizing arbitrary supplied weights,
implicit historical transition scaling, deriving hierarchy from part-of, and translating every
Scala class into a Python class. See [reconstruction](reconstruction.md).

Cold review exposed ambient Decimal state in reconstruction and the account wrapper's upstream
cost calculation. Use one private context factory for all three wide-arithmetic stages,
retaining each algorithm's precision. Explicit rounding/exponent/trap settings and context-free
precision selection replace inheritance from caller Decimal settings. This is a determinism
repair, not a method or wire-format change.

## Conditional organization readout (P4, 2026-11-17)

Provisional implementation choice: one checked numerical module handles explicitly independent
rows or sparse adjacent joints, preserving original adjacency and whole-path ambiguity bounds.
The account wrapper consumes actual joint flow and retains a model-conditional label. Use
exact rational accumulation of binary64 products without storing all destination pairs;
convert final readouts to finite binary64. Rejected alternatives: multiplying coupled row
marginals, treating reconstructed choices as independent observations, splicing missing units,
adding pairwise extrema, deriving chronology from scoring coordinates, or silently substituting
product-space bounds for coupled bounds. Registered measurement eligibility and media order
remain separate retained consumers. See [organization](organization.md).

## Context attribution (P2, 2026-11-17)

Provisional implementation choice: resolve candidate mention occurrences through the existing
verified identity classes and retain a complete account-bound attribution result. Placement
and holder derivation remain separate, as they are in the Scala compiler. The result feeds
event/state inspection; subsequent identity and assessment rules can consume it with explicit
method versioning. Rejected alternatives: adding default holder fields to legacy Context
identity material, picking one readable candidate while ignoring unresolved competitors,
using raw mention count as distinct-holder count, or fabricating no-candidate results for
unattempted work. The sidecar is a derived result over the existing account, not a second graph
hierarchy. See [attribution](attribution.md) for the remaining retained capabilities.

## Holder-dependent identity (P2, 2026-11-17)

Provisional implementation choice: one explicit second-pass result retains the existing
identity/attribution artifact and adds final membership with a base-class mapping. Use the
original first pass for every holder, preserving Scala's nonrecursive rule. Reject treating
unknown number as singular, choosing between competing context placements, or merging
document-local identities through a foreign holder. Rejected alternatives: changing old
identity schema semantics, mutating account entity IDs, leaving candidate references pointed
at obsolete classes, recursively bootstrapping first-person holders, and inventing addressees
or speaker-group membership. [Contract](held-identity.md).

## Full context vocabulary (P2, 2026-11-17)

Provisional implementation choice: one rich account model accepts v4/v5; a disjoint context
record adds the five retained kinds without widening legacy Context or v1 proposal schemas.
An opt-in v2 constructor shares the existing graph admission engine. Reject a second account
hierarchy, silent v1 prompt changes, holder fields in occurrence identity and labeling
holderless frames as unknown speakers. Use the nearest holder-bearing ancestor, stopping at
an unresolved held frame; preserve Python's refusal of ambiguous actual placements. Explicit
upgrade changes the recipe/version, not graph IDs. Combined schemas describe both versions;
runtime validation proves their cross-field relationships. [Contract](contexts.md).

## Native playback evidence (P2, 2026-11-17)

Provisional implementation choice: extend the existing rich graph under v6 with actual media
sources and native interval/point support. A supplied-observation compiler uses the existing
recording engine and graph validator; exact support readouts are its first computational
consumer. Rejected alternatives: fabricated transcript documents, a second film graph hierarchy,
an attachment-only sidecar that no claim can cite, converting points or annotation starts to
duration, and silently stripping media in text consumers. A narrow schema adapter preserves
legacy-only contracts without duplicating graph algorithms. Media-aware assessment and native
clock mappings remain subsequent work, not exclusions. [Contract](playback.md).

Cold review caught two modality-boundary omissions: nested media cues lacked the text
compiler's parent-scope requirement, and organization/reconstruction inspected only document
sides when checking independent accounts. Preserve the parent-cue rule and reject unqualified
media inputs at those numerical entry points too. A paired account cannot masquerade as an
independent input because its opposite side happens to be media. Regression and mutation
checks cover both directions; this does not yet qualify media-aware numerical consumers.

## Row-qualified construction links (P2, 2026-11-17)

Provisional implementation choice: resolve `(row, key)` against a construction recomputed from
its original inputs, then reuse the existing atomic relation engine. Bind the complete
construction and raw link reply, preserve row outcomes, and cite exact endpoint-row evidence.
Reject caller-manufactured IDs, first-match label resolution, trusting copied accepted-key maps,
implicit before edges from adjacency and a second relation validator. Existing bounded relation
semantics stay versioned; full Scala temporal/causal/hierarchy behavior remains owed.
[Contract](construction-links.md).

## Primary narrative hierarchy (P2/P4, 2026-11-17)

Provisional implementation choice: an account-bound grouping artifact derives segments from
resolved members and exact support unions; membership never changes occurrence identity.
Retain existing Unit.parent edges and reject conflicting declarations. Derived levels and
strict text-union containment correct caller-controlled levels and hull-based acceptance.
V2 source projection and local evidence share its segment/support catalog; v1 receipts stay
stable. Rejected alternatives: account v7 solely for derived grouping, rewriting Unit.parent,
a second graph model, manually supplied group supports, silently combining competing hierarchy
policies, and an inspection-only artifact with no computational consumer. Auxiliary membership
and boundary beliefs remain owed. [Contract](hierarchy.md).

## Retained story-world chronology (P2/P4, 2026-11-17)

Provisional implementation choice: v7 stores temporal claims in the existing rich account;
claims are graph assertions, unlike the derived hierarchy sidecar. Keep legacy Relation recipes
and wire schemas frozen. Sparse endpoint equality contraction plus strict-order acyclicity
checks Allen constraints, with on-demand pair queries. Structural derivations require actual
entailment from cited same-context premises; status filtering propagates premise exclusions.
Rejected alternatives: widening the old four-kind recipe silently, dense all-pairs closure,
using playback time as story chronology, accepting a structural label as proof, or implicitly
lifting root facts into a belief. V3 projection exposes explicit narrated before/meets edges
to existing text inference; native queries do not imply native inference qualification.
[Contract](chronology.md).

## Context-aware conditional fidelity (P3, 2026-11-17)

Provisional implementation choice: sibling v1/v2 request/reply/result contracts share fidelity
slot selection, source-quote validation, updates and recording machinery. V2 recomputes exact
identity/holder recordings and renders a bounded contextual projection; it explicitly expands
the recall input condition beyond the unit. Per-question declared dependencies gate grades when
holders or mention identities are unresolved or withheld. Rejected alternatives: silently
changing unit-only prompts, trusting derived sidecars, treating all missing holders as false
recall, automatically certifying a dependency-free semantic judgment, expanding all referent
members into the prompt, or creating another account/assessment engine. Source grade citations
remain hypothesis-owned even when attribution background is broader. [Contract](context-fidelity.md).

## Native source assessment (2026-11-17, provisional)

Use account v8 to admit native assessment supports through the existing bindings and conditional
update engine. Native proposals additionally cite admitted source situations, retaining exact
native support and context. Explicit observation-based request/recipe versions distinguish this
input condition from text-only and contextual-text grading. Rejected alternatives: silently
widening v6/v7 assessment wires; inventing transcripts; parallel native graph/binding models;
and removing modality guards without a real assessment/analysis consumer. Current mixed rich
schemas expose v8; declared v7 remains frozen. This is an engineering compatibility choice,
not an audiovisual accuracy claim. See [native assessment](native-assessment.md).

## Recorded surface embedding integration (2026-11-17, provisional)

Keep vectors in an explicit model/space/payload-bound sidecar and adapt bounded nominees plus
half-cosine measurements to the existing local-evidence table and sequence kernel. Preserve
lexical diagnostics and explicit target universes. Rejected alternatives: embedding-based graph
identity, a second alignment engine, dense all-pairs costs, silent lexical substitution for a
missing measurement, and an obligatory numerical/model dependency for recorded-vector use.
Use max-scaled cosine and stable L2 validation to correct overflow and repeated-normalization
failures rather than translating those weaknesses. Recorded model metadata remains a declaration;
actual provider execution and privacy-aware caches remain owed. [Contract](semantic.md).

## Connected saved analysis replay (2026-11-17, provisional)

Use a plain manifest and one explicit linear fold through existing construction, pairing,
detail, mapping, fidelity and analysis functions. Every stage's complete account must equal
its actual predecessor; retain typed requests/results and actual import hashes. Rejected
alternatives: a mutable session/DAG scheduler, provider callbacks, prompt-only compatibility,
automatic identity/hash rebinding, and silently dropping incomplete receipts. Relative file
paths resolve against the manifest; native pre-pair detail admission and v8 upgrade are explicit.
This improves the saved-workflow API without changing graph or assessment semantics. Import
recovery remains a separate study-operation capability. [Contract](analysis-workflow.md).

## Raw-input-bound construction (2026-11-17, provisional)

Retain checked raw source/recall intake in a prepared-construction envelope and derive the
existing rich request. A distinct recording profile binds the entire prepared input. Return
the unchanged inner construction receipt and a separately provenance-bound account consumed
by explicit analysis-plan/v2. Rejected alternatives: rich-request/v3 mixing graph vocabulary
with intake formats; fake document-key salts; unverified hash-only intake metadata; rewriting
the inner receipt's account; a second graph or orchestration engine. Document and occurrence
identity may agree across different raw inputs; recording identity and provenance must not.
Source row order follows declared part/row ordinals; native clocks remain part-qualified.
Construction row coverage includes separators while the intake keeps original occurrence
supports. [Contract](prepared-construction.md).

## Retained Sherlock input adapters (2026-11-17, provisional)

Use prepared-construction/v2 to retain actual TSV/repair and CSV/lineage receipts while deriving
the existing generic intake views. Reuse the checked strict CSV contract rather than the older
comma-splitting convenience parser. Interpret selected recall onsets as exact bounded decimals;
Python integer fractions deliberately extend Scala's Long range. Recording/scanner origin and
identity remain unestablished until separately supported. Rejected alternatives: translating
all Scala wrappers; replacing the repair declaration with unverified caller labels; projecting
notebook offsets onto media clocks; dropping unused CSV columns; automatically granting export
from caller-provided lineage; float timestamps or filling a missing first onset from later words.
Shared example functions exercise the same downstream analysis stages. [Contract](sherlock-intake.md).

## Explicit offline import recovery (2026-11-17, provisional)

All existing offline importers share `RecordedRun.import_replies`, retaining their current
request checks, grants, prompts, profiles and result schemas. Persist complete import intent
before reply writes; explicit recovery accepts only identical supplied inputs and completes
missing artifacts without replacing completed ones. Rejected alternatives: silently reusing
any existing directory, replaying an uncertain remote dispatch, changing origin during resume,
and implementing a separate workflow engine. Use a stable-inode POSIX advisory lock so process
death releases ownership without guessing from PID files; unsupported recording platforms
refuse explicitly. Legacy replay remains supported, but missing legacy intent is not invented.
[Contract](import-recovery.md).

## Native playback composition (2026-11-17, provisional)

Represent ordered native concatenation as a separate content-addressed `PlaybackComposition`
with physical-source registry and ordered segment selections. Derive occurrence identities
from composition and sequence position; preserve repeated media. Use a common rational clock
and exact integer projection, refusing nonrepresentable inverse native ticks. Share the
existing exposure kernel through checked coordinate inputs. Rejected alternatives: a synthetic
physical `MediaSource` checksum; time-sorting reset clocks; deduplicating repeated sources;
using notebook repair offsets as presentation time; and silently extending account admission
to composed evidence. Sherlock rows/scenes retain both native and composed supports, with full
media tails preserved. General mapping families remain owed. [Contract](composition.md).

## Structural chart pricing (2026-11-18, provisional)

The v3 scorer measures directed WL distance from sparse per-chart colour counts. This replaces a shared feature dictionary and source-by-source kernel matrix for local pricing. Preparing the source and recall charts independently also preserves query-only colours in the normalization. We rejected using the raw zero-diagonal fallback as evidence of maximal disagreement. Empty charts carry a missing reason at the pricing boundary. The raw profile method keeps the Scala convention for reproducible comparisons. [Evidence and usage](structural.md)

## Frame lexicons in parser replay (2026-11-18, provisional)

A v2 binding embeds a complete versioned set of frame senses and arguments. Each admitted chart receipt identifies the canonical lexicon content. We rejected a process-wide mutable dictionary and a version-label-only lookup because the same parser recording could then yield different interpretations under an identical receipt. A v1 binding retains the historical starter. [Replay contract](parser-replay.md#replay-with-a-particular-frame-lexicon)

## Checked PENMAN export (2026-11-18, provisional)

Strict export reads the emitted graph with the actual decoder and lexicon. We rejected maintaining a second set of rules predicting which fields the decoder would regenerate. Reimport detects added roles and embeddings as well as dropped information. The variable map makes this check possible without testing general graph isomorphism. An account-bound export carries the original observation alongside the PENMAN string so a researcher can resolve graph elements back to evidence. [Export workflow](parser-replay.md#export-a-chart-to-penman)

## Story-held-out calibration (2026-11-18, provisional)

Keep a fitted binary probability alongside the original alignment posterior. We rejected replacing per-unit state masses with independently rescaled values because downstream flow computations require a normalized distribution. Measure baseline and fitted scores on the same labelled held-out rows. Equal-mass reliability bins keep identical predictions together because splitting ties allowed the order of the labels to change ECE. [Workflow and metric definitions](calibration.md)

## Interview speaker attribution (provisional)

Segment within contiguous turn support by default. We rejected assigning an entire transcript clause to its first speaker or using only its two endpoints to establish ownership. A single clause can include two speakers or a hole in one speaker’s turn. The alternative transcript-boundary policy keeps such clauses available for auditing. Both policies preserve the full transcript axis. [Interview workflow](interview.md)

## Traditional interview counts (v1, provisional)

Route count mass directly to each scored category, unresolved placement and policy exclusion. The alternative inherited subtraction of unplaced mass from one loses small positive contributions. Keep submitted weights intact for replay and normalize at scoring time. A zero observed count is covered and contributes zero hard votes. Resolution fractions require positive total mass. [Workflow and pinned comparisons](interview.md#score-supplied-detail-placements)

## Unit-level interview membership (v1, provisional)

A membership needs one detail carrying at least half its address weight for that class. Several qualifying details on the same unit yield one contributor unit. Combining weak evidence across details would make the result depend on how an annotator divided a response. We retain Scala’s later-phase target share and additionally report the share following an identified probe. The two can diverge when annotations mark a phase without recording a delivered prompt. [Profile definitions](interview.md#profile-participant-responses)

## Interview situation profiles (v1, provisional)

Select individual details by their target address share before building the sparse situation graph. Expanding a target response into all its details can pull an unrelated episode into the graph. Preserve directed claims for inspection and use weak connectivity for the fragmentation measure. The complement count divided by the node count computes the fraction outside the largest component directly. A separate structural-readings artifact keeps this optional annotation off the unit-profile and traditional-scoring paths. [Measures and workflow](interview.md#measure-situation-structure)

## Interview phenomenology (v1, provisional)

Attach first-person cues and source statements directly to evidenced responses. Copying a response-level cue to every detail tied the availability of language measurements to the detail extractor. Give each cue strand its own observed denominator and carry the searched source vocabulary. Record every matching English phrase because a response can mention several sources. Preserve an explicit reliving, vividness or confidence rating on its reported scale, independently of language cues. [Workflow and definitions](interview.md#profile-experiential-evidence)

## Interview episode ranking (v1, provisional)

Expose every cluster tied for first on the stated scoring rule. Scala's numeric cluster ID breaks equal scores in favor of the earlier cluster, so swapping equally supported episodes can change which one receives the target address. Python uses encounter order to display tied candidates and assigns a unique target only when the score distinguishes one. It compares ranking components as rational numbers before rounding scores for display. Continuity requires at least one shared feature even at a configured threshold of zero. [Workflow](interview.md#induce-episode-membership)

## Conditional interview scoring (v1, provisional)

Score each tied target under its own episode assignment so the researcher can inspect how the target choice changes a category. Averaging sheets would require weights for competing hypotheses that induction has never estimated. Route declared target mass directly and retain an explicit unresolved residual. In the single-target JVM witness, dropping an absent challenger's 0.045 share before normalization raised the intended target weight from 0.85 to 0.890052356. Python retains 0.85. With several eligible challengers the fixed competing share is spread equally, so presentation order cannot decide which one receives it. [Worked method](interview.md#score-details-under-inferred-episode-hypotheses)

## Interview repetitions (v1, provisional)

Determine the antecedent for each admitted detail before applying the repetition counting policy. In Scala a matching predicate and similar unit lemma sets route every later detail to the first detail of the earlier unit. A new place can then disappear from the count when a response otherwise repeats an event. Python keeps unit overlap as a retrieval condition. A detail link also needs shared situation evidence and wording, a matching coded proposition, or a verbatim response with corresponding support. Surface-only candidates remain inspectable and multiple supported antecedents in one earlier response keep the placement unresolved. [Comparison and scoring rules](interview.md#detect-repeated-details)

## Interview graph projection (v1, provisional)

Give one count to each admitted, representable occurrence under the projection convention. Preserve search-limited inventories for responses with no supported detail. Scala assigns a statement attribute and one count when its atom builder finds nothing, which makes missing graph coverage look like observed interview content. Use the evidence of each role or claim, keep the original situation and context, and require single-response ownership before admitting a detail. Surface a collision when the account's occurrence identity cannot distinguish two graph facts. [Projection rules and worked example](interview.md#project-a-recall-graph-into-interview-details)

## Importing Scala relation claims (v2, provisional)

Use the existing account chronology and transition models. Requiring explicit
premises for an inferred interval caught a structurally derived ordering that
Scala's graph validator admitted without a premise. A receipt can preserve
prevention, enabling and termination individually. Collapsing these verbs into
the existing `causes` edge would give each the same positive causal transition.
Version 1 receipts retain their original replay semantics.
[Archive workflow](local-evidence.md#build-a-source-account-from-a-scala-archive)

## Group membership in source inference (v5, provisional)

Trajectory and inference share the same cast expansion. A participating member
brings in its containing groups, transitively. A participating group brings in
its direct members. Scala's story matrix includes this evidence, but its alignment
adapter builds a fresh participant index and loses the group connection. The Python
projection builds its bounded neighbor index and computes Jaccard weights from the
same expanded cast. This also makes two separately observed members of the same
group eligible as neighbors. For two people who share only that group, the
intersection has one entity and the union has three. Scala's native candidate
index can omit this pair. Direct participant roles retain their original evidence.
[Worked example](local-evidence.md#follow-a-person-across-a-group-occurrence)

## Reconstructing summary evidence (source import v4, provisional)

An archive claim ID acquires a Python premise ID through the recovered owner of
that claim. Matching labels or overlapping spans could bind the wrong occurrence.
A summary that cites even one unbound claim stays out of retrieval. Multiple
archived claims about the same literal phrase retain separate provenance records
and can ground a single account fact. The import preserves the producer's
epistemic status and its selected wording.
[Worked example](local-evidence.md#trace-a-summary-through-its-premises)
