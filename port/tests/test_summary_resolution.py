"""Recorded proposal resolution reaches the segment scorer with its evidence intact."""

import json

import pytest
from test_segment_summaries import account, spec

from storymodel.claim_basis import CalibratedClaim, RawClaimScore
from storymodel.cli import main
from storymodel.local_evidence import infer_accounts
from storymodel.model import Span, Support
from storymodel.segment_summaries import StatedSummary, SummaryGap
from storymodel.summary_resolution import (
    CalibratedSummary,
    SummaryBundle,
    SummaryProposal,
    SummaryResolutionRequest,
    resolve_summaries,
    verify_summary_resolution,
)


def proposal(source, text="amber", call="call-1", provider="first", value=0.6, **changes):
    fields = dict(
        text=text,
        call=call,
        provider=provider,
        model="reader",
        version="v1",
        evidence=(source.units[0].support,),
        raw=RawClaimScore(value=value, scorer="rating") if value is not None else None,
    )
    return SummaryProposal(**(fields | changes))


def calibration(p):
    return CalibratedClaim(model="synthetic-fit", probability=p)


def request(source, *proposals, calibrated=None, **kwargs):
    licenses = {
        text: CalibratedSummary(
            call=next(p.call for p in proposals if p.text == text),
            scorer="rating",
            claim=claim,
        )
        for text, claim in (calibrated or {}).items()
    }
    return SummaryResolutionRequest.for_account(
        source,
        {source.units[0].id: SummaryBundle(proposals=proposals, calibrated=licenses, **kwargs)},
    )


def entry(source, result):
    return result.projection.policy.summaries.entries[source.units[0].id]


def test_accepted_record_reaches_recall_inference_and_replays():
    source = account("source", "quartz")
    winner = proposal(source)
    rival = proposal(source, "cobalt", "call-2", value=0.1, disposition="alternative")
    batch = request(source, winner, rival, calibrated={"amber": calibration(0.7)})
    saved = resolve_summaries(source, batch)
    summary = entry(source, saved)
    assert isinstance(summary, StatedSummary)
    assert (summary.text, summary.credence.raw, summary.credence.calibrated) == (
        "amber",
        winner.raw,
        calibration(0.7),
    )
    assert [other.text for other in summary.alternatives] == ["cobalt"]
    for text, expected in (("amber", [0.5]), ("cobalt", []), ("quartz", [0.5])):
        recall = account("recall", text)
        inference = infer_accounts(source, recall, spec(recall, saved.projection.policy))
        assert [c.terms["semantic"] for c in inference.evidence.cells] == expected
    verify_summary_resolution(source, batch, saved)
    changed = request(source, winner, rival, calibrated={"amber": calibration(0.71)})
    with pytest.raises(ValueError):
        verify_summary_resolution(source, changed, saved)


@pytest.mark.parametrize(
    "probability,status,reason",
    [
        (0.39999, "rejected", "not-accepted"),
        (0.4, "alternatives", "not-accepted"),
        (0.69999, "alternatives", "not-accepted"),
        (0.7, "accepted", None),
    ],
)
def test_ordinary_calibration_thresholds(probability, status, reason):
    source = account("source", "quartz")
    batch = request(source, proposal(source), calibrated={"amber": calibration(probability)})
    resolved = resolve_summaries(source, batch)
    assert resolved.decisions[source.units[0].id].status == status
    selected = entry(source, resolved)
    if reason is None:
        assert isinstance(selected, StatedSummary)
    else:
        assert selected == SummaryGap(reason=reason)


def test_resolution_and_materialization_retain_different_gaps():
    source = account("source", "quartz")
    a = proposal(source)
    options = (
        (request(source), "not-proposed"),
        (request(source, a), "not-accepted"),
        (
            request(source, proposal(source, value=None), calibrated={"amber": calibration(0.9)}),
            "not-emitted",
        ),
        (
            request(
                source, a, calibrated={"amber": calibration(0.9)}, blocking_findings=("review",)
            ),
            "not-accepted",
        ),
        (
            request(
                source,
                a,
                calibrated={"amber": calibration(0.9)},
                structural_violations=("invalid",),
            ),
            "not-accepted",
        ),
    )
    for batch, gap in options:
        assert entry(source, resolve_summaries(source, batch)) == SummaryGap(reason=gap)


def test_a_rival_cannot_lend_its_calibration_or_direct_evidence():
    source = account("source", "quartz")
    a = proposal(source)
    b = proposal(source, "cobalt", "call-2", provider="second", value=0.1)
    batch = request(source, a, b, calibrated={"cobalt": calibration(1.0)})
    assert entry(source, resolve_summaries(source, batch)) == SummaryGap(reason="not-accepted")
    unsupported = a.model_copy(update={"evidence": ()})
    batch = request(source, unsupported, b, calibrated={"amber": calibration(1.0)})
    assert entry(source, resolve_summaries(source, batch)) == SummaryGap(reason="not-accepted")


