# From interview turns to a participant recall account

Start with a transcript and an independently supplied turn annotation. Select the participant whose speech should enter analysis. The result contains ordinary recall units anchored to the full transcript, the turn and prompt context of each unit, excluded utterances with reasons, and coverage of supplied audio timing.

From `port/` with the package installed, run the synthetic example in a new directory. It uses abstract tokens and CRLF line endings. Its two participant responses feed the existing account alignment method.

```sh
python examples/interview_workflow.py data/interview-example
storymodel prepare-interview data/interview-example/protocol.json data/interview-example/transcript.txt P --output data/interview-example/result.json
storymodel verify-interview data/interview-example/protocol.json data/interview-example/transcript.txt P data/interview-example/result.json
storymodel prepare-interview data/interview-example/protocol.json data/interview-example/transcript.txt P --account-only --output data/interview-example/participant.json
storymodel verify-account-inference data/interview-example/source.json data/interview-example/participant.json data/interview-example/spec.json data/interview-example/inference.json
```

The Python entry point is `prepare_interview(protocol, transcript_bytes, participant)` in `storymodel.interview`. Its `account` field can be passed directly to `infer_accounts`. The account contains the **complete canonical transcript**, including interviewer speech. Participant selection controls unit membership. Exporting the account or result requires a grant covering the full transcript. Keep transcript text and protocol files from studies under ignored `data/`.

## Declare turns and probes

`InterviewProtocol` binds the raw UTF-8 file’s SHA-256 and document key. The reader applies the existing StorySource canonicalization, including its line-ending rules. Declare all turn spans as half-open UTF-16 offsets in that **canonical** text. Turns must be ordered, have unique IDs and name declared speakers. One turn can have several spans. Adjacent spans form a contiguous region. An annotated gap remains outside the turn even when both sides belong to the same speaker.

A probe is delivered by an interviewer turn. Its kind, general or specific, establishes the corresponding phase. An explicit phase persists until the next declared change. Standard phases advance from free recall to general and specific probing, with structured custom labels available for subsequent protocol phases. Each participant unit records the latest delivered probe. Its separate `answer_to` field identifies an earlier probe when that link was explicitly supplied. Proximity alone supplies no answer link.

## Choose the unit boundary

With the default `boundary="turn"`, Python runs the existing recall clause splitter independently within each contiguous turn region and each gap. Inspect `excluded` for occurrences attributed to the interviewer, another participant, another role, or nobody. Punctuation and whitespace handling follow the recall splitter. An excluded span identifies an utterance on the transcript, rather than a character-by-character coverage mask.

With `boundary="transcript"`, Python first segments the complete transcript. A clause is admitted only if its entire span lies in one contiguous region of the selected participant. A clause spanning several turns is marked `cross-turn`. A clause crossing an unassigned gap into or out of a single turn is marked `partial-turn`. Select this policy on both prepare and verify commands with `--boundary transcript`. [Scala comparison](../evidence/interview-turns/README.md)

Turn audio is optional and uses milliseconds on one interview recording clock. `timing.observed_ms` is the duration of the union of supplied intervals for the selected participant, counting overlapping time once. `total_ms` is available when all of that participant’s turns have timing and at least one turn exists. A supplied point interval contributes zero milliseconds. An unmeasured turn leaves total duration unknown. Duration covers annotated turn intervals, which can include pauses.

## Score supplied detail placements

Starting with the example above, admit four supported details and score them under two repetition policies. Run the commands from `port/` with the package installed.

```sh
interview=data/interview-example
scores=data/interview-scoring
python examples/interview_scoring.py "$interview" "$scores"
storymodel score-interview "$interview/protocol.json" "$interview/transcript.txt" P \
  "$scores/account.json" "$scores/assessments.json" --output "$scores/counted.json"
storymodel verify-interview-scores "$interview/protocol.json" "$interview/transcript.txt" P \
  "$scores/account.json" "$scores/assessments.json" "$scores/scores.json" \
  --policy "$scores/ignore-repetitions.json"
```

