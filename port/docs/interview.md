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

This workflow supplies speaker and protocol evidence for later analysis. Episode induction, interview detail assessments, traditional category counts, and phenomenology profiles are separate computations.