def test_retries_and_provider_order_cannot_settle_a_tie():
    source = account("source", "quartz")
    original = proposal(source, value=0.5)
    retry = proposal(source, call="second-attempt", value=0.5)
    competing = proposal(source, "cobalt", "different-reader", "second", value=0.5)
    bases = {s: calibration(0.9) for s in ("amber", "cobalt")}
    for observations in (
        (competing, original),
        (competing, original, original),
        (original, retry, competing),
        (competing, retry, original),
    ):
        batch = request(source, *observations, calibrated=bases)
        out = resolve_summaries(source, batch)
        assert entry(source, out) == SummaryGap(reason="not-accepted")
        assert out.decisions[source.units[0].id].status == "alternatives"
    independent = proposal(source, call="third-reader", provider="third", value=0.5)
    batch = request(source, original, independent, competing, calibrated=bases)
    assert entry(source, resolve_summaries(source, batch)).text == "amber"


def test_foreign_or_invalid_losing_evidence_and_wrong_source_are_refused():
    source = account("source", "🌙 quartz")
    winner = proposal(source)
    batch = request(source, winner, calibrated={"amber": calibration(1.0)})
    with pytest.raises(ValueError):
        resolve_summaries(account("source", "other"), batch)
    for evidence in (
        (account("source", "other").units[0].support,),
        (Support(document=source.documents[0].id, spans=(Span(start=0, end=1),)),),
    ):
        bad = proposal(source, "cobalt", "call-2", disposition="alternative", evidence=evidence)
        with pytest.raises(ValueError):
            resolve_summaries(
                source, request(source, winner, bad, calibrated={"amber": calibration(1.0)})
            )


def test_cli_checks_grant_before_reading_records_and_verifies_saved_output(tmp_path, capsys):
    source = account("source", "quartz")
    batch = request(source, proposal(source), calibrated={"amber": calibration(1.0)})
    paths = [tmp_path / name for name in ("source.json", "batch.json", "result.json")]
    for model, path in zip((source, batch), paths[:2], strict=True):
        path.write_text(model.model_dump_json())
    args = list(map(str, paths))
    assert main(["summary-resolution", *args[:2], "--output", args[2]]) == 0
    assert json.loads(paths[2].read_text()) == resolve_summaries(source, batch).model_dump(
        mode="json"
    )
    assert main(["verify-summary-resolution", *args]) == 0
    paths[2].write_text("{}")
    assert main(["verify-summary-resolution", *args]) != 0
    paths[0].write_text(source.model_copy(update={"export_permission": "denied"}).model_dump_json())
    assert main(["summary-resolution", args[0], str(tmp_path / "missing.json")]) != 0
    assert "denies segment summary export" in capsys.readouterr().err


def test_different_score_scales_do_not_break_equal_provider_agreement():
    source = account("source", "quartz")
    first = proposal(source)
    second = proposal(
        source,
        "cobalt",
        "call-2",
        "second",
        raw=RawClaimScore(value=9700.0, scorer="different-scale"),
    )
    batch = request(source, first, second, calibrated={"amber": calibration(0.95)})
    assert entry(source, resolve_summaries(source, batch)) == SummaryGap(reason="not-accepted")


def test_empty_bundle_is_assessed_and_missing_bundle_is_unknown():
    source = account("source", "quartz")
    empty = resolve_summaries(source, SummaryResolutionRequest.for_account(source, {}))
    assert empty.decisions == {}
    assert empty.projection.policy.summaries.entries == {}
    declared = resolve_summaries(source, request(source))
    assert entry(source, declared) == SummaryGap(reason="not-proposed")
    alternative_only = resolve_summaries(
        source, request(source, proposal(source, disposition="alternative"))
    )
    assert entry(source, alternative_only) == SummaryGap(reason="not-accepted")


def test_calibration_is_bound_to_the_actual_call_and_score_scale():
    source = account("source", "quartz")
    a = proposal(source)
    other = proposal(source, "cobalt", "call-2", "second")
    for call, scorer in (("call-2", "rating"), ("unknown", "rating"), ("call-1", "another-scale")):
        with pytest.raises(ValueError):
            bundle = SummaryBundle(
                proposals=(a, other),
                calibrated={
                    "amber": CalibratedSummary(call=call, scorer=scorer, claim=calibration(0.99))
                },
            )
            resolve_summaries(
                source, SummaryResolutionRequest.for_account(source, {source.units[0].id: bundle})
            )


def test_shared_call_can_record_rivals_and_cannot_change_provider_identity():
    source = account("source", "quartz")
    a = proposal(source)
    b = proposal(source, "cobalt", disposition="alternative", value=None)
    resolved = resolve_summaries(
        source, request(source, a, b, calibrated={"amber": calibration(0.95)})
    )
    winner = entry(source, resolved)
    assert [alt.text for alt in winner.alternatives] == ["cobalt"]
    assert winner.alternatives[0].credence.raw is None
    with pytest.raises(ValueError):
        bad = b.model_copy(update={"provider": "imposter"})
        resolve_summaries(source, request(source, a, bad, calibrated={"amber": calibration(0.95)}))


