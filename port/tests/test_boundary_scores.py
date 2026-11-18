import json
from pathlib import Path
from sys import float_info

import pytest

from storymodel.accounts import make_account
from storymodel.boundary_scores import (
    BoundaryLevel,
    BoundaryRequest,
    CustomSignal,
    GapObservation,
    SentenceChange,
    SignalWeight,
    SuppliedSignal,
    boundary_scores,
    verify_boundary_scores,
)
from storymodel.feature_lineage import FeatureLineageRequest, feature_lineage
from storymodel.feature_windows import Lexicon
from storymodel.model import Document, Span
from storymodel.surface_windows import SurfaceWindowSpec


def span(start, end):
    return Span(start=start, end=end)


def level(n=1, **weights):
    return BoundaryLevel(
        level=n, weights=tuple(SignalWeight(signal=k, weight=v) for k, v in weights.items())
    )


def case():
    doc = Document.create("boundary", "source", "AA! BB? CC.")
    account = make_account((doc,), export_permission="allowed")
    norm = Lexicon(name="rating", units="points", entries={"aa": 0.0, "bb": 0.8, "cc": 0.8})
    recipe = SurfaceWindowSpec(
        document=doc.id, basis="sentences", width=1, measure="lexicon", lexicon=norm
    )
    change = SentenceChange(signal="semantic", recipe=recipe)
    a, b, c = span(0, 3), span(4, 7), span(8, 11)
    place = SuppliedSignal(
        signal="location",
        document=doc.id,
        receipt_sha256="a" * 64,
        observations=(
            GapObservation(left=b, right=c, value=0),
            GapObservation(left=a, right=b, value=1),
        ),
    )
    affect = SuppliedSignal(
        signal="affect",
        document=doc.id,
        receipt_sha256=place.receipt_sha256,
        observations=(GapObservation(left=a, right=b, value=None, missing_reason="excluded"),),
    )
    request = BoundaryRequest(
        document=doc.id,
        stage="hierarchy",
        channels=(change, place, affect),
        levels=(level(semantic=2.0, location=1.0, affect=5.0), level(2)),
        analysis=(norm.id, place.id, affect.id),
    )
    return account, request


def test_jvm_baseline_level_scores_and_actual_feature_use():
    jvm = json.loads((Path(__file__).parents[1] / "evidence/boundary-use/results.json").read_text())
    rows = {r["case"]: r for r in jvm["rows"]}
    account, req = case()
    result = boundary_scores(account, req)
    first, second = result.gaps
    score, absent = first.scores
    assert (first.left, first.right, second.right) == (span(0, 3), span(4, 7), span(8, 11))
    assert score.raw_score == rows["ordinary"]["rawScore"] == 2.6
    assert [x.signal for x in score.contributors] == ["semantic", "location"]
    assert set(rows["ordinary"]["recorded"]) == {"smooth", "place"}
    assert (
        [k in {o.analysis for o in score.overlaps} for k in req.analysis]
        == [rows["ordinary"][key] for key in ("warnRaw", "warnPlace", "warnAffect")]
        == [True, True, False]
    )
    assert (absent.raw_score, absent.status, absent.contributors) == (
        rows["missing-level"]["rawScore"],
        "no-contributing-signal",
        (),
    )
    assert first.readings[-1].reason == "excluded" and second.readings[-1].reason == "unsupplied"
    z = (
        boundary_scores(account, req.model_copy(update={"levels": (level(location=1),)}))
        .gaps[1]
        .scores[0]
    )
    assert z.raw_score == rows["observed-zero"]["rawScore"] == 0.0
    assert len(z.contributors) == len(z.overlaps) == 1
    verify_boundary_scores(account, req, result)


def test_withheld_ancestor_actually_removes_the_term_from_the_score():
    account, req = case()
    change, place, _ = req.channels
    source = (
        feature_lineage(account, FeatureLineageRequest(specs=(change.recipe,)))
        .outputs[0]
        .measurement
    )
    for withheld in (change.recipe.lexicon.id, source):
        result = boundary_scores(account, req.model_copy(update={"withheld": (withheld,)}))
        assert result.bindings[0].source == source
        assert result.bindings[0].withheld_by == (withheld,)
        score = result.gaps[0].scores[0]
        assert score.raw_score == 1.0
        assert [c.source for c in score.contributors] == [place.id]
        assert [(o.analysis, o.shared) for o in score.overlaps] == [(place.id, (place.id,))]
    rows = json.loads(
        (Path(__file__).parents[1] / "evidence/boundary-use/results.json").read_text()
    )["rows"]
    scala = next(r for r in rows if r["case"] == "excluded-smooth")
    assert scala["rawScore"] == 2.6 and scala["effective"] == ["place"] and not scala["warnRaw"]


def test_no_score_for_zero_weights_or_missing_readings():
    account, req = case()
    result = boundary_scores(
        account, req.model_copy(update={"levels": (level(semantic=0, affect=3),)})
    )
    for gap in result.gaps:
        (s,) = gap.scores
        assert (s.raw_score, s.status, s.contributors, s.overlaps) == (
            None,
            "no-contributing-signal",
            (),
            (),
        )
    rows = json.loads(
        (Path(__file__).parents[1] / "evidence/boundary-use/results.json").read_text()
    )["rows"]
    scala = next(r for r in rows if r["case"] == "zero-weight-only")
    assert (scala["rawScore"], scala["entries"], scala["effective"]) == (0.0, 1, [])


