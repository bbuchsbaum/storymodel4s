# From words to recording windows

A saved feature table lets you ask which words occurred in a recording window, what
their measured values were, and which recall details began there. Reproduce the synthetic
Sherlock example from the port directory with the installed package.

```sh
python examples/feature_windows.py data/word-example
cd data/word-example
storymodel feature-windows analysis-1.json timed-recall-1-query.json norms.json --output measured.json
storymodel verify-feature-windows analysis-1.json timed-recall-1-query.json norms.json measured.json
```

The Python entry point is `feature_windows(plan, query, lexicon)` in
`storymodel.feature_windows`. Supply a `RecordingQuery` and a `Lexicon` with a name,
units and finite scalar entries. The table records the replay digest, query, lexicon,
original UTF-16 word spans, occurrence IDs, observed recording ticks and individual scores.
The method counts Unicode code points in the lexical form. Its lexicon lookup uses the
project's simple lowercase normalization. A changed norm changes the lexicon identity.
Canonicalizing the lookup keys permits table reuse across input orderings.

Each recording window is half open. Its mean uses only measured lexical occurrences.
The two counts next to each mean tell how many eligible words were measured and how many
lacked a value. Missing timing and measured onsets outside the selected windows have
their own occurrence lists. Details appear in the window containing their unit's first
lexical onset. The full detail rows retain joint, alternative and unresolved reference
information.

| Window in the example | Word | Mean length | Mean synthetic score | Scored / eligible | Detail onsets |
|---|---|---:|---:|---:|---:|
| [100,108) | AA | 2 | 0 | 1 / 1 | 1 |
| [108,116) | BB | 2 | unavailable | 0 / 1 | 0 |

Both source-scene and measured-unit summaries use the same two reducers. Source-scene
values describe the **annotation text** of the member rows. A measured-unit summary
covers that unit's words with known onsets inside its declared interval. Neither
mean assigns duration to a point observation.

Open the generated `feature-windows-1.json` with the file picker in the React workbench
(`cd port/web && npm run dev` from the repository root). Choose Recording windows,
Recall details, or Unplaced words. The workbench also reads saved analysis replays.
Files are read locally and the displayed scores come from Python.

The Scala behavioral references are `features/measure.scala` (TokenLength and LexiconTable),
`MeasureSuite` and `WindowSuite`. This Python profile uses lexical occurrences as the
eligible population. Nonlexical punctuation is outside that population. Additional feature
spaces, smoothing kernels, derivation tracking and the full eligibility ledger remain open.

For a supplied sequence of surface forms, `LexicalLedger` also computes whole-sequence
type frequency. Use `LexicalLedger.from_text(text)` to tokenize a string, or pass observed
forms directly. For example, `LexicalLedger(("AA", "aa", "_", "BB"))` gives frequencies
`[2, 2, None, 1]` when queried by occurrence index. The underscore is ineligible. With
a lexicon containing only `aa: 0`, both occurrences of AA have a measured value of zero
and BB is an eligible word with a missing norm. The input sequence defines the population
for the frequency count. [Scala measurement fixture](../evidence/lexical-parity/README.md)

## Caption evidence and alignment

The same synthetic example saves a separate `captions.json` and a decoded alignment.
Run `storymodel caption-alignment analysis-1.json captions.json --output aligned.json`.
The sidecar names source occurrences and binds the source account digest. Supply a blend
between 0 and 1 to choose the contribution of the stemmed caption distance to the lexical
distance. The existing inference pipeline uses the resulting local costs. Inspect the
retrieved candidates first, then caption scores and local rankings, then the decoded
sequence. This ordering lets a researcher distinguish a target excluded by the retrieval
budget from a retrieved target that scored poorly.

A decode covers one recall document. Units are sorted by their start in that transcript.
Selecting units from multiple documents or with tied starts raises a validation error.

### Captions on the film clock

The Sherlock example also writes `native-captions.json`. Each observation names a physical
stream, a half-open interval in native ticks and its caption text. The two observations in the
example both start at zero. The first runs to tick 25000 in part one, the second to tick 12500
in part two. Run the same command with the timed declarations:

```sh
storymodel caption-alignment analysis-1.json native-captions.json --output localized.json
```