Use `InterviewAssessments.bind` to record a supplied interpretation of a specific prepared interview and enriched account. Each detail has an observed count mass or a missing value with an optional reason, relative weights over possible memory addresses, and relative weights over facets. Supply the scope of each referenced episode. Repetitions cite a detail whose supported text starts earlier in the same interview. These inputs can come from a manual annotation. Episode induction is a separate capability.

`score_interview` replays participant selection and joins every assessment to exactly one admitted detail. The resulting unit list preserves inventory status, including failed and empty units. Phase comes from the owning turn. The default output includes a pooled sheet and a sheet for each represented participant phase, even when that phase has no assessed details. Use `ScorePolicy(phase_handling="pooled")` for pooled scores alone.

For each observed detail the scorer normalizes the two weight distributions separately. Within a target episode it multiplies the target share by the facet share to allocate count mass. The five internal columns cover event, place, time, perception and thought/emotion. The other columns cover external events, semantic details, repetitions and other content. Expected counts retain a common calibration model name only when supplied for all assessments in that sheet. Otherwise they are raw weighted counts. The low bound sums the category’s contributions where it was modal. The high bound sums the placed mass of every detail that could enter the category. These bounds describe routing ambiguity. Whole counts use half-up rounding per category by default. The alternative modal policy gives each positive, placed detail one vote in its most heavily weighted category.

In the example, three of four details have observed counts. Ignoring repetitions leaves 1.5 counts assigned to categories, 0.5 unresolved and 1 excluded. The internal ratio is 0.5 / 1.5, or one third. Counting repetitions adds one external count to that denominator and changes the ratio to 0.2. A zero denominator yields JSON `null`. Both CLI commands check the transcript and detail-account export grants. Verification recomputes the full sheet from the original inputs. [JVM comparisons and inputs](../evidence/interview-scoring/RERUN.md)

## Profile participant responses

The same placements can answer a different question. How many participant responses contain evidence about the target episode, regardless of how finely each response was divided into details? The scoring example writes `unit-profile.json`. To reproduce it from the input files above, run

```sh
storymodel profile-interview "$interview/protocol.json" "$interview/transcript.txt" P \
  "$scores/account.json" "$scores/assessments.json" --output "$scores/profile-replay.json"
storymodel verify-interview-profile "$interview/protocol.json" "$interview/transcript.txt" P \
  "$scores/account.json" "$scores/assessments.json" "$scores/unit-profile.json"
```

Use `profile_interview` in `storymodel.interview_profile` for the same computation in Python. A response qualifies for a class when at least one of its details assigns half or more of its address weight to that class. Weights for addresses in the same class are summed **within each detail**. Multiple qualifying details still count as one unit. A response can qualify for several classes. A supplied address can establish membership even when the detail’s count mass is missing. Each entry in `units` names the contributing detail IDs, the phase, the preceding prompt and the inventory status.

| Measure | Numerator | Denominator |
|---|---|---|
| Event purity | Target units | Target units + other-specific units, counting dual membership in both arms |
| Semanticization | Units with general or personal knowledge, or repeated/categoric episode placement | Assessed units |
| Other-event drift | Other-specific units | Assessed units |
| Redundancy | Units with a repetition placement | Assessed units |
| Post-free-recall target share (Scala probe gain) | Target units in any later protocol phase | All target units |
| Post-probe target share | Target units following a recorded interviewer probe | All target units |
| Episodic density | Target units | Participant words or seconds, as named |

An assessed unit has at least one detail with a supplied placement, including an entirely unresolved one. The profile reports both assessed units and all participant units. Missing assessments, empty inventories and failed inventories remain visible on their individual units. A later phase can be declared without a recorded probe. Both prompt measures describe timing in the protocol. A causal effect of prompting would require a separate study design.

The word denominator counts complete surface tokens containing a letter or decimal digit, supported continuously within one turn of the selected speaker. It includes that speaker’s words even if the chosen recall boundary excludes their clause. Participant seconds come from the union of the speaker’s timed turn intervals. A partial timing record preserves observed milliseconds and leaves the per-second rate unavailable. Empty denominators and a population with no assessed units yield JSON `null`. [Pinned JVM profile inputs and outputs](../evidence/interview-unit-profile/RERUN.md)

## Measure situation structure