def test_declared_multi_input_signal_shares_scientific_ancestors_only():
    account, req = case()
    change, place, affect = req.channels
    spec = change.recipe.model_copy(update={"reducer": "sum"})
    unrelated = SurfaceWindowSpec(document=req.document, width=2)
    refs = FeatureLineageRequest(specs=(spec, unrelated))
    sibling, independent = (o.measurement for o in feature_lineage(account, refs).outputs)
    imported = SuppliedSignal(
        signal=CustomSignal(namespace="test", label="combined"),
        document=req.document,
        receipt_sha256=place.receipt_sha256,
        inputs=(place.id, sibling),
        observations=place.observations,
    )
    req = req.model_copy(
        update={
            "channels": (*req.channels, imported),
            "reference_features": refs,
            "analysis": (sibling, independent, affect.id, place.id),
            "levels": (
                BoundaryLevel(
                    level=0,
                    weights=(
                        SignalWeight(signal=imported.signal, weight=2),
                        SignalWeight(signal=change.signal, weight=-1),
                    ),
                ),
            ),
        }
    )
    score = boundary_scores(account, req).gaps[0].scores[0]
    assert score.raw_score == 1.2
    assert {o.analysis for o in score.overlaps} == {sibling, place.id}
    assert any(
        change.recipe.lexicon.id in o.shared for o in score.overlaps if o.analysis == sibling
    )
    result = boundary_scores(
        account, req.model_copy(update={"withheld": (change.recipe.lexicon.id,)})
    )
    assert [b.signal for b in result.bindings if b.withheld_by] == [change.signal, imported.signal]
    assert result.gaps[0].scores[0].status == "no-contributing-signal"


def test_exact_weighting_preserves_representable_result_and_reports_range_failure():
    account, req = case()
    change = req.channels[0]
    norm = Lexicon(
        name="extreme", units="points", entries={"aa": -float_info.max, "bb": float_info.max}
    )
    change = SentenceChange(
        signal="semantic", recipe=change.recipe.model_copy(update={"lexicon": norm})
    )
    req = req.model_copy(
        update={
            "analysis": (norm.id,),
            "channels": (change,),
            "levels": (level(0, semantic=0.5), level(1, semantic=1.0)),
        }
    )
    first, second = boundary_scores(account, req).gaps
    assert first.readings[0].status == "unrepresentable"
    assert first.scores[0].raw_score == float_info.max
    assert first.scores[1].status == "unrepresentable" and first.scores[1].raw_score is None
    assert first.scores[1].contributors and not first.scores[1].overlaps
    assert second.readings[0].status == "missing" and "all-missing" in second.readings[0].reason
    assert second.scores[0].status == "no-contributing-signal"


def test_input_validation_identity_and_replay():
    account, req = case()
    change, place, affect = req.channels
    same = SuppliedSignal(
        **{
            **place.model_dump(exclude={"id", "observations"}),
            "observations": tuple(reversed(place.observations)),
        }
    )
    assert same.id == place.id
    with pytest.raises(ValueError, match="duplicate supplied"):
        SuppliedSignal(
            **{
                **place.model_dump(exclude={"id", "observations"}),
                "observations": place.observations * 2,
            }
        )
    for pair in ((span(0, 3), span(8, 11)), (span(4, 7), span(0, 3))):
        bad = SuppliedSignal(
            signal="location",
            document=req.document,
            receipt_sha256=place.receipt_sha256,
            observations=(GapObservation(left=pair[0], right=pair[1], value=1),),
        )
        with pytest.raises(ValueError, match="adjacent"):
            boundary_scores(
                account, req.model_copy(update={"channels": (change, bad, affect), "analysis": ()})
            )
    for edits, msg in (
        ({"document": "other"}, "selected document"),
        ({"analysis": ("outside",)}, "unknown"),
        ({"channels": req.channels * 2}, "duplicate"),
        ({"levels": (level(goals=2),)}, "declared"),
    ):
        with pytest.raises(ValueError, match=msg):
            boundary_scores(account, req.model_copy(update=edits))
    with pytest.raises(ValueError, match="finite"):
        SignalWeight(signal="affect", weight=float("inf"))
    with pytest.raises(ValueError, match="sentence basis"):
        SentenceChange(signal="affect", recipe=SurfaceWindowSpec(document=req.document, width=2))
    actual = boundary_scores(account, req)
    with pytest.raises(ValueError, match="replayed"):
        verify_boundary_scores(account, req, actual.model_copy(update={"gaps": actual.gaps[:1]}))


def test_supplementary_character_sentence_coordinates_and_single_sentence():
    for text, expected in (("𐐀! BB.", [(span(0, 3), span(4, 7))]), ("AA.", [])):
        doc = Document.create("coords", "recall", text)
        account = make_account((doc,), export_permission="allowed")
        req = BoundaryRequest(document=doc.id, stage="test", channels=(), levels=(level(),))
        assert [(g.left, g.right) for g in boundary_scores(account, req).gaps] == expected


def test_cancellation_survives_overflow_and_underflow_stays_distinct_from_zero():
    account, req = case()
    original = req.channels[1]

    def supplied(signal, value):
        return SuppliedSignal(
            signal=signal,
            document=req.document,
            receipt_sha256=original.receipt_sha256,
            observations=(GapObservation(left=span(0, 3), right=span(4, 7), value=value),),
        )

    a, b, c = (
        supplied("location", float_info.max),
        supplied("affect", float_info.max),
        supplied("goals", 5e-324),
    )
    result = boundary_scores(
        account,
        req.model_copy(
            update={
                "analysis": (),
                "channels": (a, b, c),
                "levels": (level(0, location=2, affect=-2), level(1, goals=0.5)),
            }
        ),
    )
    cancel, tiny = result.gaps[0].scores
    assert (cancel.raw_score, len(cancel.contributors)) == (0.0, 2)
    assert tiny.status == "unrepresentable" and tiny.raw_score is None