The decoder replays the source intake, projects each annotation row through its recorded
clock repair, and resolves its account ID through the construction receipt. A caption must
have exactly one row with the same physical stream and interval. It can be absent from a row.
Partial overlaps, duplicate assignments, and targets containing explicit points cannot
establish a match. A state mentioned somewhere in the row has no separate timing from this
procedure. The v2 result lists the matched row IDs in caption input order, including those
outside the retrieved candidates. Existing target-keyed declarations still produce v1 results.

The Scala reference is `CaptionScoring.Session.of`. This path accepts decoded native timing
on a prepared Sherlock source. Raw frame/package verification, decoding subtitle files and
cross-edition synchronization remain open. [Shared coordinate cases](../evidence/caption-parity/cases.json)

## A second study

From the port directory, run `python examples/friends_workflow.py data/friends-example`
and open `data/friends-example/analysis-result.json` in the workbench. This example starts
with synthetic, decoded study rows. It preserves both storyboard segmentations, the selected
source scale, and the original and presentation times. A reported whole-recall duration
has its own field. The example carries the recall transcript through to a saved analysis
without manufacturing word-level measurements.

Open `data/friends-example/prepared.json` to see the crosswalk from MoreEMs (56-event
scale) to NarrComb (52-event scale). It uses presentation time. For each MoreEMs event
the artifact lists candidates within five seconds by default, then identifies the nearest
one when unique. In the synthetic example the event at 5 seconds falls halfway between
the events at 0 and 10. Both candidates remain visible and the target stays unset.
This deliberately improves on picking the first tied row. Several MoreEMs events
can share a NarrComb target. The stored source identity includes the selected scale and
its decoded rows, so a correction to the original clock remains traceable even when the
annotation text stays the same.

The Scala reference is `corpus-intake/.../FriendsIntake.scala`. Workbook parsing, full
workbook qualification and participant-data admission are separate pieces of the corpus
workflow. Raw study data is unnecessary for the synthetic exercise.

## Sliding windows over a document

Use `surface_windows` to ask how a lexical feature changes over the words of a source
edition or recall transcript. Select the document by its account ID. The same function
computes both the raw token track and its window summaries.

```python
from storymodel.accounts import make_account
from storymodel.feature_windows import Lexicon
from storymodel.model import Document
from storymodel.surface_windows import SurfaceWindowSpec, surface_windows

doc = Document.create("window-control", "recall", "AA . BB AA")
account = make_account((doc,), export_permission="allowed")
spec = SurfaceWindowSpec(
    document=doc.id, measure="lexicon",
    lexicon=Lexicon(name="control", units="rating", entries={"aa": 0.0}),
    width=2, step=1, min_coverage=0.5,
)
track = surface_windows(account, spec)
for row in track.windows:
    print(row.support.slice(doc.text), row.observed, row.eligible, row.value)
```

The first window covers `AA . BB`. One of its two eligible words has a rating, so the
mean is 0.0. Increasing the coverage threshold to 0.75 withholds that mean. The
second window covers `BB AA`; the third contains only the last `AA`. Punctuation inside
a lexical window remains part of its UTF-16 text support.

- **Axis.** Width and step count lexical occurrences by default. Set `basis="all-tokens"`
  to count punctuation too, or `basis="sentences"` to advance by whole sentences.
  All three built-in measures use lexical tokens as their eligible
  population. `length` counts Unicode code points, `type-frequency` counts a normalized
  form across this document, and `lexicon` reads the supplied table.
- **Edges.** `keep-partial` emits shortened trailing windows, `drop-partial` omits them,
  and `pad` reports the number of absent positions. Only actual occurrences enter coverage.
  Half-open token indices select the corresponding raw observations in `track.samples`.
- **Reduction.** Choose `sum`, `mean`, `maximum`, population `variance`, or least-squares
  `slope` per surface token position. Missing observations retain their positions.
  `observed` and `eligible` give the coverage denominator explicitly. A window can be
  `ineligible`, `all-missing`, `below-coverage`, or have too few positions for slope.
  `fail_on_missing=True` rejects a derivation if any emitted window contains an eligible
  missing value. An unrepresentable scalar has a distinct status.
- **Replay.** Save the account and recipe with `account.model_dump_json()` and
  `spec.model_dump_json()`. Run `storymodel surface-windows account.json spec.json --output track.json`,
  then `storymodel verify-surface-windows account.json spec.json track.json`. The track
  includes the exact recipe, account digest, token spans, measurements and window results.