A single response can describe several situations. Supply a structural reading for each admitted detail to identify the situations it describes, the relationships it states, or the reason an interpretation is missing. The profile includes a detail in the target graph when at least half of **that detail’s** address weight points to the target episode. Its count mass can be missing. The separate `target_mass` sums observed count mass times target share across all assessments, including shares below half. When every count is missing, this sum is unavailable.

Run the example after creating `data/interview-example` above. It creates four supported details, three recall events and an evidenced ordering claim.

```sh
interview=data/interview-example
structure=data/interview-structure
python examples/interview_structure.py "$interview" "$structure"
storymodel profile-interview "$interview/protocol.json" "$interview/transcript.txt" P \
  "$structure/account.json" "$structure/assessments.json" --structure "$structure/readings.json" \
  --output "$structure/profile-replay.json"
storymodel verify-interview-profile "$interview/protocol.json" "$interview/transcript.txt" P \
  "$structure/account.json" "$structure/assessments.json" "$structure/profile.json" \
  --structure "$structure/readings.json"
```

In Python, use `StructuralReadings.bind` and `profile_interview_structure` in `storymodel.interview_structure`. The readings name an annotation origin and pin the enriched recall account. A situation reading names an admitted recall event or state whose evidence covers the detail. A temporal or causal link cites an account claim covering the detail, retaining its direction and identity. A supplied elaboration cites two distinct situations in the same context, each supported at the detail. The graph includes only relationships cited by qualifying details. Explicit and human-adjudicated determinate temporal claims with direct support are eligible.

| Output | Interpretation |
|---|---|
| Spatiotemporal anchoring | Number of distinct situations with at least one observed time, place or movement anchor. The example’s two anchors describe one situation. The result is unavailable if no anchor was identified. |
| Relational integration | Fraction of observed target situations that occur at either end of a qualifying relation. The example links two of three situations, giving 2/3. |
| Fragmentation | Fraction of observed target situations outside the largest weakly connected component. Isolated situations each form a component of size one. The example has component sizes two and one, giving 1/3. |
| Perceptual profile | Within each modality, count distinct situations plus distinct response units for perceptual details with nonsituational content. |
| Mental-state profile | Within each state kind, count distinct target responses supplying it. Several thoughts in one response count once. |

For a perceptual reading, an explicit `situation: null` means the annotator identified nonsituational perceptual content. It counts once per response for that modality, even when the account groups several details under one event. Use an `unassessed` reading if the content is unknown. A supplied situation ID instead counts once per situation for that modality.

Each component lists its member IDs. The source and target of each edge, its supporting detail, and the detail IDs behind each anchor remain inspectable. Graph fractions are conditional on the observed target situations and are unavailable for an empty graph. `unassessed` records target details with a missing structural interpretation. A `no-situation` reading records an assessed detail with nonsituational content. The profile does not estimate an interview’s true fragmentation from missing readings. [JVM inputs and outputs](../evidence/interview-structure/RERUN.md)

## Profile experiential evidence

A participant may explicitly rate reliving, vividness or confidence. Those reports and the language used in the interview answer different questions. The experience profile preserves the reports in their original scales and measures two language cues over the participant’s responses. It needs a protocol and transcript. You can use it before extracting details or assigning episodes.

From `port/`, run the supplied-coding example on the synthetic interview prepared above.

```sh
interview=data/interview-example
experience=data/interview-experience
python examples/interview_phenomenology.py "$interview" "$experience"
storymodel verify-interview-experience "$interview/protocol.json" "$interview/transcript.txt" P \
  "$experience/readings.json" "$experience/profile.json"
storymodel scan-interview-cues "$interview/protocol.json" "$interview/transcript.txt" P \
  --output "$experience/lexical.json"
storymodel profile-interview-experience "$interview/protocol.json" "$interview/transcript.txt" P \
  "$experience/lexical.json" --output "$experience/lexical-profile.json"
```

**Supplied coding.** Use `ExperientialReadings.bind` to attach a `UnitCues` record to a selected response. Record the UTF-16 span of each first-person cue and each identified source statement. The source vocabulary includes direct memory, inference, hearsay, photo, diary, family story, rehearsal and explicitly unknown source. Supply `source_kinds` if your coding protocol searches a subset. A response mentioning a photo twice counts once for photo. A response mentioning a photo and hearsay counts once for each kind and once toward the overall source-cue rate.

