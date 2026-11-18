import json
import math
from pathlib import Path

import pytest

from storymodel.accounts import make_account
from storymodel.evidence_features import EvidenceFeatureSpec, evidence_features
from storymodel.feature_windows import Lexicon
from storymodel.model import Context, Detail, Document, Event, Span, Support, Unit
from storymodel.serialization import digest
from storymodel.surface_windows import TokenFeatureTrack, TokenMeasurement


def support(doc, *pairs):
    return Support(document=doc.id, spans=tuple(Span(start=a, end=b) for a, b in pairs))


def graph():
    doc = Document.create("test", "recall", "AAAA BB CC DD")
    ctx = Context(side="recall", kind="narrated")
    unit = Unit(kind="recall", support=support(doc, (0, 13)))
    event = Event(
        side="recall",
        context=ctx.id,
        predicate="P",
        evidence=(support(doc, (11, 13)), support(doc, (0, 1), (3, 4)), support(doc, (12, 13))),
    )
    detail = Detail(
        unit=unit.id,
        kind="event",
        content="test",
        address="target",
        support=support(doc, (0, 1)),
        event=event.id,
    )
    account = make_account(
        (doc,), contexts=(ctx,), units=(unit,), events=(event,), details=(detail,)
    )
    return account, doc, unit, event, account.details[0]


def supplied(doc, values):
    bounds = [(0, 4), (5, 7), (8, 10), (11, 13)]
    return TokenFeatureTrack(
        document=doc.id,
        name="scores",
        units="rating",
        producer="control",
        receipt_sha256=digest("external fixture"),
        observations=tuple(
            TokenMeasurement(
                span=Span(start=a, end=b), status="observed", value=value, weight=weight
            )
            for (a, b), (value, weight) in zip(bounds, values, strict=True)
            if value is not None
        ),
    )


@pytest.mark.parametrize(
    "reducer,expected",
    [
        ("mean", 5),
        ("sum", 10),
        ("maximum", 8),
        ("variance", 9),
        ("slope", 2),
        ("weighted-mean", 6.5),
    ],
)
def test_discontinuous_claim_uses_the_union_and_original_token_positions(reducer, expected):
    account, doc, unit, event, detail = graph()
    feature = supplied(doc, [(2, 1), (1000, 1), (-2000, 1), (8, 3)])
    spec = EvidenceFeatureSpec(
        document=doc.id, targets=(event.id, detail.id, unit.id), measure=feature, reducer=reducer
    )
    result = evidence_features(account, spec)
    claim, atom, parent = result.rows
    assert [(r.kind, r.target) for r in result.rows] == [
        ("situation", event.id),
        ("detail", detail.id),
        ("unit", unit.id),
    ]
    assert claim.evidence == event.evidence
    assert claim.token_ranges == ((0, 1), (3, 4))
    assert (claim.eligible, claim.observed, claim.status, claim.value) == (
        2,
        2,
        "observed",
        expected,
    )
    assert atom.token_ranges == ((0, 1),) and parent.token_ranges == ((0, 4),)
    assert claim.value != parent.value
    assert [s["weight"] for s in result.model_dump(mode="json")["samples"]] == [1, 1, 1, 3]


def test_coverage_counts_only_the_selected_tokens_and_respects_missing_policy():
    account, doc, _, event, _ = graph()
    feature = supplied(doc, [(0, 0), (100, 1), (100, 1), (None, None)])
    spec = EvidenceFeatureSpec(
        document=doc.id, targets=(event.id,), measure=feature, min_coverage=0.5
    )
    row = evidence_features(account, spec).rows[0]
    assert (row.eligible, row.observed, row.status, row.value) == (2, 1, "observed", 0)
    for updates, status in [
        ({"min_coverage": math.nextafter(0.5, 1)}, "below-coverage"),
        ({"reducer": "weighted-mean"}, "zero-total-weight"),
    ]:
        assert evidence_features(account, spec.model_copy(update=updates)).rows[0].status == status
    with pytest.raises(ValueError, match="1 missing eligible"):
        evidence_features(
            account, spec.model_copy(update={"fail_on_missing": True, "min_coverage": 0.0})
        )


def test_whitespace_nonlexical_and_lexical_without_rating_remain_distinct():
    doc = Document.create("space", "source", "AA .")
    units = tuple(Unit(kind="row", support=support(doc, p)) for p in [(2, 3), (3, 4), (0, 2)])
    account = make_account((doc,), units=units)
    norm = Lexicon(name="unknown", units="rating", entries={"bb": 2})
    spec = EvidenceFeatureSpec(document=doc.id, targets=tuple(u.id for u in units), measure=norm)
    rows = evidence_features(account, spec).rows
    assert [(r.eligible, r.observed, r.status, r.value) for r in rows] == [
        (0, 0, "no-overlapping-tokens", None),
        (0, 0, "ineligible", None),
        (1, 0, "all-missing", None),
    ]
    assert [r.token_ranges for r in rows] == [(), ((1, 2),), ((0, 1),)]
    empty = evidence_features(account, spec.model_copy(update={"targets": ()}))
    assert empty.rows == () and len(empty.samples) == 2