## Windows over supplied token measurements

Two occurrences of the same word can have different measurements. Give each reading the
exact UTF-16 span of its token in the named document. The example below uses a synthetic
provider record whose columns are start, end, rating and weight.

```python
import json
from hashlib import sha256

from storymodel.accounts import make_account
from storymodel.model import Document, Span
from storymodel.surface_windows import (
    MeasuredWindowSpec, TokenFeatureTrack, TokenMeasurement, surface_windows,
)

doc = Document.create("rating-session", "recall", "AA AA")
account = make_account((doc,), export_permission="allowed")
raw = b"[[0,2,1,1],[3,5,3,3]]"
track = TokenFeatureTrack(
    document=doc.id, name="rating", units="points", producer="ratings-demo/v1",
    receipt_sha256=sha256(raw).hexdigest(),
    observations=tuple(
        TokenMeasurement(span=Span(start=a, end=b), status="observed", value=v, weight=w)
        for a, b, v, w in json.loads(raw)
    ),
)
spec = MeasuredWindowSpec(track=track, width=2, step=2, reducer="weighted-mean")
result = surface_windows(account, spec)
row = result.windows[0]
assert (row.observed, row.eligible, row.value) == (2, 2, 2.5)
```

The track records the producer and its receipt digest. Reversing the input observations
preserves the track ID. Changing either rating, its position, or the receipt changes that
ID. Duplicate spans and spans that split or combine tokens are rejected. The calculation
consumes supplied readings offline. The caller can verify the named receipt against its
original bytes.

`basis` controls where windows begin and end. `eligibility` controls which tokens
inside those bounds may contribute. Each defaults to `lexical-tokens` and can independently
be set to `all-tokens`. An observed punctuation score inside a lexical window can therefore
contribute when the measurement applies to all tokens. The recipe retains the original
provider observation even when the selected eligibility rule excludes it.

| Effective outcome | Coverage and reduction |
|---|---|
| Observed | Counts as observed and eligible. An omitted weight defaults to one. |
| Missing | Counts as eligible. A supplied missing reason is retained. An absent reading has reason `unsupplied`. |
| Ineligible or excluded by policy | Contributes neither an observation nor an eligible position. |

Only `weighted-mean` uses the supplied weights. An observed zero weight still counts toward
coverage. When the observed weights sum to zero the value is unavailable with status
`zero-total-weight`. Save the account and recipe and use the same `surface-windows` and
`verify-surface-windows` commands as for built-in measures. The v2 result includes the
input track, effective sample outcomes, and window summaries.

## Features of graph evidence

To summarize a claim, select its ID in the account. `evidence_features` resolves the
citations of events, states, units and recall details. This example scores a recall event
whose two citations are separated by two other words.

```python
from storymodel.accounts import make_account
from storymodel.evidence_features import EvidenceFeatureSpec, evidence_features
from storymodel.feature_windows import Lexicon
from storymodel.model import Context, Document, Event, Span, Support

doc = Document.create("evidence-control", "recall", "AA BB CC DD")
context = Context(side="recall", kind="narrated")
citation = Support(document=doc.id, spans=(Span(start=0, end=2), Span(start=9, end=11)))
claim = Event(side="recall", context=context.id, predicate="P", evidence=(citation,))
account = make_account((doc,), events=(claim,), export_permission="allowed")
ratings = Lexicon(name="control", units="points", entries={"aa": 2, "bb": 100, "dd": 8})
spec = EvidenceFeatureSpec(
    document=doc.id, targets=(claim.id,), measure=ratings, reducer="slope",
)
result = evidence_features(account, spec)
row = result.rows[0]
assert row.token_ranges == ((0, 1), (3, 4))
assert (row.observed, row.eligible, row.value) == (2, 2, 2.0)
```

Only AA and DD overlap the citations. Their ratings rise from 2 to 8 across three
document-token positions, giving a slope of 2 points per position. BB's high rating and
CC's missing rating have no effect. Even partial overlap selects a whole token, and a token
covered by several citations contributes once to that target. Each row retains the original
UTF-16 citations and the half-open ranges into `result.samples`.