Each strand has its own denominator. An empty array means the response was checked for that strand and no cue was found. A null field means unchecked. An omitted response remains in the eligible population. In the supplied example, one of two responses has a first-person cue. Only one response was checked for source statements, and it contains one. The two rates are therefore 1/2 and 1/1. The participant’s explicit reliving rating remains zero.

**Participant reports.** `ReportedRating` records a finite value, a scale name and a source such as a questionnaire item. Optional scale bounds are checked together. An optional `RatingCitation` must resolve to a span inside the identified response. An external form reference records the annotator’s provenance assertion. Replay checks the supplied artifact and transcript. `UnavailableRating` distinguishes a missing response from an inapplicable item and retains the reason. An omitted rating is unsupplied. No language cue generates a rating.

**English lexical scan.** `scan_interview_cues` applies the English expressions retained from Scala to every selected response. It keeps the exact spans of all matches, including several source kinds on the same response. The pinned JVM extractor returned hearsay alone for a response matching hearsay, photo and direct-memory expressions. Python retains all three and counts the response once. A cue must be a complete word or phrase within one response on the original transcript. The method identifier `english-cues/v1` and its three source kinds travel with the result. Its rates describe matched expressions: a mention of a picture can match even if the participant never used the picture to recall the event. Use supplied coding for an adjudicated interpretation. The scan and supplied profiles can cover different populations if an annotator left responses unchecked.

`profile_interview_experience` and `verify_interview_experience` rebuild participant ownership and check every citation. For a recorded lexical scan they also regenerate the matches. CLI export requires the protocol and readings to allow it. [Pinned Scala comparison](../evidence/interview-phenomenology/RERUN.md)

## Induce episode membership

Given a participant's transcript and supplied unit readings, `induce_episodes` answers two questions. Which responses appear to describe the same episode? Which episode best fits the interview cue? The seed is the episode the participant initially appears to describe. A later episode can outrank it as the target.

Run this example against the synthetic interview prepared above, with the package installed. Use a fresh output directory.

```sh
interview=data/interview-example
episodes=data/interview-episode-example
python examples/interview_induction.py "$interview" "$episodes"
storymodel induce-interview-episodes "$interview/protocol.json" "$interview/transcript.txt" P \
  "$episodes/readings.json" --output "$episodes/replayed.json"
storymodel verify-interview-episodes "$interview/protocol.json" "$interview/transcript.txt" P \
  "$episodes/readings.json" "$episodes/episodes.json"
```

Supply a discourse function for every response, using `not-assessed` when appropriate. Lemmas and participant, place and time identifiers come from the supplied proposition reading. Participant identifiers must resolve consistently across responses. Match features are case-sensitive. Transcript cues use English lexical rules. The algorithm checks the transcript digest, participant selection and segmentation against the saved readings. The output preserves each unit ID for lookup in the prepared interview.

An explicit other-episode marker opens a new cluster. From a digression, an explicit return takes precedence. Otherwise, a shared participant, place or time, or sufficient Jaccard overlap of lemma sets (default 0.15), establishes continuity with an earlier member. A match with both groups keeps both proposed placements and cites one witness from each. This unit contributes to neither group's subsequent continuity comparisons. Losing contact with both opens an unattached cluster. A discourse connective such as *then* alone does not signal a return. Submitted summaries can carry episode content. Source-monitoring, habitual and general-knowledge responses retain their classifications outside the episodic clusters.

The target ranking adds the cluster's share of episodic responses, the fraction of distinct cue words matched, a place/time anchor bonus of 0.2 and a seed bonus of 0.15. Prominence counts firmly assigned members in its numerator and includes ambiguous episodic responses in the denominator. Cue matching uses words longer than three Unicode characters from the cue and nominated event, looking for their first five characters at the start of a supplied lemma. Each candidate exposes these score components. Scores express a heuristic ordering. Equal leaders share first place and `target` is null. When there are no candidates, `leaders` is empty and `target` is also null. Lower-scoring candidates within the open alternative margin (default 0.25) appear in `alternatives`.

