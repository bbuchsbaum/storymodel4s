import json

import pytest

from storymodel.artifacts import publish_json
from storymodel.boundary_scores import BoundaryLevel, BoundaryRequest, SentenceChange, SignalWeight
from storymodel.chronology import TemporalClaim, TemporalPolicy
from storymodel.cli import main
from storymodel.model import (
    Context,
    Document,
    Entity,
    Event,
    Participation,
    Recipe,
    Span,
    State,
    Support,
)
from storymodel.playback import MediaSource, PlaybackSupport, TickInterval
from storymodel.rich_account import RichAccount
from storymodel.surface_windows import SurfaceWindowSpec
from storymodel.trajectory import (
    EntityMembership,
    TrajectoryRequest,
    discourse_trajectory,
    verify_trajectory,
)


def case(side="source"):
    doc = Document.create("trajectory", side, "𐐀! BB CC? DD!")
    cites = tuple(
        Support(document=doc.id, spans=(Span(start=a, end=b),))
        for a, b in ((0, 2), (7, 9), (11, 13))
    )
    root = Context(side=side, kind="narrated")
    rep = Context(side=side, kind="reported", parent=root.id, evidence=(cites[0],))
    nested = Context(side=side, kind="believed", parent=rep.id, evidence=(cites[1],))
    x, y, g, outer = [
        Entity.create(doc.id, key, (cites[0],)) for key in ("x", "y", "group", "outer")
    ]

    def part(e, s):
        return (Participation(role="agent", entity=e.id, evidence=(s,)),)

    a = Event(
        side=side,
        context=rep.id,
        predicate="a",
        evidence=(cites[0],),
        participants=part(x, cites[0]),
    )
    b = State(
        side=side,
        context=rep.id,
        predicate="b",
        evidence=(cites[1],),
        participants=part(g, cites[1]),
    )
    c = Event(side=side, context=root.id, predicate="c", evidence=(cites[2],))

    def claim(source, target, kind, ctx):
        return TemporalClaim.create(
            source=source.id,
            target=target.id,
            relation=kind,
            context=ctx.id,
            status="hypothesized",
            evidence=source.evidence,
            origin="coder",
            procedure="test",
        )

    claims = (claim(b, a, "before", rep), claim(a, b, "before", nested))
    account = RichAccount(
        units=(),
        schema_version="storymodel.account/v7",
        documents=(doc,),
        contexts=(root, rep, nested),
        entities=(x, y, g, outer),
        events=(c, a),
        states=(b,),
        temporal_relations=claims,
        export_permission="allowed",
        recipe=Recipe(name="test", input_sha256=(doc.sha256,)),
    )
    scoring = BoundaryRequest(
        document=doc.id,
        stage="test",
        channels=(
            SentenceChange(
                signal="semantic",
                recipe=SurfaceWindowSpec(document=doc.id, basis="sentences", width=1),
            ),
        ),
        levels=(BoundaryLevel(level=1, weights=(SignalWeight(signal="semantic", weight=1),)),),
    )
    request = TrajectoryRequest(
        axis=doc.id,
        cast={a.id: "complete", b.id: "complete", c.id: "incomplete"},
        boundaries=scoring,
        memberships=tuple(
            EntityMembership(member=e.id, group=group.id, origin="coder", evidence=(cites[0],))
            for e, group in ((x, g), (y, g), (g, outer))
        ),
    )
    return account, request, (a, b, c)


@pytest.mark.parametrize("side", ["source", "recall"])
def test_adjacent_flow_scopes_chronology_and_only_crossed_sentence_gaps(side):
    account, req, (a, b, c) = case(side)
    result = discourse_trajectory(account, req)
    assert [s.situation for s in result.occurrences] == [a.id, b.id, c.id]
    first, second = result.steps
    assert (first.world_time_context, first.transition, first.context_change) == (
        a.context,
        "jump-backward",
        False,
    )
    assert [row.id for row in first.temporal_claims] == [account.temporal_relations[0].id]
    assert result.steps_in(a.context) == (first,) and result.steps_in(c.context) == (second,)
    assert result.step_from(a.id) == first and result.step_from(c.id) is None
    assert first.gap_indices == (0,) and second.gap_indices == (1,)
    assert (result.boundaries.gaps[1].left.start, result.boundaries.gaps[1].right.start) == (4, 11)
    assert (second.world_time_context, second.transition, second.context_change) == (
        c.context,
        "unresolved",
        True,
    )
    assert first.entity_turnover == 0.25 and second.entity_turnover is None
    assert len(result.occurrences[0].expanded) == 3 and len(result.occurrences[1].expanded) == 4
    verify_trajectory(account, req, result)
    filtered = discourse_trajectory(
        account, req.model_copy(update={"temporal": TemporalPolicy(statuses=("surface-explicit",))})
    )
    assert filtered.steps[0].transition == "unresolved" and filtered.steps[0].temporal_claims == ()


