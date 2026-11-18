import json
from itertools import product

import pytest

from storymodel.accounts import make_account
from storymodel.artifacts import publish_json
from storymodel.boundary_scores import (
    BoundaryLevel,
    BoundaryRequest,
    GapObservation,
    SignalWeight,
    SuppliedSignal,
    boundary_scores,
)
from storymodel.cli import main
from storymodel.model import Document, Span, Support, Unit
from storymodel.segmentation import (
    HierarchyAttachment,
    SegmentationRequest,
    SegmentRule,
    segment_boundaries,
    verify_segmentation,
)
from storymodel.source_transitions import SourceProjectionPolicy, project_source


def case(*, side="source"):
    doc = Document.create("repeat", side, "𐐀! AA! AA! AA! AA!")
    spans = tuple(Span(start=s, end=s + 3) for s in (0, 4, 8, 12, 16))
    units = tuple(
        Unit(
            kind="row" if side == "source" else "recall",
            support=Support(document=doc.id, spans=(s,)),
        )
        for s in reversed(spans)
    )
    account = make_account((doc,), units=units, export_permission="allowed")
    channels = tuple(
        SuppliedSignal(
            signal=s,
            document=doc.id,
            receipt_sha256="1" * 64,
            observations=tuple(
                GapObservation(left=left, right=right, value=v)
                for left, right, v in zip(spans, spans[1:], values)
                if v is not None
            ),
        )
        for s, values in (("semantic", (1, 0, 3, None)), ("location", (0, 3, 0, 0)))
    )
    scoring = BoundaryRequest(
        document=doc.id,
        stage="test",
        channels=channels,
        levels=(
            BoundaryLevel(level=2, weights=(SignalWeight(signal="location", weight=1),)),
            BoundaryLevel(level=1, weights=(SignalWeight(signal="semantic", weight=1),)),
        ),
    )
    req = SegmentationRequest(
        scoring=scoring,
        unscored="join",
        rules=(
            SegmentRule(level=1, threshold=1, kind="scene"),
            SegmentRule(level=2, threshold=3, kind="episode"),
        ),
        hierarchy=HierarchyAttachment(),
    )
    return account, req, spans


def ranges(partition):
    return [(r.start, r.stop) for r in partition.segments]


def test_nested_cuts_and_all_candidate_evidence_survive_selection():
    account, req, spans = case()
    result = segment_boundaries(account, req)
    fine, coarse = result.partitions
    assert result.boundaries == boundary_scores(account, req.scoring)
    assert result.sentences == spans
    assert fine.decisions == ("threshold-cut", "coarser-cut", "threshold-cut", "unscored-join")
    assert coarse.decisions == (
        "below-threshold",
        "threshold-cut",
        "below-threshold",
        "below-threshold",
    )
    assert ranges(fine) == [(0, 1), (1, 2), (2, 3), (3, 5)]
    assert ranges(coarse) == [(0, 2), (2, 5)]
    verify_segmentation(account, req, result)


@pytest.mark.parametrize("side", ["source", "recall"])
def test_tree_uses_original_ids_discontinuous_evidence_and_checked_projection(side):
    account, req, spans = case(side=side)
    h = segment_boundaries(account, req).hierarchy
    nodes = {n.anchor: n for n in h.nodes}
    assert all(u.id in nodes for u in account.units)
    end = nodes[h.groups["level-1/3-5"]]
    assert set(end.children) == {u.id for u in account.units[:2]}
    assert end.evidence[0].spans == spans[3:]
    assert end.parent == h.groups["level-2/2-5"]
    assert nodes[end.parent].parent == h.root == h.groups["story"]
    if side == "source":
        projection = project_source(
            account, SourceProjectionPolicy(recipe="account-source-layers/v2", hierarchy=h.spec)
        )
        assert set(h.groups.values()) <= {n.anchor for n in projection.nodes}


def test_exhaustive_small_partitions_match_independent_cut_oracle():
    account, req, _ = case()
    # Exercise all attainable fine/coarse patterns, including negative and exact ties,
    # independently deriving the contiguous runs from the labels on both sides of each sentence.
    for a, b in product((-1, 0, 1, 3, 4), repeat=2):
        rules = tuple(
            rule.model_copy(update={"threshold": t})
            for rule, t in zip(req.rules, (a, b), strict=True)
        )
        fine, coarse = segment_boundaries(
            account, req.model_copy(update={"rules": rules, "hierarchy": None})
        ).partitions
        fine_cuts = {i + 1 for i, v in enumerate([1, 0, 3]) if v >= a}
        coarse_cuts = {i + 1 for i, v in enumerate([0, 3, 0, 0]) if v >= b}
        for p, cuts in ((fine, fine_cuts | coarse_cuts), (coarse, coarse_cuts)):
            for i, j in product(range(5), repeat=2):
                together = any(lo <= min(i, j) and max(i, j) < hi for lo, hi in ranges(p))
                assert together == cuts.isdisjoint(range(min(i, j) + 1, max(i, j) + 1))