This command produces unit-level hypotheses. The detail-routing workflow below carries them into traditional scores. Semantic-distance continuity remains open. [Scala comparison](../evidence/interview-induction/RERUN.md)

## Score details under inferred episode hypotheses

Starting with the prepared interview, admitted detail account and episode readings from the examples above, run the installed CLI from `port/`. This example counts each admitted occurrence once.

```sh
interview=data/interview-example
scores=data/interview-scoring
episodes=data/interview-episode-example
storymodel route-interview-details "$interview/protocol.json" "$interview/transcript.txt" P \
  "$scores/account.json" "$episodes/readings.json" --count-admitted --output "$episodes/routing.json"
storymodel verify-interview-routing "$interview/protocol.json" "$interview/transcript.txt" P \
  "$scores/account.json" "$episodes/readings.json" --count-admitted "$episodes/routing.json"
```

Read `induction.placements` for the unit evidence, then `hypotheses` for the detail assessments and pooled and phase-specific scores conditional on each leading target. Each entry contains an ordinary `InterviewAssessments` record usable by `score_interview` or `profile_interview`. When two clusters tie, two sheets show how the choice affects the answer. Summing them would count the same details twice. With no candidate, a single target-free sheet can still score semantic or discourse material.

Use `--detail-weights FILE` for measured counts, missing counts, supplied facets or earlier-detail repetition references. Create the file with `InterviewDetailWeights.bind(account, origin=..., details=..., export_permission="allowed")` in `storymodel.interview_routing`. Key the dictionary by admitted detail ID. For example, `DetailWeight(count_mass=None, count_missing_reason="unrated")` records unavailable count evidence. Zero is an observed count. Pass `--policy FILE` to both commands to apply a different traditional scoring policy. The CLI checks the export grants of the protocol, account, episode readings and weights.

**Routing rule v1.** A firmly assigned target detail gives its episode a weight of 0.85. With close competitors, they share 0.045 equally and 0.105 stays unresolved. Without competitors, 0.15 stays unresolved. A firm other-episode placement gives 0.80 to that episode, 0.12 to the target and 0.08 to unresolved. A response continuous with both groups gives each 0.30 and leaves 0.40 unresolved. An unattached response gives its new cluster 0.45 and leaves 0.55 unresolved. These are heuristic shares. The output stores equivalent relative weights and labels its expectations as raw.

The method estimates episode addresses from the interview unit reading. The account's coarse address proposal remains available in the original account. A detail specifically coded as inference, repair or commentary gets its own discourse route. A supplied repetition reference must resolve to an earlier detail in the same interview. A detail marked as a repetition without an antecedent stays unresolved. Event and participant details default to the event facet, spatial details to place, temporal details to time, perceptual details to perception and mental details to thought/emotion. Dialogue, knowledge and discourse default to other. Attributes and relations require supplied facet weights because their coarse kind omits the subtype necessary to assign a facet. [Measured Scala distributions](../evidence/interview-routing/results.json)

## Detect repeated details

Add `--repetition-readings FILE` to the routing command to search earlier participant responses for antecedents. Start from the synthetic transcript, account and episode readings prepared above. The example supplies a predicate for both responses and records the two participant details as expressing the same fact.

```sh
interview=data/interview-example
scores=data/interview-scoring
episodes=data/interview-episode-example
python examples/interview_repetition.py "$interview" "$scores" "$episodes/repetition-readings.json"
storymodel route-interview-details "$interview/protocol.json" "$interview/transcript.txt" P \
  "$scores/account.json" "$episodes/readings.json" --count-admitted \
  --repetition-readings "$episodes/repetition-readings.json" --policy "$scores/ignore-repetitions.json" \
  --output "$episodes/repetition-scores.json"
storymodel verify-interview-routing "$interview/protocol.json" "$interview/transcript.txt" P \
  "$scores/account.json" "$episodes/readings.json" --count-admitted \
  --repetition-readings "$episodes/repetition-readings.json" --policy "$scores/ignore-repetitions.json" \
  "$episodes/repetition-scores.json"
```