Pass an occurrence-bound `TokenFeatureTrack` as `measure` for externally supplied values,
or use `"length"` or `"type-frequency"` for built-in measures. The same reduction and
coverage rules apply as for windows. A whitespace-only citation has status
`no-overlapping-tokens`. A citation covering only ineligible tokens has status `ineligible`.
Each selected target must cite textual evidence entirely within the selected document.

The rows follow the order of `targets`. Each is a separate summary, so overlapping claims
can both cite the same token. To export and replay the result, save the account and recipe
and run the two commands below.

```sh
storymodel evidence-features account.json spec.json --output features.json
storymodel verify-evidence-features account.json spec.json features.json
```

To characterize the propositions in an existing `proposition_reference` result, use its
recall account and check that the account digest matches `placement.recall_sha256`.
For one utterance, set `targets=tuple(c.situation for c in placement.units[0].claims)`.
Each feature row then joins to the corresponding reference by the situation ID and retains
the same citations. With the two-proposition example and a synthetic norm of 2 for PP and
8 for QQ, each claim had one measured word in three eligible words. Their means were 2
and 8 even though both claims belonged to the same utterance.

## Windows over ordered narrative units

Use `narrative_windows` to ask how a measurement changes across a sequence of
situations, scenes, annotation rows, recall units or details. Supply occurrences of
one family in the order the analysis calls for. For example, three situations below
cite AA and CC, CC and DD, and BB respectively.

```python
from storymodel.accounts import make_account
from storymodel.feature_windows import Lexicon
from storymodel.model import Context, Document, Event, Span, Support
from storymodel.narrative_windows import NarrativeKernel, NarrativeWindowSpec, narrative_windows

doc = Document.create("ordered-control", "source", "AA BB CC DD")
context = Context(side="source", kind="narrated")
words = [Span(start=i, end=i + 2) for i in (0, 3, 6, 9)]
situations = tuple(
    Event(side="source", context=context.id, predicate=name,
          evidence=(Support(document=doc.id, spans=tuple(words[i] for i in cited)),))
    for name, cited in [("A", (0, 2)), ("B", (2, 3)), ("C", (1,))]
)
account = make_account((doc,), events=situations, export_permission="allowed")
ratings = Lexicon(name="control", units="points", entries={"aa": 2, "bb": 11, "cc": 7, "dd": 9})
spec = NarrativeWindowSpec(
    document=doc.id, family="situation", targets=tuple(s.id for s in situations),
    measure=ratings, half_width=1, kernel=NarrativeKernel(shape="triangular", bandwidth=2),
)
result = narrative_windows(account, spec)
middle = result.rows[1]
assert (middle.observed, middle.eligible, middle.value) == (4, 4, 7.5)
assert result.spans_for(middle.target) == tuple(words)
```

The center situation supplies CC and DD with weight 1. Its neighbors supply AA and BB
with weight ½. CC counts once at distance zero, so the weighted mean is
`(7 + 9 + 0.5 * (2 + 11)) / 3`. At the start and end, the window clips to the supplied
order. Each row identifies the slice of contributing members and the deduplicated token
ranges. For kernel means, `distance_runs` gives the nearest citing member's distance
for each covered range. The `members` table retains each occurrence's original citations.

Omit the kernel for the ordinary scalar reducers. Slope uses document token positions.
With a kernel, bandwidth is measured in member positions. Zero pools all observations
tied at the nearest observed distance. A rectangular kernel includes the boundary and
a positive-width triangular kernel gives it weight zero. Coverage is assessed on the
eligible tokens of the whole window before applying weights. A compact kernel with no
positive observed weight reports `outside-kernel-support`. Gaussian weights are
scaled relative to the nearest observed distance, including for very narrow bandwidths.

```sh
storymodel narrative-windows account.json spec.json --output windows.json
storymodel verify-narrative-windows account.json spec.json windows.json
```

## Measure each sentence or group of sentences

Use `basis="sentences"` in the existing `surface_windows` workflow. A width of one
gives a measurement for each sentence in document order. A larger width pools the
underlying tokens, so longer sentences can contribute more observations.