@pytest.mark.parametrize(
    ("kind", "reverse", "expected"),
    [
        ("before", False, "jump-forward"),
        ("meets", False, "continues"),
        ("meets", True, "jump-backward"),
        ("during", False, "simultaneous-thread-switch"),
        ("overlaps", True, "simultaneous-thread-switch"),
        ("equal", False, "simultaneous-thread-switch"),
        ("unclear", False, "unresolved"),
    ],
)
def test_classify_direct_scoped_edge(kind, reverse, expected):
    account, req, (a, b, _) = case()
    first, second = (b, a) if reverse else (a, b)
    row = TemporalClaim.create(
        source=first.id,
        target=second.id,
        relation=kind,
        context=a.context,
        status="surface-explicit",
        evidence=first.evidence,
        origin="test",
        procedure="case",
    )
    result = discourse_trajectory(account.model_copy(update={"temporal_relations": (row,)}), req)
    assert result.steps[0].transition == expected and [
        c.id for c in result.steps[0].temporal_claims
    ] == [row.id]


def test_empty_cast_unassessed_and_same_support_ties():
    account, req, (_, _, c) = case()
    other = Event(side=c.side, context=c.context, predicate="repeat", evidence=c.evidence)
    account = account.model_copy(
        update={"states": (), "events": (other, c), "temporal_relations": ()}
    )
    bare = TrajectoryRequest(axis=req.axis)
    missing = discourse_trajectory(account, bare)
    (step,) = missing.steps
    assert step.tied_bounds and step.entity_turnover is None and missing.boundaries is None
    assert [s.situation for s in missing.occurrences] == sorted([other.id, c.id])
    both = bare.model_copy(update={"cast": {other.id: "complete", c.id: "complete"}})
    assert discourse_trajectory(account, both).steps[0].entity_turnover == 0.0
    for ids in ((), (c.id,)):
        result = discourse_trajectory(account, bare.model_copy(update={"situations": ids}))
        assert len(result.occurrences) == len(ids) and not result.steps


def test_axis_selection_and_group_citations_revalidated_and_stale_steps_refused():
    account, req, (a, b, c) = case()
    foreign = Document.create("other", "source", "X")
    multi = account.model_copy(
        update={
            "documents": (*account.documents, foreign),
            "recipe": Recipe(
                name="test", input_sha256=(account.documents[0].sha256, foreign.sha256)
            ),
        }
    )
    with pytest.raises(ValueError, match="lacks support"):
        discourse_trajectory(multi, TrajectoryRequest(axis=foreign.id))
    with pytest.raises(ValueError, match="boundary scores"):
        discourse_trajectory(
            multi, TrajectoryRequest(axis=foreign.id, situations=(), boundaries=req.boundaries)
        )
    link = req.memberships[0]
    cycle = link.model_copy(update={"group": link.member})
    for update, msg in (
        ({"situations": (a.id, a.id)}, "distinct"),
        ({"cast": {"foreign": "complete"}}, "cast declarations"),
        ({"memberships": (cycle,)}, "cyclic"),
        ({"memberships": (link.model_copy(update={"member": "missing"}),)}, "existing entities"),
        (
            {
                "memberships": (
                    link.model_copy(
                        update={
                            "evidence": (Support(document=req.axis, spans=(Span(start=1, end=2),)),)
                        }
                    ),
                )
            },
            "UTF-16",
        ),
    ):
        with pytest.raises(ValueError, match=msg):
            discourse_trajectory(account, req.model_copy(update=update))
    result = discourse_trajectory(account, req)
    with pytest.raises(ValueError, match="replayed"):
        verify_trajectory(account, req, result.model_copy(update={"steps": result.steps[:1]}))