The Python entry point is `route_interview_repetitions` in `storymodel.interview_repetition`. Its `decisions` identify each detail, the earlier occurrences considered for its reported match, the match basis and the numerator and denominator of the unit-level Jaccard overlap. Its `routing.hypotheses` contain the resulting assessments and score sheets. Explicitly supplied repetition links take precedence. They still require an earlier detail in the selected interview.

The search compares different responses with the same episodic classification, definite episode cluster, predicate, detail kind and situation reference. A linked recall event or state supplies its predicate. An unlinked detail needs a supplied unit predicate. The two nonempty lemma sets must overlap and reach the configured Jaccard threshold (default 0.6). An unassessed response or an ambiguous cluster supplies no automatic repetition link.

An accepted match needs one of three kinds of support.

- Matching supplied fact codes can identify a paraphrase. Each code denotes a particular proposition in this account. Use different codes for different assertions, including a change in polarity, referent or role.
- Matching wording and canonical support text can identify a repeated detail tied to the same recall event or state.
- A verbatim repeated response can identify the detail at the same relative span when the supplied participant, place and time features, phase and probe context also agree.

The search prefers these matches over surface-only candidates, then chooses the most recent qualifying earlier response. Multiple indistinguishable occurrences in that response retain their IDs and leave the detail unresolved. A surface-only match between different utterances is reported as `possible` and keeps its ordinary address. A unique link receives the standard 0.90 repetition share and 0.10 unresolved. With the ignore-repetitions policy, only the repetition share is excluded. The method estimates repetitions under these rules. Human agreement and recall accuracy have yet to be measured. [Scala comparison](../evidence/interview-repetition/RERUN.md)

## Project a recall graph into interview details

Use an existing participant recall graph to generate the detail account, count weights and structural readings together. Each generated detail retains the exact transcript spans of the event, role, circumstance or relation that supplied it. The projection also identifies graph facts that could not be counted. Start from the synthetic interview and episode readings created above. Run from `port/` with the package installed.

```sh
interview=data/interview-example
episodes=data/interview-episode-example
projection=data/interview-graph-example
mkdir -p "$projection"
python examples/interview_projection.py "$interview" "$projection/graph.json"

storymodel project-interview-details "$interview/protocol.json" "$interview/transcript.txt" P \
  "$projection/graph.json" --output "$projection/full.json"
storymodel verify-interview-projection "$interview/protocol.json" "$interview/transcript.txt" P \
  "$projection/graph.json" "$projection/full.json"
for part in account weights structure; do
  storymodel project-interview-details "$interview/protocol.json" "$interview/transcript.txt" P \
    "$projection/graph.json" --part "$part" --output "$projection/$part.json"
done
storymodel route-interview-details "$interview/protocol.json" "$interview/transcript.txt" P \
  "$projection/account.json" "$episodes/readings.json" --detail-weights "$projection/weights.json" \
  --output "$projection/scores.json"
```

In the example, the first response supplies one event, agent, place and time. The second response has no graph claims. Both have a `search-limited` inventory because this method only examines the supplied evidence. The four projected occurrences each receive one count before address routing. An unrepresented response contributes no invented statement detail. This inventory does not measure how many facts the participant actually recalled.

In Python, call `project_interview_details(protocol, raw, participant, graph, unit_readings=...)`. The result's `account` and `weights` feed `route_interview_details`. Pass any resulting hypothesis's assessments, the same account, and `structure` to `profile_interview_structure`. The CLI option `--unit-readings` accepts the existing bound episode readings for both projection and verification. It can locate supplied place and time labels without a predicate. A label requires a unique, case-sensitive, whole-token phrase in that participant response. The output records an unavailable structural interpretation when there is no linked situation.

The structural projection uses these rules.

| Supplied graph fact | Projected detail and scoring facet |
|---|---|
| Event or state | An event contributes an event detail. A state contributes an attribute with the other facet and retains its context, polarity and modality on the linked state. |
| Participant role | A location contributes a place detail. Each other role contributes a participant detail with the event facet. Its receipt identifies the entity and role. |
| Time or manner circumstance | A time contributes a temporal detail with the time facet. Manner contributes an attribute with the other facet. |
| Causal or temporal relation | A directly represented cause contributes a relational detail with the event facet. An ordering contributes a relational detail with the time facet. The structural reading points to the original directed claim. For typed chronology, only determinate surface-explicit or human-adjudicated claims with evidence qualify. |

