# Trace changes between successive situations

A discourse trajectory orders events and states by where their evidence occurs in
one document or on one edition playback axis. Each adjacent pair reports
participant turnover and the story-world transition supported by temporal
claims in the situations' nearest shared context. A backward jump inside
reported speech can therefore be examined separately from the narrator's chronology.

```python
from storymodel.accounts import make_account
from storymodel.model import Context, Document, Entity, Event, Participation, Relation, Span, Support
from storymodel.trajectory import TrajectoryRequest, discourse_trajectory

doc = Document.create("example", "source", "AA! BB?")
ctx = Context(side="source", kind="narrated")
left, right = (Support(document=doc.id, spans=(Span(start=a, end=b),))
               for a, b in ((0, 2), (4, 6)))
x = Entity.create(doc.id, "x", (left,))
y = Entity.create(doc.id, "y", (right,))
def event(name, support, cast):
    return Event(side="source", context=ctx.id, predicate=name, evidence=(support,),
                 participants=tuple(Participation(entity=e.id, role="agent", evidence=(support,))
                                    for e in cast))
a, b = event("a", left, (x,)), event("b", right, (x, y))
before = Relation(kind="before", source=b.id, target=a.id, context=ctx.id, evidence=(right,))
account = make_account((doc,), entities=(x, y), events=(b, a), relations=(before,),
                       export_permission="allowed")
request = TrajectoryRequest(axis=doc.id, cast={a.id: "complete", b.id: "complete"})
result = discourse_trajectory(account, request)
step, = result.steps_in(ctx.id)
assert (step.source, step.target) == (a.id, b.id)
assert step.entity_turnover == 0.5
assert step.transition == "jump-backward" and step.world_time_context == ctx.id
assert [row.id for row in step.temporal_claims] == [before.id]
```

**Order and support.** The default includes every situation in the account. Each
must have support on the chosen axis. Use `situations=(...)` to select a subset,
including an explicit empty selection. Steps then describe adjacency within
that subset. Order uses start, end, then occurrence ID. Equal bounds are marked
on the step. Exact discontinuous spans, native intervals and explicit points
remain on each occurrence. Playback ticks are compared as integers on their
declared axis, without a clock conversion.

**Turnover.** The numerator is the number of entities present in exactly one
cast; the denominator is the number present in either. Complete empty casts
have turnover zero. If either inventory is incomplete or unassessed, the value
is absent. `EntityMembership` declarations can link an entity to a group using
account evidence. The expanded cast includes each direct participant, its
containing groups up the membership chain, and the immediate members of any
directly participating group. Each occurrence retains both lists for inspection.

**Chronology.** Forward `meets` means continuity, forward `before` means a
forward jump, and either edge reversed means a backward jump. The overlap,
containment and equality relations yield a simultaneous thread switch.
Missing or unclear direct evidence yields an unresolved transition. The
`temporal` policy selects eligible claims and respects their upstream premises.
Each step retains its direct temporal assertions, including IDs and status.
These transitions concern the reported world and carry no measured duration.

**Boundaries.** Supply a [boundary scoring request](feature-workflow.md#score-sentence-boundaries-and-audit-feature-reuse)
for the same document to attach the complete score table. `gap_indices` selects
only sentence gaps actually crossed: the source situation ends on or before
the left sentence's end, and the target starts on or after the right sentence's
start. A target in mid-sentence does not cross the gap after that sentence.
A missing boundary request is distinct from a scored table with no intervening gaps.

```sh
storymodel discourse-trajectory account.json request.json --output trajectory.json
storymodel verify-discourse-trajectory account.json request.json trajectory.json
```

The [JVM comparison](../evidence/trajectory/RERUN.md) exercises the Scala derivation.
The workflow measures graph-supported changes. It does not estimate elapsed
story time, infer locations, or fill in participants omitted by the producer.