```python
from storymodel.accounts import make_account
from storymodel.model import Document
from storymodel.surface_windows import SurfaceWindowSpec, surface_windows

doc = Document.create("sentence-control", "source", "AA! BB CCCC?\n\n...")
account = make_account((doc,), export_permission="allowed")
spec = SurfaceWindowSpec(document=doc.id, basis="sentences", width=2, step=2, edge="pad")
result = surface_windows(account, spec)
first, last = result.windows
assert first.support.slice(doc.text) == "AA! BB CCCC?"
assert (first.observed, first.eligible, first.value) == (3, 3, 8 / 3)
assert (last.padding, last.eligible, last.status, last.value) == (1, 0, "ineligible", None)
```

Width, step, and padding count sentences. Coverage counts eligible token occurrences,
and slope uses original token positions. Padding contributes no observations. A
punctuation-only sentence occupies a position even when it has no lexical reading.
For a supplied `TokenFeatureTrack`, pass `basis="sentences"` to `MeasuredWindowSpec`
and choose whether punctuation is eligible with its separate `eligibility` field.

Sentence boundaries use the deterministic splitter also used by recall intake,
including its abbreviation and bracket rules. Each row gives the half-open document
token range and exact UTF-16 text support. To join a width-one row to another
annotation, use the document ID and support. Repeated sentence text has different
occurrence coordinates. The existing `surface-windows` and `verify-surface-windows`
commands accept these recipes.

## Smooth measurements by distance in tokens

Pass a `Kernel` as the reducer to `surface_windows`. The basis chooses the window
endpoints. The kernel measures distance from the midpoint of the first and last
actual token ordinals inside those endpoints. This applies to token, lexical and
sentence windows. Punctuation occupies a position even if the measurement excludes
it, and padding contributes neither positions nor readings.

```python
from storymodel.accounts import make_account
from storymodel.feature_reduction import Kernel
from storymodel.feature_windows import Lexicon
from storymodel.model import Document
from storymodel.surface_windows import SurfaceWindowSpec, surface_windows

doc = Document.create("token-kernel", "source", "AA BB CC DD")
account = make_account((doc,), export_permission="allowed")
ratings = Lexicon(name="control", units="points", entries={"aa": 50, "bb": 3, "cc": 9, "dd": 90})
spec = SurfaceWindowSpec(
    document=doc.id, width=4, measure="lexicon", lexicon=ratings,
    reducer=Kernel(shape="triangular", bandwidth=1),
)
row = surface_windows(account, spec).windows[0]
assert (row.observed, row.eligible, row.value) == (4, 4, 6)
```

BB and CC are each half a token from the center. AA and DD are outside this kernel.
All four readings contribute to the coverage check, then BB and CC receive equal
weight. A rectangular kernel includes its boundary. A triangular kernel assigns
zero at a positive bandwidth's boundary. Both report `outside-kernel-support` when
all observed readings fall outside their positive weights. Zero bandwidth pools the
nearest observed readings, including ties. Gaussian weights are relative to the
nearest observed distance to preserve support at narrow bandwidths.

The same reducer works on a `MeasuredWindowSpec`. Distance determines the kernel
weights independently of provider-supplied observation weights. Use the existing
`surface-windows` and `verify-surface-windows` commands to export and replay
either kind of recipe.

## Trace a measurement to its inputs

Suppose a norm table changes. The sentence mean and sliding-window mean below
both read that table. The token-length mean uses the same document and remains
independent of the table.

```python
from storymodel.accounts import make_account
from storymodel.feature_lineage import FeatureLineageRequest, feature_lineage
from storymodel.feature_windows import Lexicon
from storymodel.model import Document
from storymodel.surface_windows import SurfaceWindowSpec

doc = Document.create("lineage-control", "source", "AA! BB CCCC?")
account = make_account((doc,), export_permission="allowed")
norm = Lexicon(name="rating", units="points", entries={"aa": 1, "bb": 5, "cccc": 8})
sentence = SurfaceWindowSpec(document=doc.id, basis="sentences", width=1,
                             measure="lexicon", lexicon=norm)
sliding = SurfaceWindowSpec(document=doc.id, width=2, measure="lexicon", lexicon=norm)
length = SurfaceWindowSpec(document=doc.id, basis="sentences", width=1)

request = FeatureLineageRequest(specs=(sentence, sliding, length))
lineage = feature_lineage(account, request)
index = lineage.dependencies()
affected = index.stale_descendants(norm.id)
assert [out.measurement in affected for out in lineage.outputs] == [True, True, False]
assert doc.id in index.ancestors(lineage.outputs[0].measurement)
```

