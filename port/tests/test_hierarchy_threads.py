import json

import pytest

from storymodel.accounts import make_account
from storymodel.artifacts import publish_json
from storymodel.cli import main
from storymodel.hierarchy import (
    HierarchyGroup,
    HierarchyRef,
    SituationMembership,
    build_hierarchy,
    prepare_hierarchy,
)
from storymodel.hierarchy_threads import (
    CalibratedClaim,
    ClaimCredence,
    RawClaimScore,
    ThreadIndex,
    ThreadMembership,
    ThreadRequest,
    verify_threads,
)
from storymodel.model import Context, Document, Event, Recipe, Span, Support, Unit
from storymodel.playback import MediaSource, PlaybackSupport
from storymodel.rich_account import RichAccount


def case(side="source"):
    doc = Document.create("threads", side, "𐐀 AA BB")
    spans = (Span(start=0, end=2), Span(start=3, end=5), Span(start=6, end=8))
    root = Context(side=side, kind="narrated")
    rows = tuple(
        Unit(
            kind="row" if side == "source" else "recall",
            support=Support(document=doc.id, spans=(s,)),
        )
        for s in spans
    )
    event = Event(side=side, context=root.id, predicate="AA", evidence=(rows[0].support,))
    account = make_account((doc,), units=rows, events=(event,), export_permission="allowed")
    spec = prepare_hierarchy(
        account,
        (
            HierarchyGroup(
                key="story",
                kind="story",
                members=tuple(HierarchyRef(kind="anchor", key=r.id) for r in rows),
            ),
        ),
        memberships=(SituationMembership(situation=event.id, unit=rows[0].id),),
    )
    claim = ThreadMembership(
        member=event.id,
        parent=rows[2].id,
        kind="theme",
        weight=0.5,
        status="hypothesized",
        evidence=(rows[0].support,),
        origin="annotator",
        procedure="motif-review",
        credence=ClaimCredence(raw=RawClaimScore(value=0.5, scorer="hand")),
    )
    return account, ThreadRequest(hierarchy=spec, memberships=(claim,)), rows


def variant(claim, **changes):
    return ThreadMembership(
        **{**{k: getattr(claim, k) for k in ThreadMembership.model_fields if k != "id"}, **changes}
    )


@pytest.mark.parametrize("side", ["source", "recall"])
def test_cross_scene_membership_preserves_primary_parent_and_unpooled_alternatives(side):
    account, req, rows = case(side)
    (first,) = req.memberships
    # Multiple independent interpretations and a measured zero remain separate claims.
    goal = variant(first, parent=rows[1].id, kind="goal-arc", weight=0.85)
    other = variant(first, weight=0.0, origin="reader-2")
    req = req.model_copy(update={"memberships": (goal, first, other)})
    index = ThreadIndex(account, req)
    at_member = index.query(first.member)
    assert at_member.primary_parent == rows[0].id
    assert [e.claim.weight for e in at_member.as_member] == [0.85, 0.5, 0.0]
    assert all(e.primary_parent == rows[0].id for e in index.result.memberships)
    assert [e.claim.id for e in index.query(rows[2].id, kind="theme").as_parent] == [
        first.id,
        other.id,
    ]
    assert not index.query(rows[0].id).as_parent
    assert index.query(rows[0].id).primary_children == (first.member,)
    assert not index.query(rows[2].id).primary_children
    assert index.query(first.member, kind="location-thread").as_member == ()
    assert index.query(rows[2].id).threads_sha256 == at_member.threads_sha256
    verify_threads(account, req, index.result)
    with pytest.raises(ValueError, match="unknown hierarchy anchor"):
        index.query("unknown")
    with pytest.raises(ValueError):
        index.query(first.member, "primary")