def test_materialized_raw_score_is_from_the_licensed_call_even_when_scorer_is_shared():
    source = account("source", "quartz")
    first = proposal(source, call="earlier", value=0.99)
    measured = proposal(source, call="measured", value=0.43, provider="second")
    calibrated = CalibratedSummary(call="measured", scorer="rating", claim=calibration(0.9))
    for observations in ((first, measured), (measured, first)):
        batch = SummaryResolutionRequest.for_account(
            source,
            {
                source.units[0].id: SummaryBundle(
                    proposals=observations, calibrated={"amber": calibrated}
                )
            },
        )
        claim = entry(source, resolve_summaries(source, batch))
        assert claim.credence.raw == measured.raw
        assert claim.credence.calibrated == calibrated.claim


def test_unequal_comparable_raw_scores_can_order_equally_supported_wordings():
    source = account("source", "quartz")
    low = proposal(source, "amber", value=-8)
    high = proposal(source, "cobalt", call="second", provider="other", value=-2)
    batch = request(source, low, high, calibrated={"cobalt": calibration(0.8)})
    assert entry(source, resolve_summaries(source, batch)).text == "cobalt"


@pytest.mark.parametrize(
    "p,status", [(0.1, "rejected"), (0.5, "alternatives"), (0.95, "not-emitted")]
)
def test_raw_needed_only_after_probability_and_evidence_gates(p, status):
    source = account("source", "quartz")
    batch = request(source, proposal(source, value=None), calibrated={"amber": calibration(p)})
    saved = resolve_summaries(source, batch)
    assert saved.decisions[source.units[0].id].status == status
    assert entry(source, saved).reason == ("not-emitted" if p >= 0.7 else "not-accepted")


def test_one_rival_with_both_observation_types_keeps_its_actual_calibration():
    source = account("source", "quartz")
    records = (
        proposal(source),
        proposal(source, call="again", provider="another"),
        proposal(source, "cobalt", call="old", provider="rival1", value=0.03),
        proposal(source, "cobalt", call="licensed", provider="rival1", value=0.4),
        proposal(source, "cobalt", call="call-1", disposition="alternative", value=0.9),
    )
    bundle = SummaryBundle(
        proposals=records,
        calibrated={
            "amber": CalibratedSummary(call="call-1", scorer="rating", claim=calibration(0.8)),
            "cobalt": CalibratedSummary(call="licensed", scorer="rating", claim=calibration(0.6)),
        },
    )
    batch = SummaryResolutionRequest.for_account(source, {source.units[0].id: bundle})
    winner = entry(source, resolve_summaries(source, batch))
    (rival,) = winner.alternatives
    assert (winner.text, rival.text, rival.credence.raw) == ("amber", "cobalt", records[3].raw)
    assert rival.credence.calibrated == calibration(0.6)


def test_document_title_and_segment_proposals_compose_without_changing_other_claims():
    from storymodel.hierarchy import (
        HierarchyGroup,
        HierarchyRef,
        build_hierarchy,
        prepare_hierarchy,
    )
    from storymodel.source_transitions import SourceProjectionPolicy
    from storymodel.story_title import StoryTitleRequest, derive_story_title

    source = account("source", "quartz")
    row = source.units[0].id
    hierarchy = prepare_hierarchy(
        source,
        (
            HierarchyGroup(
                key="story", kind="story", members=(HierarchyRef(kind="anchor", key=row),)
            ),
        ),
    )
    root = build_hierarchy(source, hierarchy).root
    base = SourceProjectionPolicy(recipe="account-source-layers/v2", hierarchy=hierarchy)
    batch = request(source, proposal(source), calibrated={"amber": calibration(0.8)})
    scenes = resolve_summaries(source, batch.model_copy(update={"projection": base}))
    title = derive_story_title(
        source,
        StoryTitleRequest.for_source(
            source,
            document=source.documents[0].id,
            root=root,
            title="Cobalt",
            title_origin="editor",
            projection=scenes.projection.policy,
        ),
    )
    assert (
        title.projection.policy.summaries.entries[row]
        == scenes.projection.policy.summaries.entries[row]
    )
    assert title.projection.policy.summaries.entries[root].text == "Cobalt"
    for text, target in (("amber", row), ("cobalt", root)):
        recall = account("recall", text)
        inferred = infer_accounts(source, recall, spec(recall, title.projection.policy))
        assert [c.target for c in inferred.evidence.cells] == [target]
    # The caller explicitly reassesses only the row. The root retains its exact source claim.
    reassessed = resolve_summaries(
        source, request(source).model_copy(update={"projection": title.projection.policy})
    )
    assert reassessed.projection.policy.summaries.entries[row] == SummaryGap(reason="not-proposed")
    assert reassessed.projection.policy.summaries.entries[root] == title.summary


def test_reassessment_cannot_hide_a_foreign_prior_catalog():
    source = account("source", "quartz")
    other = account("source", "quartz", name="another")
    foreign = resolve_summaries(other, request(other)).projection.policy
    with pytest.raises(ValueError, match="another account snapshot"):
        resolve_summaries(source, request(source).model_copy(update={"projection": foreign}))