Each output links a recipe, a measurement, and the SHA-256 of the exact JSON
file written by its ordinary feature command, including the final newline. The lineage runs the requested
computations. It accepts the existing built-in and measured surface-window,
graph-evidence, and narrative-window recipes, and shares matching token readings
across reductions. Repeated recipes retain their requested output positions.
The graph stores identifiers and dependency edges. The original feature artifacts
carry the readings, citations and estimates.

Use `inputs_of` for direct inputs, `ancestors` for the full upstream set, and
`stale_descendants` for downstream computations to reconsider. A dependency
identifies a reason to recheck the result. The numerical value can stay the same.
For supplied tracks, `"receipt:" + track.receipt_sha256` traces the producer's
declared receipt through the track and its reductions. A misspelled key raises
an error. To query an independently declared graph, pass `DependencyIndex` a
mapping from each key to its direct inputs and include each raw key with an
empty collection.

The measurement identity includes the recipe, realized readings, output and
versioned computation. The saved feature artifact also binds the whole account.
Adding an unrelated document can change the artifact digest while preserving
the measurement identity. To verify a saved lineage, recompute against the
original account and request using `verify_feature_lineage(account, request, lineage)`
or the CLI. Each recipe in a serialized request carries its own `schema_version`.

```sh
storymodel feature-lineage account.json request.json --output lineage.json
storymodel verify-feature-lineage account.json request.json lineage.json
```

## Score sentence boundaries and audit feature reuse

Suppose a downstream analysis asks whether ratings change across inferred event
boundaries. If those same ratings helped choose the boundaries, the result can
partly reflect the selection rule. Score each adjacent sentence gap, inspect its
contributing features, and rerun the rule with the rating withheld.

```python
from storymodel.accounts import make_account
from storymodel.boundary_scores import (
    BoundaryLevel, BoundaryRequest, SentenceChange, SignalWeight, boundary_scores,
)
from storymodel.feature_windows import Lexicon
from storymodel.model import Document
from storymodel.surface_windows import SurfaceWindowSpec

doc = Document.create("boundary-example", "source", "AA! BBBB? CC.")
account = make_account((doc,), export_permission="allowed")
rating = Lexicon(name="rating", units="points", entries={"aa": 1, "bbbb": 4, "cc": 4})
length = SurfaceWindowSpec(document=doc.id, basis="sentences", width=1)
rated = SurfaceWindowSpec(document=doc.id, basis="sentences", width=1,
                          measure="lexicon", lexicon=rating)
request = BoundaryRequest(
    document=doc.id, stage="event-induction", analysis=(rating.id,),
    channels=(SentenceChange(signal="affect", recipe=rated),
              SentenceChange(signal="discourse-cue", recipe=length)),
    levels=(BoundaryLevel(level=1, weights=(SignalWeight(signal="affect", weight=2),
                                            SignalWeight(signal="discourse-cue", weight=1))),),
)
result = boundary_scores(account, request)
assert [g.scores[0].raw_score for g in result.gaps] == [8.0, 2.0]
assert result.gaps[0].scores[0].overlaps[0].analysis == rating.id
held_out = boundary_scores(account, request.model_copy(update={"withheld": (rating.id,)}))
assert [g.scores[0].raw_score for g in held_out.gaps] == [2.0, 2.0]
assert all(g.scores[0].overlaps == () for g in held_out.gaps)
```

Each gap retains both UTF-16 sentence spans. A computed channel uses the absolute
change in its sentence measurement. A supplied channel accepts signed readings
keyed to the same pair of spans, with a producer receipt and declared upstream
feature IDs. Use `reference_features` to make additional measurement recipes
available for comparison. Reuse warnings cover the declared scientific ancestry.
Two measures taken on the same text can have independent feature inputs.

The level score is the unnormalized sum of available readings times their signed
weights. Missing readings and withheld or zero-weight channels contribute nothing.
If none can contribute, the score is absent. An observed zero with a nonzero
coefficient still counts as feature use. Withholding any shared scientific input
removes the whole affected channel. Raw readings remain inspectable. These scores
can support a later segmentation decision and carry no probability interpretation.

```sh
storymodel boundary-scores account.json request.json --output scores.json
storymodel verify-boundary-scores account.json request.json scores.json
```
