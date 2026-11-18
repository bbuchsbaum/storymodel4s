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
