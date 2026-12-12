# One scene mapper for new films

Proposed work for [milestone 1](../ROADMAP.md#delivery-milestones-owner-decision-2026-12-10),
between experiments A/B and the [single checking comparison](2026-12-11-mapping-accuracy-plan.md#steps).
The preview still ships with the incumbent if the challenger falls short.

**Build one reader that can tell when the speaker changes events and which details
distinguish two plausible scenes.** Run it unchanged on a single film or a collection.
A new study supplies timed scene descriptions, eligible destinations and recall. It should
need no labelled examples, film-specific prompt, hand-picked confusions or tuned cutoff.
The first target is a video with an annotated scene inventory. Finding scenes from raw
video is a separate problem.

## Why start here

The saved tuning runs expose two ways a single scene answer can go wrong.

- **Choosing the wrong part of a recall unit.** In Sherlock, 48 of 86 units spanning
  multiple gold scenes missed the opening. In 39 of those misses the answer was still in
  the span. [Asking about the opening](../refactor/evidence/accuracy-onset-20261211/README.md)
  fixed 31 multi-scene errors but broke 24 correct single-scene answers. Using it only
  on units lasting at least 20 seconds gained 19 answers overall. Keep that as a benchmark.
- **Choosing the wrong moment within an event sequence.** On FilmFestival first-session
  tuning recall, 147 of 207 wrong referents were one valid scene away. This occurred in
  all ten films. Another 44 picked a more distant scene in the same film, and 16 gave
  no valid scene. Only six errors reached the [20-second threshold](../refactor/evidence/accuracy-second-20261211/README.md).
  A neighbouring scene is a useful rival. Its proximity cannot decide which is correct.

The studies ask different questions. Sherlock scores the narrative at onset. FilmFestival
credits a referent in the utterance's reference set. It accepts any of several targets
on 287 of 1,483 units. Only 15 of those 287 missed, compared with 192 of the 1,196
single-target units. Those sets do not measure how often a speaker changed scenes.

## What the mapper should do

1. **Prepare the film once, before reading recall.** Reuse the checked source dictionary.
   For each eligible scene, give the reader its film, source order, time range, row IDs
   and the actions or dialogue in those rows. Show what changes across the cut, including
   who acts, what happens to whom, and the resulting state. Start with existing rows.
   Preserve gaps, silent scenes and unaligned speech. Never assign an unaligned line
   an invented row time. Determine neighbours from source order inside a film, skipping
   ineligible scenes. Renumbering IDs must leave the rule unchanged.
2. **Read both meanings on every unit.** Give the first reader the film inventory and
   the surrounding retelling. Ask where the narrative is at the opening, which event
   the unit specifically refers to, and whether a later clause starts another event.
   The primary referent is the event the unit most directly describes, even if later
   than its opening. Return one primary choice per field and retain other mentions.
   Preserve the original unit and offsets. Record the opening phrase, any transition
   phrase, ordered mentions and competing alternatives separately. A return to an
   earlier event can be a genuine revisit or a brief explanation. Only the former moves
   the narrative. Keep film-only, no assignment and processing failure distinct.
3. **Compare the strongest rival when there is reason to doubt a choice.** Start with
   a second pass on units where the reader reports a shift, gives different opening
   and referent scenes, or reports raw confidence below 0.8. This is a testable starting
   rule. Give the second reader the unit, nearby recall, and source rows for the proposed
   scenes, their valid neighbours and up to three alternatives per field. Preserve
   nonlocal and cross-film candidates. Do not show the original winner or its score.
   Present candidates in a reproducible shuffled order. Ask which words and source rows
   distinguish the answers. Permit insufficient evidence. If no scene can be proposed,
   retain the film-only or unassigned result and record that the second pass had no rival.
4. **Change only the field with support.** For an opening change, require a matched
   opening phrase and evidence distinguishing the opening event from the later one.
   For a referent change, require a specific action, utterance or state that favours
   the replacement. A deterministic resolver checks unit identity, exact text spans,
   candidate membership and row-to-scene links. These checks cannot prove meaning.
   Retain the initial choice on a tie or invalid second pass, record the reason, and
   flag unresolved conflicts for optional inspection. Count every failure and fallback.
   Never relabel a scene because of elapsed time or the usual direction of recall.

For example, someone can describe a discovery and briefly recall the earlier promise
that explains it. The narrative stays at the discovery and the referent can be the
promise. If the speaker then retells how the promise was made, record the move back.
Long descriptions of one event and short descriptions of two are the decisive controls.

## Work in order

| Slice | Deliverable | Decision it supports |
|---|---|---|
| 1. Offline | A shared scoring breakdown and synthetic cases across both adapters | Can we identify where the mapper lost the answer? |
| 2. Tuning | Matched runs of the incumbent, common first reader, and selective second pass | Does each extra step save more answers than it breaks? |
| 3. Transfer | Per-film and per-person comparisons plus a rehearsal on a different study format | Is the gain broad enough to freeze one candidate? |
| 4. Preview | One frozen comparison and a replayable pack for each study | Which mapper goes into the owner's run? |

### 1. Establish the diagnostic before more calls

Extend [the shared measures](../../tools/agentmapping/accuracy.py) and the two study
scorers. For each field separate candidate availability, first choice and final choice.
Count corrections, regressions, wrong-to-wrong changes, unresolved answers, extra
scenes, and changes to correct film-only or unassigned controls wherever labels permit.
Show what share of units requires a second call or human review, with calls, tokens and
elapsed time. Report chance to improve separately from observed improvement.

Reproduce the counts above from the saved tuning predictions at `4faed5dd6`.

- Use [the Sherlock scorer](../../tools/agentmapping/tuning_analysis.py) on its saved
  incumbent. Of 86 multi-scene units, 77 have the opening prediction somewhere in the
  span and 38 match onset. The difference is 39.
- Use the selected records from [the FilmFestival bounds calculation](../../tools/filmfestival/ff_tuning_bounds.py)
  before its summaries. Group by the film of the reference targets. Count exact misses
  with `within_one` true, then split the rest by no scene, wrong film or same film.
  In film order the adjacent misses are 11, 13, 35, 8, 24, 21, 15, 5, 2 and 13.
  Of the 147, 109 have raw confidence below 0.8. Reviewing low confidence alone puts
  470 correct answers at risk among 631 scored units.

Exercise the same code on invented examples with changed IDs, repeated settings,
a silent action, an explanatory flashback, a genuine reversal, a film switch, missing
timings and a title-only mention. Swap a citation to a different scene, then confirm
the resolver refuses that change and accepts its valid counterpart. Demonstrate that
neither gold nor the benchmark's choice of field reaches the mapper. Change only the
study name and scoring field, then require identical mapping requests and replayed answers.

### 2. Run a bounded tuning experiment

Use the existing [participant splits](../../tools/agentmapping/cohorts/). Keep sessions
together. Use all requested units for inference and apply exclusions only in the scorer.
Use Sherlock development tuning and FilmFestival first-session tuning as the two primary
comparisons. Report any second sessions separately. Keep the disputed Sherlock cluster
visible with membership fixed by gold or incumbent. Owner judgements can diagnose a
coding convention but cannot change the adoption reference.

- Use the same pinned model, source evidence, unit boundaries, recall context, batching
  and retry limits across arms wherever applicable. Record unavoidable differences.
  Compare a fresh incumbent with the common first reader. Reuse those exact first answers
  to measure the additional benefit of the second pass. Record all inputs and decisions.
- Limit selection to three variants in this order. Use the common first reader alone,
  add a second pass below 0.8 raw confidence, or add it on the full trigger in step 3
  above. Use the lower of the two field confidences, treating a missing score as
  uncertain. No variant requires recall timestamps. Collect one set of second readings
  for the union on tuning. Isolate each target so replaying a smaller subset cannot
  change another item's context. Count the cost of each policy.
- Replay with opening changes disabled and again with referent changes disabled to
  measure their separate effects. Keep the earlier 20-second result as a historical
  comparison only. Report how often the right scene was absent from the candidate set.
  Improve candidate selection first if that limits the attainable gain.
- Record separate alternative weights for narrative and referent. The [existing film
  prompt](../../tools/filmfestival/ff_packet.py) supplies narrative alternatives only.
  Preserve the plan's existing coverage computation for both arms, label that limitation
  and show field-specific ranking as a separate diagnostic where available. Never treat
  raw confidence as calibrated. Show tie counts and missing scores.

### 3. Test dependence on individual movies

For each film, average the paired exact changes over participants with eligible units
for that film. Give each film equal weight in the film mean. List the worst loss and
the counts improving, unchanged and declining. Report missing cells and denominators.
Keep the plan's participant average within each study as the adoption measure.

**Use the same selection rule in every fold and at the final freeze.** On the tuning
rows available for selection, require positive participant-average gains in both
studies and a positive FilmFestival film mean even after removing the film with the
largest gain. Of the survivors choose the variant with the largest gain on its weaker
study. Break ties by fewer second reads on the selection rows, then listed order.
If none qualifies, choose the incumbent and count zero change on the omitted rows.

For each of the ten short films, omit its labels for **all people and sessions**.
Apply the rule using Sherlock tuning and the other nine films. Score the choice
unchanged on the omitted film. Keep all films available as source candidates at
inference, since identifying the film is part of the task. In mixed sessions remove
the omitted film's rows from selection and recompute all summaries. Never use
whole-session scores to choose the rule. Repeat separately leaving out each
participant with all their sessions. Keep prompts fixed across folds and report how
often the preferred rule changes. Sherlock supplies only one film.

**Proposed screen before using the checking split.** Require positive average gain
across the ten omitted films. Then apply the selection rule to all tuning data.
Inspect worst losses, false scene assignments and review burden before freezing.
If the screen fails or no variant qualifies, ship the incumbent for milestone 1
and preserve the checking comparison. These are development diagnostics on familiar
material. They cannot establish unfamiliar-film accuracy.

### 4. Freeze once and ship through the ordinary study path

The [ordinary transcript recipe](../guide/ordinary-transcripts.md) currently asks for
categorical answers without confidence. A researcher bringing a new film must be able
to use the same prompts and decision rule as the evaluated mapper. Version the recipe
and replay together. Keep existing exports readable. Record both passes and the final
decision so Scala can reproduce the bundle offline from the Python driver's recordings.
Check against [the preview quickstart](../guide/preview-quickstart.md) on the invented
third study with no film-specific branches. Test both supplied units and automatic
segmentation. Report boundary differences separately. Never reuse scores across
incompatible unit inventories.

Freeze one complete challenger, including the input policy, prompts, model, candidate
rules, resolver, scoring, missing-data handling and tie breaks. Run it and the incumbent
once on each checking side with separate fresh caches. Refuse pre-existing responses.
Follow [step 6](2026-12-11-mapping-accuracy-plan.md#steps) unchanged. On **each** study
require at least one percentage point of participant-average exact gain, at most one
participant worse, and at most one point lost at each of 50% and 80% pooled coverage.
Report paired uncertainty as a decision aid. No retuning after opening. If adopted,
rebuild and verify the packs under step 7. Otherwise ship the incumbent. The owner still
runs the documented command, inspects the assignments and reproduces both studies offline.

## What would establish transfer to unfamiliar movies?

Reserve eligible new films before any prompt development or error inspection on them.
Seek several independent titles with different editing pace, dialogue density and
narrative structure. Freeze source preparation, participant and film exclusions,
independent reference coding, endpoints, uncertainty and the claim criteria before
the [joint held-out evaluation](../ROADMAP.md#finish-line). Apply both frozen methods
with no per-film changes. Report results by title and uncertainty across titles as
well as across people. A single new title supports a result for that title only.

Keep the [Friends test side](../data/friends/README.md#sealed-test-split) sealed.
An unseen participant recalling a familiar film answers a different question.
Exclude the previously inspected reserved Sherlock participants from method selection.
If suitable new titles or reference labels are unavailable, leave film generalization
open. The preview can still meet its usability milestone.