def test_reject_unknown_duplicate_cross_document_targets_and_foreign_track():
    account, doc, unit, event, _ = graph()
    spec = EvidenceFeatureSpec(document=doc.id, targets=(unit.id,))
    with pytest.raises(ValueError, match="duplicate graph"):
        evidence_features(account, spec.model_copy(update={"targets": (unit.id, unit.id)}))
    with pytest.raises(ValueError, match="unknown situation"):
        evidence_features(account, spec.model_copy(update={"targets": (doc.id,)}))
    other = Document.create("other", "recall", doc.text)
    mixed = Event(
        side="recall",
        context=event.context,
        predicate="cross-document",
        evidence=(event.evidence[0], support(other, (0, 1))),
    )
    extended = make_account((doc, other), events=(mixed,), contexts=account.contexts)
    with pytest.raises(ValueError, match="all target evidence"):
        evidence_features(extended, spec.model_copy(update={"targets": (mixed.id,)}))
    foreign = supplied(other, [(0, 1)] * 4)
    with pytest.raises(ValueError, match="different document"):
        evidence_features(account, spec.model_copy(update={"measure": foreign}))


def test_utf16_boundaries_and_document_wide_frequency():
    doc = Document.create("unicode", "recall", "𐐀 aa AA")
    item = Unit(kind="recall", support=support(doc, (0, 2), (6, 8)))
    account = make_account((doc,), units=(item,))
    spec = EvidenceFeatureSpec(document=doc.id, targets=(item.id,), measure="type-frequency")
    row = evidence_features(account, spec).rows[0]
    assert (row.token_ranges, row.value) == (((0, 1), (2, 3)), 1.5)


def test_selected_native_support_is_refused_but_text_owner_in_mixed_account_can_be_scored():
    from test_native_assessment_version import native_assessment_account

    native, paired = native_assessment_account()
    text_unit = next(u for u in paired.units if u.kind == "recall")
    recipe = EvidenceFeatureSpec(document=text_unit.support.document, targets=(text_unit.id,))
    assert evidence_features(paired, recipe).rows[0].status == "observed"
    with pytest.raises(ValueError, match="requires text evidence"):
        evidence_features(paired, recipe.model_copy(update={"targets": (native.units[0].id,)}))


def test_account_aggregates_match_scala_support_coverage_and_estimates():
    witness = json.loads(
        (Path(__file__).parents[1] / "evidence/evidence-features/results.json").read_bytes()
    )
    doc = Document.create("scala-fixture", "source", witness["source"])
    context = Context(side="source", kind="narrated")
    owners = {
        target["id"]: Event(
            side="source",
            context=context.id,
            predicate=target["id"],
            evidence=(support(doc, *[(s["start"], s["endExclusive"]) for s in target["support"]]),),
        )
        for target in witness["targets"]
    }
    account = make_account((doc,), events=tuple(owners.values()))
    measurements = []
    for token in witness["tokens"]:
        estimate = token["reading"]
        measurements.append(
            TokenMeasurement(
                span=Span(start=token["start"], end=token["endExclusive"]),
                status=estimate["state"].lower(),
                value=estimate.get("value"),
                reason=None
                if estimate["state"] == "Observed"
                else estimate.get("reason", "inapplicable"),
            )
        )
    track = TokenFeatureTrack(
        document=doc.id,
        name="scala",
        units="u",
        producer="fixture",
        receipt_sha256=digest(witness),
        observations=tuple(measurements),
    )
    assert {run["id"] for run in witness["aggregates"]} == {
        "mean-lexical",
        "mean-all",
        "slope-lexical",
    }
    for run in witness["aggregates"]:
        spec = EvidenceFeatureSpec(
            document=doc.id,
            targets=tuple(o.id for o in owners.values()),
            measure=track,
            eligibility={"AllTokens": "all-tokens", "LexicalTokens": "lexical-tokens"}[
                run["eligibility"]
            ],
            reducer=run["reducer"].lower(),
        )
        computed = {r.target: r for r in evidence_features(account, spec).rows}
        assert len(computed) == len(run["outputs"])
        for expected in run["outputs"]:
            assert expected["outputSupport"] == expected["originalSupport"]
            owner = owners[expected["target"]]
            row = computed[owner.id]
            assert [(s.start, s.end) for e in row.evidence for s in e.spans] == [
                (s["start"], s["endExclusive"]) for s in expected["outputSupport"]
            ]
            assert (row.eligible, row.observed) == (
                expected["coverage"]["eligible"],
                expected["coverage"]["observed"],
            )
            est = expected["estimate"]
            if est["state"] == "Observed":
                assert row.status == "observed" and row.value == pytest.approx(est["value"])
            elif est["state"] == "Ineligible":
                assert row.status == "ineligible" and row.value is None
            elif not row.token_ranges:
                assert row.status == "no-overlapping-tokens" and est["reason"] == "AllMissing"
            elif est["reason"] == "AllMissing":
                assert row.status == "all-missing" and row.value is None
            else:
                assert est["reason"] == "Undefined(SlopeNeedsTwoPositions)"
                assert row.status == "insufficient-positions" and row.value is None