def test_segment_members_can_cross_in_both_directions_without_propagating_membership():
    account, req, rows = case()
    first = req.memberships[0]
    left = variant(first, member=rows[0].id, parent=rows[2].id, kind="entity-thread")
    right = variant(first, member=rows[2].id, parent=rows[0].id, kind="location-thread")
    index = ThreadIndex(account, req.model_copy(update={"memberships": (left, right)}))
    root = build_hierarchy(account, req.hierarchy).root
    assert [e.claim for e in index.query(rows[2].id).as_parent] == [left]
    assert [e.claim for e in index.query(rows[2].id).as_member] == [right]
    assert index.query(rows[2].id).primary_parent == root
    assert not index.query(first.member).as_member
    assert not index.query(root).as_parent


def test_grade_credence_and_proof_are_distinct():
    account, req, rows = case()
    first = req.memberships[0]
    raw = RawClaimScore(value=-4, scorer="review")
    cred = ClaimCredence(raw=raw, calibrated=CalibratedClaim(probability=0.8, model="fitted-model"))
    inferred = variant(
        first,
        weight=0.0,
        status="world-knowledge-inferred",
        evidence=(),
        premises=(first.id, account.events[0].id),
        credence=cred,
    )
    index = ThreadIndex(account, req.model_copy(update={"memberships": (inferred, first)}))
    assert index.result.memberships[0].claim.credence == cred
    assert (
        inferred.id
        == variant(inferred, premises=tuple(reversed(inferred.premises)), weight=-0.0).id
    )
    assert first.id != variant(first, credence=ClaimCredence(determining_rule="rule")).id
    assert first.id != variant(first, origin="second assessor").id
    for change in (
        {"status": "surface-explicit", "evidence": ()},
        {"status": "structurally-derived"},
        {"status": "human-adjudicated"},
        {"adjudicator": "reader"},
        {"weight": 1.1},
        {"weight": float("nan")},
    ):
        with pytest.raises(ValueError):
            variant(first, **change)
    for bad in (
        {"calibrated": cred.calibrated},
        {"raw": raw, "calibrated": cred.calibrated, "determining_rule": "rule"},
    ):
        with pytest.raises(ValueError):
            ClaimCredence(**bad)
    with pytest.raises(ValueError, match="upstream"):
        ThreadIndex(account, req.model_copy(update={"memberships": (inferred,)}))


def test_checked_endpoints_citations_identity_and_snapshot():
    account, req, rows = case()
    first = req.memberships[0]
    for edit, msg in (
        ({"member": "stranger"}, "existing member"),
        ({"parent": first.member, "member": rows[0].id}, "segment parent"),
        (
            {"evidence": (Support(document="foreign", spans=(Span(start=0, end=1),)),)},
            "foreign document",
        ),
        (
            {
                "evidence": (
                    Support(document=account.documents[0].id, spans=(Span(start=1, end=2),)),
                )
            },
            "UTF-16",
        ),
    ):
        with pytest.raises(ValueError, match=msg):
            ThreadIndex(account, req.model_copy(update={"memberships": (variant(first, **edit),)}))
    with pytest.raises(ValueError, match="own auxiliary"):
        variant(first, member=rows[2].id)
    with pytest.raises(ValueError, match="duplicate"):
        ThreadIndex(account, req.model_copy(update={"memberships": (first, first)}))
    with pytest.raises(ValueError, match="identity"):
        ThreadIndex(
            account,
            req.model_copy(update={"memberships": (first.model_copy(update={"weight": 0.1}),)}),
        )
    with pytest.raises(ValueError, match="snapshot"):
        ThreadIndex(account.model_copy(update={"export_permission": "denied"}), req)
    index = ThreadIndex(account, req)
    with pytest.raises(ValueError, match="replayed"):
        verify_threads(account, req, index.result.model_copy(update={"memberships": ()}))


