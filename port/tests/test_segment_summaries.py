"""A segment's optional description has its own evidence and a measurable scoring role."""

import json

import pytest

from storymodel.accounts import make_account
from storymodel.claim_basis import ClaimCredence
from storymodel.cli import main
from storymodel.hierarchy import HierarchyGroup, HierarchyRef, build_hierarchy, prepare_hierarchy
from storymodel.local_evidence import (
    LocalEvidenceSpec,
    RecallSelection,
    SemanticCell,
    SemanticEstimate,
    derive_local_evidence,
    infer_accounts,
    verify_account_inference,
)
from storymodel.model import Document, Span, Support, Unit
from storymodel.segment_summaries import (
    SegmentSummaries,
    StatedSummary,
    SummaryAlternative,
    SummaryGap,
)
from storymodel.source_transitions import SourceProjectionPolicy, project_source


def account(side, text, name=None):
    doc = Document.create(name or side, side, text)
    support = Support(
        document=doc.id, spans=(Span(start=0, end=len(text.encode("utf-16-le")) // 2),)
    )
    unit = Unit(kind="row" if side == "source" else "recall", support=support)
    return make_account((doc,), units=(unit,), export_permission="allowed")


def stated(source):
    return StatedSummary(
        text="amber",
        status="hypothesized",
        evidence=(source.units[0].support,),
        origin="fixture",
        procedure="review",
        alternatives=(SummaryAlternative(text="cobalt", credence=ClaimCredence()),),
    )


def policy(source, entry, *, segment=None, hierarchy=None):
    entries = {segment or source.units[0].id: entry} if entry is not None else {}
    return SourceProjectionPolicy(
        recipe="account-source-layers/v4",
        hierarchy=hierarchy,
        summaries=SegmentSummaries.for_account(source, entries),
    )


def spec(recall, projection, targets=None):
    return LocalEvidenceSpec(
        units=(RecallSelection(unit=recall.units[0].id, targets=targets),),
        projection=projection,
    )


def test_accepted_summary_reaches_retrieval_local_score_and_posterior(tmp_path):
    source, recall = account("source", "quartz"), account("recall", "amber")
    row = source.units[0].id
    selected = spec(recall, policy(source, stated(source)))
    result = infer_accounts(source, recall, selected)
    assert [(n.target, n.score) for n in result.evidence.retrieval[0].nominations] == [(row, 0.5)]
    (cell,) = result.evidence.cells
    assert cell.terms["semantic"] == 0.5
    assert any(
        m.state == cell.state.id and m.probability > 0 for m in result.inference.posterior[0].mass
    )

    baseline = spec(recall, policy(source, None))
    assert not infer_accounts(source, recall, baseline).evidence.retrieval[0].nominations
    with pytest.raises(ValueError):
        verify_account_inference(source, recall, baseline, result)

    inputs = [tmp_path / (name + ".json") for name in ("source", "recall", "spec")]
    for path, value in zip(inputs, (source, recall, selected), strict=True):
        path.write_text(value.model_dump_json())
    output = tmp_path / "result.json"
    assert main(["infer-accounts", *map(str, inputs), "--output", str(output)]) == 0
    assert json.loads(output.read_text()) == result.model_dump(mode="json")
    assert main(["verify-account-inference", *map(str, inputs), str(output)]) == 0


@pytest.mark.parametrize("reason", ["not-proposed", "not-accepted", "not-emitted"])
def test_gap_keeps_source_support_and_adds_no_searchable_label(reason):
    source = account("source", "quartz")
    projection = policy(source, SummaryGap(reason=reason))
    row = source.units[0].id
    for text in ("quartz", "amber", reason):
        recall = account("recall", text)
        evidence = derive_local_evidence(source, recall, spec(recall, projection))
        assert [n.target for n in evidence.retrieval[0].nominations] == (
            [row] if text == "quartz" else []
        )
        supplied = derive_local_evidence(source, recall, spec(recall, projection, (row,)))
        assert supplied.cells[0].terms["semantic"] == (0.0 if text == "quartz" else 1.0)
        assert supplied.sequence.projection.policy.summaries.entries[row].reason == reason


def test_generated_group_owns_its_summary_and_rivals_remain_inspectable():
    source = account("source", "quartz")
    row = source.units[0].id
    group = HierarchyGroup(
        key="episode", kind="episode", members=(HierarchyRef(kind="anchor", key=row),)
    )
    tree = prepare_hierarchy(source, (group,))
    segment = build_hierarchy(source, tree).groups["episode"]
    projection = policy(source, stated(source), segment=segment, hierarchy=tree)
    recall = account("recall", "amber")
    result = derive_local_evidence(source, recall, spec(recall, projection))
    assert [cell.target for cell in result.cells] == [segment]
    saved = result.sequence.projection
    assert saved.schema_version == "storymodel.source-projection/v4"
    assert saved.policy.summaries.entries[segment].alternatives[0].text == "cobalt"
    assert (
        saved.nodes
        == project_source(
            source, SourceProjectionPolicy(recipe="account-source-layers/v2", hierarchy=tree)
        ).nodes
    )
    rival = account("recall", "cobalt")
    assert not derive_local_evidence(source, rival, spec(rival, projection)).cells
    with pytest.raises(ValueError):
        project_source(source, projection.model_copy(update={"hierarchy": None}))


def test_supplied_semantic_distance_remains_independent_of_summary_nomination():
    source, recall = account("source", "quartz"), account("recall", "amber")
    measurement = SemanticCell(
        unit=recall.units[0].id,
        target=source.units[0].id,
        estimate=SemanticEstimate(status="observed", value=0.125),
    )
    selected = spec(recall, policy(source, stated(source))).model_copy(
        update={"semantic": "table", "semantic_cells": (measurement,)}
    )
    result = derive_local_evidence(source, recall, selected)
    assert result.retrieval[0].nominations[0].score == 0.5
    assert result.cells[0].terms["semantic"] == 0.125


def test_projection_rechecks_every_claim_against_the_actual_source():
    source = account("source", "🟧 quartz")
    projection = policy(source, stated(source))
    with pytest.raises(ValueError):
        project_source(account("source", "🟧 quartz", "another"), projection)
    for citation in (
        Support(document=source.documents[0].id, spans=(Span(start=1, end=2),)),
        account("recall", "other").units[0].support,
    ):
        with pytest.raises(ValueError):
            summary = stated(source).model_copy(update={"evidence": (citation,)})
            project_source(source, policy(source, summary))
    with pytest.raises(ValueError):
        summary = stated(source).model_copy(
            update={
                "status": "structurally-derived",
                "evidence": (),
                "premises": ("foreign-claim",),
            }
        )
        project_source(source, policy(source, summary))
    with pytest.raises(ValueError):
        project_source(source, policy(source, stated(source), segment="missing"))


def test_older_policy_wire_excludes_summaries_and_v4_requires_explicit_catalog():
    source = account("source", "quartz")
    for projection in (
        SourceProjectionPolicy(),
        SourceProjectionPolicy(
            recipe="account-source-layers/v2", hierarchy=prepare_hierarchy(source)
        ),
        SourceProjectionPolicy(recipe="account-source-layers/v3"),
    ):
        wire = projection.model_dump(mode="json")
        assert "summaries" not in wire
        with pytest.raises(ValueError):
            SourceProjectionPolicy.model_validate_json(json.dumps({**wire, "summaries": None}))
    for data in ({}, {"summaries": None}):
        with pytest.raises(ValueError):
            SourceProjectionPolicy.model_validate({"recipe": "account-source-layers/v4", **data})


def test_inferred_summary_can_cite_its_member_and_preserves_participant_terms():
    from test_local_evidence import rich

    source = rich(
        "source",
        "quartz",
        (("row", 0, 6, None),),
        (("quartz", 0, 6, "positive", "asserted", (("agent", "ochre"),)),),
    )
    row, state = source.units[0], source.states[0]
    summary = StatedSummary(
        text="amber",
        status="structurally-derived",
        premises=(state.id,),
        origin="fixture",
        procedure="member-description",
    )
    projection = policy(source, summary).model_copy(update={"memberships": {state.id: row.id}})
    for token in ("quartz", "amber", "ochre"):
        recall = account("recall", token)
        evidence = derive_local_evidence(source, recall, spec(recall, projection))
        cell = next(c for c in evidence.cells if c.target == row.id)
        assert cell.terms["semantic"] == pytest.approx(2 / 3)
    with pytest.raises(ValueError):
        project_source(source, policy(source, summary, segment=state.id))


def test_selected_and_rival_text_require_distinct_nonblank_readings():
    source = account("source", "quartz")
    summary = stated(source)
    for updates in (
        {"text": "  "},
        {"text": "cobalt"},
        {"alternatives": summary.alternatives * 2},
        {"evidence": ()},
        {"status": "human-adjudicated"},
        {"status": "world-knowledge-inferred", "premises": ()},
    ):
        with pytest.raises(ValueError):
            StatedSummary.model_validate(summary.model_copy(update=updates))
    with pytest.raises(ValueError):
        SummaryAlternative(text="\t")


def test_summary_projection_preserves_context_specific_temporal_edges():
    from test_chronology import _account, _claim

    from storymodel.rich_account import validate_rich_account

    source = _account(root_events=True)
    root = next(frame for frame in source.contexts if frame.kind == "narrated")
    belief = next(frame for frame in source.contexts if frame.kind != "narrated")
    a, b, _ = (s.id for s in source._situations())
    admitted = validate_rich_account(
        source.model_copy(
            update={
                "temporal_relations": (
                    _claim(source, a, b, "before", context=root.id),
                    _claim(source, b, a, "before", context=belief.id),
                )
            }
        )
    )
    projected = project_source(admitted, policy(admitted, None))
    assert {(e.source, e.target) for e in projected.edges if e.layer == "world-time"} == {(a, b)}


def test_lexical_distances_match_pinned_scala_witness():
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "evidence/segment-summaries/results.json"
    rows = json.loads(path.read_text())["rows"]
    assert {r["case"] for r in rows} == {"stated", "not-proposed", "not-accepted", "not-emitted"}
    source = account("source", "anchor")
    segment = source.units[0].id
    for row in rows:
        if row["case"] == "stated":
            summary = StatedSummary(
                text="violetmarker",
                status="hypothesized",
                evidence=(source.units[0].support,),
                origin="fixture",
                procedure="synthetic",
                alternatives=(SummaryAlternative(text="ambermarker"),),
            )
            assert (summary.text, None) == (row["accepted"], row["gap"])
        else:
            summary = SummaryGap(reason=row["case"])
            assert (None, summary.reason) == (row["accepted"], row["gap"])
        projection = policy(source, summary)
        for name, token in (
            ("supportDistance", "anchor"),
            ("winnerDistance", "violetmarker"),
            ("rivalDistance", "ambermarker"),
        ):
            recall = account("recall", token)
            result = derive_local_evidence(source, recall, spec(recall, projection, (segment,)))
            assert result.cells[0].terms["semantic"] == row[name], (row["case"], token)


def test_stated_and_gap_records_require_a_wire_tag():
    source = account("source", "quartz")
    for entry in (stated(source), SummaryGap(reason="not-emitted")):
        catalog = SegmentSummaries.for_account(source, {source.units[0].id: entry})
        wire = catalog.model_dump(mode="json")
        del wire["entries"][source.units[0].id]["kind"]
        with pytest.raises(ValueError):
            SegmentSummaries.model_validate_json(json.dumps(wire))