Start from the graph revision before detail admission. Projection refuses an already populated detail account and preserves completed empty inventories. A graph fact's complete evidence must fit inside one response. A child role or time anchor with local support can still qualify when its parent situation spans responses. Distinct claims that would produce an identical detail ID (same response, kind and quoted spans) are individually identified as `indistinguishable` and withheld from scoring. The graph keeps precedence when a unit label repeats its anchor or would generate exactly the same detail occurrence under a different label. Export requires the protocol, graph and optional unit-readings grants. [JVM comparison](../evidence/interview-projection/RERUN.md)

### Score sensory and mental predicates with an identified experiencer

Add `--experience-predicates` to both projection and verification, or pass
`experience_predicates=True` in Python. This produces a v2 projection. The default
command still produces and verifies v1 artifacts.

The rule reads an English predicate lemma on a graph situation and requires exactly one
evidenced `experiencer` role. It applies in the narrated context. A state must also have
positive polarity and asserted modality. So must an event in a v10 account, where an event
that declares nothing is not known to be asserted and does not qualify. Events in earlier
accounts cannot declare either and qualify as before. The receipt records the situation and the holder's
entity ID, which leads back to the original role evidence. A participant can describe someone
else's experience. The resulting score measures content in that participant's response.

| Exact graph lemma (case-insensitive) | Structural reading | Traditional facet |
|---|---|---|
| see, hear, smell, taste | Visual, auditory, olfactory, gustatory, respectively | Perceptual |
| think, believe, intend, fear, doubt | Thought, belief, intention, emotion, uncertainty, respectively | Thought/emotion |

A qualifying situation contributes one reclassified occurrence. Its original evidence and
situation link survive, and participant roles retain their ordinary separate projection.
For example, `hear` with one experiencer produces one perceptual detail for the situation
and a participant detail for the role. An ambiguous holder, a hypothetical context or an
unrecognized predicate retains the ordinary situation classification. Surface words alone
supply no classification. Use the rule on graphs whose predicate lemmas carry these meanings.
The perceptual profile counts distinct situations by modality, and the mental profile counts
distinct target responses by state kind.

### Score beliefs, desires, intentions and memories in response charts

Use `--mental-charts INVENTORY` on `project-interview-details` and
`verify-interview-projection`, or pass `mental_charts=inventory` in Python. A
`replay-parser --inventory-only` result supplies the inventory. Bind its observations
to the participant's response units in the same input account. This coding pass measures
embedded mental propositions. Its count weights cover that scope alone. The episode
router and structural profiler accept its outputs directly.

One count requires a positive mental predicate at the focus of the chart, a single holder
and literal alignments for the predicate, holder and embedded content predicate.
A negated content predicate can qualify because a person can believe that something did
not happen. Nested or negated mental predicates, competing interpretations at the focus,
ambiguous holders and missing alignments have individual receipts. Distinct propositions
whose cited spans yield the same detail identity remain unresolved. A supplied chart with
no eligible proposition yields a search-limited inventory. An absent chart yields an
unattempted response unless a prior inventory already recorded completion.

The receipt identifies the original observation, container, embedding kind and content.
Its `chart_holder` is a concept ID local to that observation. The chart may supply an
explicit experiencer. For the bundled PropBank senses `want-01` and `think-01`, the
corresponding numbered agent argument also licenses attribution. These rules identify
who holds the reported attitude without assigning the attitude to the speaker.

The traditional facet is thought/emotion. Structural profiles distinguish belief, desire
and intention, and group memory under thought. A desire uses the v2 structural vocabulary.
The chart projection records its inventory digest and counting method in v3. The earlier
graph methods retain their own recipes and can be replayed separately.

Run the recorded parser example from `port/` with a fresh output directory. The first
response supplies a desire with separate spans for the holder, predicate and content. The
second response has a chart and supplies no embedded mental detail.

```sh
out=data/interview-chart-example
python examples/interview_chart_projection.py "$out"
storymodel verify-interview-projection "$out/protocol.json" "$out/transcript.txt" P \
  "$out/graph.json" "$out/projection.json" --mental-charts "$out/mental-charts.json"
```
