# When should a second opinion change a scene assignment?

This tuning experiment follows the [matched cross-film comparison](../refactor/evidence/cross-film-20261212/README.md).
That reader recovered many opening events on Sherlock but lost almost as many
single-scene answers. On FilmFestival it lost agreement on nine of ten films.
The test here asks whether evidence against the current choice can separate
worthwhile changes from the damaging ones. It cannot establish accuracy on a new film.

## One rule for every title

Use the frozen matched incumbent as the default for each field. Its competitor
is the saved Full answer, including the original resolver. These are the recordings
behind PR 40. Reuse them without rerunning or choosing between old prompts.
Keep the current answer whenever either side has no valid scene or the two
scenes agree. In particular a film-only answer cannot become a scene this way.

For each other unit ask a reader to judge the competing pairs on their merits.
Include up to two surrounding recall units on each side, the target and the
eligible source rows of the competing scenes. Hide the direction of change,
earlier responses, scores, person, study labels and evaluation field. Present
both questions wherever both have a pair. Never reveal which field has gold.

- **Opening.** The unit must actually narrate two distinct actions in order.
  The proposed scene must match the opening action, and the current scene must
  match the later action. Require a literal prefix and a later nonoverlapping
  unique phrase in the same unit, with an eligible source row and exact source
  excerpt for each. Also require two distinct literal action phrases within the
  quotes. Filter common English fillers. An aside, restatement, description of a single
  continuing action, or information supplied only by neighbouring recall is insufficient.
- **Referent.** Require a specific quoted detail in the unit, a matching
  source excerpt from the proposed scene and a conflicting excerpt from the
  actual current scene. Identify an incompatible action, actor, object, outcome,
  state or line of dialogue. Require a literal value from each source excerpt and
  an explicit judgement that the other scene cannot also fit. Absence from a sparse
  description, chronology, a shared location or a better general resemblance is
  insufficient.

Reject a cited source excerpt repeated verbatim in the opposing scene.
For each field that passes, require a fresh skeptical reading with the candidate
order reversed. Show no earlier answer or justification. Both readings must
support the same direction and independently pass the citation checks. They can
cite different details. This tests resistance to presentation order and a change
in instructions. Two calls to the same model can share a mistake. Quote and row
checks establish attribution, while the model judges meaning.

Use one isolated request per unit per pass through the restricted subscription
driver with the earlier model and retry limits. Keep every malformed or missing
judgement as a fallback. A missing expected recording stops scoring. Bind each
request to the inventory, person, session, original unit and competing assignments.
Keep the private audit and recordings under the ignored data root. Regenerate
requests and decisions during offline verification. Use no checking, reserved
Sherlock or Friends observations.

## Decision before scoring

Apply the [cross-film screen](2026-12-12-cross-film-mapping.md#3-test-dependence-on-individual-movies)
to this one challenger. Compute matched exact changes per person on Sherlock
openings and on FilmFestival first-session referents. Require positive means in
both studies and a positive equal-film mean after removing the best film.
For each omitted film reapply the rule on the other nine and Sherlock. Count
zero on the omitted film if the incumbent wins selection. Require a strictly
positive average across those ten omissions as well. Repeat the sensitivity check
omitting one person at a time. Repeat sessions never enter selection.

Report fixed and broken assignments, single and multi-scene units, the fixed
Sherlock cluster, adjacent errors, film-only and nonfilm controls, coverage at
50% and 80%, paired uncertainty, failure reasons and call cost. As before, rank
by the weight of the selected scene among the alternatives for the chosen
opening, even for the FilmFestival referent. Neither the first reading alone
nor the earlier Full policy is an alternative for selection. Show them as
diagnostics. Keep all eligible units, including failures, in the denominators.

Passing this screen would justify reviewing a candidate for the separate
[checking comparison](2026-12-11-mapping-accuracy-plan.md#steps).
This experiment does not use that comparison or change the preview packs.

## Separate saved-recording experiment

The original recordings do not include answers to the two new questions.
Before any scoring, fix a narrower test of the same hypothesis with the two
existing readings. It runs locally. No new language-model call is involved.
Keep its results separate from the prospective comparison above.

Require the original common first reading to name the Full candidate with an
eligible source row. Require its second reading to agree and explicitly compare
that candidate to the actual incumbent with two checked row IDs, a target
quote and a contrast. A comparison to a different neighbouring scene fails.

- For the opening, take the second reading's exact prefix and the first reading's
  first quoted narrative move. Require the move to arrive at the incumbent.
  Reject overlapping spans, asides, and a missing or repeated action. Require
  a distinct non-auxiliary verb in each span, tagging the whole unit in context.
  Ignore hesitation and recall-management verbs. Compare English word stems.
- For the referent, require an explicit exclusion or contrast marker in the
  recorded explanation. Require a content word common to the cited recall phrase,
  the favoured row and the explanation. It must be absent from the rival scene.
  Require a second content word in the rival row and explanation absent from
  the favoured scene. At least one of the two anchors must be a verb. For this
  test the cited row includes any aligned dialogue. Titles and unaligned speech
  cannot supply a match.

Use the existing split, the same primary denominators, coverage and screen as
above. Show what each restriction excludes. The preliminary structural filter
is a diagnostic only. Stem matches miss paraphrases, part-of-speech tags can be
wrong, and contrasting two actions need not imply an exclusive choice. These
are measurable proxies for the requested evidence. Neither the threshold nor
the words used in the tests will be chosen using the resulting scores.