def test_exact_native_axis_uses_interval_and_point_bounds():
    t = 2**54
    media = MediaSource(
        key="film",
        side="source",
        sha256="a" * 64,
        edition="v",
        stream="video",
        clock="ticks",
        stream_kind="picture",
        start_tick=str(t),
        end_tick=str(t + 100),
        seconds_per_tick="1/1000",
    )
    root = Context(side="source", kind="narrated")
    point = PlaybackSupport(source=media.id, points=(str(t + 1),))
    wide = PlaybackSupport(
        source=media.id,
        points=(str(t),),
        intervals=(TickInterval(start=str(t + 8), end=str(t + 10)),),
    )
    x, y = tuple(
        Event(side="source", context=root.id, predicate=k, evidence=(sup,))
        for k, sup in (("x", wide), ("y", point))
    )
    account = RichAccount(
        units=(),
        schema_version="storymodel.account/v6",
        contexts=(root,),
        events=(y, x),
        documents=(),
        media_sources=(media,),
        recipe=Recipe(name="native", input_sha256=(media.sha256,)),
    )
    result = discourse_trajectory(account, TrajectoryRequest(axis=media.id))
    assert [r.support for r in result.occurrences] == [wide, point]
    assert result.steps[0].transition == "unresolved" and not result.steps[0].tied_bounds
    assert result.boundaries is None


def test_cli_export_replay_and_early_permission(tmp_path, capsys):
    account, req, _ = case()
    a, s, r = (tmp_path / name for name in ("account", "spec", "result"))
    publish_json(a, account.model_dump(mode="json"))
    publish_json(s, req.model_dump(mode="json"))
    assert main(["discourse-trajectory", str(a), str(s), "--output", str(r)]) == 0
    payload = json.loads(r.read_bytes())
    assert payload == discourse_trajectory(account, req).model_dump(mode="json")
    verify = ["verify-discourse-trajectory", str(a), str(s), str(r)]
    assert main(verify) == 0
    payload["steps"][0]["gap_indices"] = [0, 1]
    r.write_text(json.dumps(payload))
    assert main(verify) == 2 and "replayed" in capsys.readouterr().err
    publish_json(
        tmp_path / "denied",
        account.model_copy(update={"export_permission": "denied"}).model_dump(mode="json"),
    )
    assert (
        main(["discourse-trajectory", str(tmp_path / "denied"), "absent"]) == 2
        and "denies" in capsys.readouterr().err
    )


def test_discontinuous_situation_does_not_cross_a_gap_inside_its_own_support():
    account, req, (a, b, c) = case()
    both = Support(document=req.axis, spans=(a.evidence[0].spans[0], c.evidence[0].spans[0]))
    wide = Event(side=a.side, context=a.context, predicate="wide", evidence=(both,))
    account = account.model_copy(update={"events": (wide,), "temporal_relations": ()})
    req = req.model_copy(update={"cast": {}, "situations": (b.id, wide.id)})
    result = discourse_trajectory(account, req)
    assert result.occurrences[0].support.spans == both.spans
    assert [s.situation for s in result.occurrences] == [wide.id, b.id]
    assert result.steps[0].gap_indices == ()


def test_pinned_jvm_turnover_scope_and_destination_sentence():
    from pathlib import Path

    jvm = json.loads((Path(__file__).parents[1] / "evidence/trajectory/results.json").read_bytes())
    account, req, (a, b, c) = case()
    x, y, g, boat = account.entities

    def with_cast(s, entities):
        return type(s).model_validate(
            s.model_copy(
                update={
                    "id": "",
                    "participants": tuple(
                        Participation(entity=e.id, role="agent", evidence=s.evidence)
                        for e in entities
                    ),
                }
            )
        )

    a, b = with_cast(a, (x, boat)), with_cast(b, (y,))
    before = TemporalClaim.create(
        source=b.id,
        target=a.id,
        context=a.context,
        relation="before",
        status="surface-explicit",
        evidence=b.evidence,
        origin="test",
        procedure="witness",
    )
    account = account.model_copy(
        update={"events": (a, c), "states": (b,), "temporal_relations": (before,)}
    )
    req = req.model_copy(
        update={"cast": {a.id: "complete", b.id: "complete"}, "memberships": req.memberships[:2]}
    )
    first = discourse_trajectory(account, req).steps[0]
    assert (
        jvm["turnover"]["kind"] == "observed"
        and first.entity_turnover == jvm["turnover"]["value"] == 0.75
    )
    partial = req.model_copy(update={"cast": {a.id: "complete", b.id: "incomplete"}})
    assert discourse_trajectory(account, partial).steps[0].entity_turnover is None
    assert jvm["incompleteCastTurnover"] == {"kind": "missing", "reason": "InputUnresolved"}
    assert jvm["reverseTemporal"]["transition"].startswith("JumpBackward")
    assert (
        first.transition == "jump-backward" and first.world_time_context == a.context == b.context
    )
    assert not first.context_change and not jvm["reverseTemporal"]["contextChange"]
    assert jvm["boundaryOwnDestinationSentenceIncluded"] is True
    assert first.gap_indices == (
        0,
    )  # Destination is in sentence 1. Its following gap is at index 1.