def test_playback_citation_preserves_points_and_refuses_wrong_axis_or_endpoint():
    source = MediaSource(
        key="test",
        side="source",
        sha256="9" * 64,
        edition="A",
        stream="picture",
        clock="tick",
        stream_kind="picture",
        start_tick="5",
        end_tick="15",
        seconds_per_tick="1/2",
    )
    root = Context(side="source", kind="narrated")
    point = PlaybackSupport(source=source.id, points=("6",))
    row = Unit(kind="row", support=point)
    account = RichAccount(
        schema_version="storymodel.account/v6",
        documents=(),
        contexts=(root,),
        units=(row,),
        media_sources=(source,),
        recipe=Recipe(name="test", input_sha256=(source.sha256,)),
    )
    spec = prepare_hierarchy(
        account,
        (
            HierarchyGroup(
                key="source", kind="story", members=(HierarchyRef(kind="anchor", key=row.id),)
            ),
        ),
    )
    claim = ThreadMembership(
        member=row.id,
        parent=build_hierarchy(account, spec).root,
        kind="theme",
        weight=1,
        evidence=(PlaybackSupport(source=source.id, points=("9",)),),
        status="surface-explicit",
        origin="coder",
        procedure="review",
    )
    req = ThreadRequest(hierarchy=spec, memberships=(claim,))
    assert ThreadIndex(account, req).query(row.id).as_member[0].claim.evidence[0].points == ("9",)
    for bad in (
        PlaybackSupport(source=source.id, points=("15",)),
        PlaybackSupport(source="foreign", points=("9",)),
    ):
        with pytest.raises(ValueError, match="extent|foreign"):
            ThreadIndex(
                account, req.model_copy(update={"memberships": (variant(claim, evidence=(bad,)),)})
            )


def test_cli_build_query_replay_and_grant(tmp_path, capsys):
    account, req, rows = case()
    a, s, r, q = (tmp_path / name for name in ("account", "spec", "threads", "query"))
    publish_json(a, account.model_dump(mode="json"))
    publish_json(s, req.model_dump(mode="json"))
    args = [str(a), str(s)]
    assert main(["build-threads", *args, "--output", str(r)]) == 0
    index = ThreadIndex(account, req)
    assert json.loads(r.read_bytes()) == index.result.model_dump(mode="json")
    assert main(["verify-threads", *args, str(r)]) == 0
    assert main(["query-threads", *args, rows[2].id, "--kind", "theme", "--output", str(q)]) == 0
    assert json.loads(q.read_bytes()) == index.query(rows[2].id, "theme").model_dump(mode="json")
    fake = json.loads(r.read_bytes())
    fake["memberships"][0]["primary_parent"] = rows[2].id
    r.write_text(json.dumps(fake))
    assert main(["verify-threads", *args, str(r)]) == 2
    denied = tmp_path / "denied"
    publish_json(
        denied, account.model_copy(update={"export_permission": "denied"}).model_dump(mode="json")
    )
    assert (
        main(["query-threads", str(denied), "absent", rows[2].id]) == 2
        and "denies" in capsys.readouterr().err
    )


def test_scala_fixture_theme_and_primary_parent_survive_separate_queries():
    from pathlib import Path

    witness = json.loads(
        (Path(__file__).parents[1] / "evidence/hierarchy-threads/results.json").read_text()
    )
    account, req, rows = case()
    # Translate reference identifiers only. Python computes memberships on its own occurrence IDs.
    aliases = {
        "wog:sit:we-fought": account.events[0].id,
        "wog:seg:sc3b-recounting": rows[0].id,
        "wog:seg:sc2c-journey-battle": rows[2].id,
    }
    query = ThreadIndex(account, req).query(aliases[witness["member"]])
    assert witness["primaryParentCount"] == 1 and not witness["hasExtraPrimaryParent"]
    assert witness["primaryParent"] == witness["primary"]["parent"]
    assert query.primary_parent == aliases[witness["primaryParent"]]
    assert len(query.as_member) == len(witness["auxiliary"]) == 1
    (edge,) = witness["auxiliary"]
    (entry,) = query.as_member
    assert (
        entry.claim.parent,
        entry.claim.kind,
        entry.claim.weight,
        entry.claim.status,
        entry.claim.credence.raw.value,
    ) == (
        aliases[edge["parent"]],
        edge["kind"].lower(),
        edge["weight"],
        edge["status"].lower(),
        edge["credenceRaw"],
    )
    assert entry.primary_parent != entry.claim.parent