def test_singleton_empty_and_unscored_policies():
    for content, n in (("AA!", 1), ("", 0), ("  ", 0)):
        doc = Document.create("axis", "source", content)
        account = make_account((doc,))
        scores = BoundaryRequest(
            document=doc.id, stage="test", levels=(BoundaryLevel(level=0, weights=()),), channels=()
        )
        req = SegmentationRequest(
            scoring=scores,
            rules=(SegmentRule(level=0, kind="scene", threshold=0),),
            unscored="error",
        )
        res = segment_boundaries(account, req)
        assert len(res.sentences) == n and res.boundaries.gaps == ()
        assert ranges(res.partitions[0]) == ([(0, 1)] if n else [])
        if not n:
            assert (
                segment_boundaries(
                    account, req.model_copy(update={"hierarchy": HierarchyAttachment()})
                ).hierarchy.roots
                == ()
            )
    account, req, _ = case()
    with pytest.raises(ValueError, match="after sentence 3 at level 1: no-contributing-signal"):
        segment_boundaries(account, req.model_copy(update={"unscored": "error"}))


def test_attachment_refuses_invented_or_split_occurrences_and_preserves_parentage():
    account, req, spans = case()
    doc = account.documents[0]
    for units, msg in (
        (account.units[:-1], "no existing occurrence"),
        (
            (*account.units, Unit(kind="row", support=Support(document=doc.id, spans=spans[:2]))),
            "single finest segment",
        ),
    ):
        changed = make_account((doc,), units=units)
        assert (
            len(segment_boundaries(changed, req.model_copy(update={"hierarchy": None})).sentences)
            == 5
        )
        with pytest.raises(ValueError, match=msg):
            segment_boundaries(changed, req)
    peer = Document.create("peer", "source", "AA!")
    foreign = Unit(kind="row", support=Support(document=peer.id, spans=spans[:1]))
    with pytest.raises(ValueError, match="outside the segmented document"):
        segment_boundaries(make_account((doc, peer), units=(*account.units, foreign)), req)
    scene = Unit(kind="scene", support=Support(document=doc.id, spans=spans[-2:]))
    child = Unit(kind="row", support=account.units[0].support, parent=scene.id)
    changed = make_account((doc,), units=(scene, child, *account.units[1:]))
    tree = segment_boundaries(changed, req).hierarchy
    assert {n.anchor: n.parent for n in tree.nodes}[child.id] == scene.id


def test_withholding_changes_selection_and_replay_refuses_prior_result():
    account, req, _ = case()
    original = segment_boundaries(account, req)
    scoring = req.scoring.model_copy(update={"withheld": (req.scoring.channels[1].id,)})
    withheld = req.model_copy(update={"scoring": scoring})
    fine, coarse = segment_boundaries(account, withheld).partitions
    assert ranges(coarse) == [(0, 5)]
    assert ranges(fine) == [(0, 1), (1, 3), (3, 5)]
    with pytest.raises(ValueError, match="replayed"):
        verify_segmentation(account, withheld, original)
    for rules in (req.rules[::-1], req.rules * 2, (req.rules[0].model_copy(update={"level": 5}),)):
        with pytest.raises(ValueError, match="selection"):
            segment_boundaries(account, req.model_copy(update={"rules": rules}))


def test_cli_export_replay_and_grant(tmp_path, capsys):
    account, req, _ = case()
    a, s, r = [tmp_path / x for x in ("account", "spec", "result")]
    publish_json(a, account.model_dump(mode="json"))
    publish_json(s, req.model_dump(mode="json"))
    assert main(["segment-boundaries", str(a), str(s), "--output", str(r)]) == 0
    data = json.loads(r.read_bytes())
    assert data == segment_boundaries(account, req).model_dump(mode="json")
    verify = ["verify-segment-boundaries", str(a), str(s), str(r)]
    assert main(verify) == 0
    data["partitions"][0]["decisions"][1] = "below-threshold"
    r.write_text(json.dumps(data))
    assert main(verify) == 2 and "replayed" in capsys.readouterr().err
    publish_json(
        tmp_path / "denied",
        account.model_copy(update={"export_permission": "denied"}).model_dump(mode="json"),
    )
    assert (
        main(["segment-boundaries", str(tmp_path / "denied"), "absent"]) == 2
        and "denies" in capsys.readouterr().err
    )


def test_segment_with_declared_situation_membership_feeds_local_recall_scoring():
    from storymodel.hierarchy import SituationMembership
    from storymodel.local_evidence import LocalEvidenceSpec, RecallSelection, derive_local_evidence
    from storymodel.model import Event

    account, req, _ = case()
    unit = account.units[0]
    event = Event(
        side="source", context=account.contexts[0].id, predicate="AA", evidence=(unit.support,)
    )
    account = make_account(account.documents, units=account.units, events=(event,))
    attachment = HierarchyAttachment(
        memberships=(SituationMembership(situation=event.id, unit=unit.id),)
    )
    h = segment_boundaries(account, req.model_copy(update={"hierarchy": attachment})).hierarchy
    nodes = {n.anchor: n for n in h.nodes}
    assert nodes[event.id].parent == unit.id
    selected = h.groups["level-1/3-5"]
    assert nodes[unit.id].parent == selected
    recall, _, _ = case(side="recall")
    evidence = derive_local_evidence(
        account,
        recall,
        LocalEvidenceSpec(
            units=(RecallSelection(unit=recall.units[0].id, targets=(selected,)),),
            projection=SourceProjectionPolicy(recipe="account-source-layers/v2", hierarchy=h.spec),
        ),
    )
    cell = next(c for c in evidence.cells if c.target == selected)
    assert cell.measured and cell.terms and not cell.excluded
