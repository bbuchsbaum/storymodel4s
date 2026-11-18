"""Check the binding and arithmetic of sparse occurrence-specific scalar measurements."""

import json
import math
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from storymodel.accounts import make_account
from storymodel.model import Document, Span
from storymodel.serialization import digest
from storymodel.surface_windows import (
    MeasuredWindowSpec,
    TokenFeatureTrack,
    TokenMeasurement,
    surface_windows,
)


def measured(start, end, value, weight=None):
    return TokenMeasurement(
        span=Span(start=start, end=end), status="observed", value=value, weight=weight
    )


def absent(start, end, status, reason):
    return TokenMeasurement(span=Span(start=start, end=end), status=status, reason=reason)


def setup(text, readings, **policy):
    document = Document.create("session", "recall", text)
    track = TokenFeatureTrack(
        document=document.id,
        name="test",
        units="score",
        producer="fixture/v1",
        receipt_sha256=digest("fixture"),
        observations=tuple(readings),
    )
    return make_account((document,)), MeasuredWindowSpec(track=track, **(dict(width=99) | policy))


def test_repeated_forms_receive_independent_values_and_weights():
    account, spec = setup(
        "AA . AA BB",
        [
            measured(5, 7, 10, 3),
            measured(0, 2, 2, 1),
            measured(3, 4, 42, 10),
        ],
        width=2,
        step=2,
        reducer="weighted-mean",
    )
    result = surface_windows(account, spec)
    first, last = result.windows
    assert (first.token_start, first.token_end, first.eligible, first.observed, first.value) == (
        0,
        3,
        2,
        2,
        8,
    )
    assert (last.status, last.observed, last.eligible) == ("all-missing", 0, 1)
    assert [(s.status, s.value, s.weight, s.reason) for s in result.samples] == [
        ("observed", 2, 1, None),
        ("excluded", None, None, "nonlexical-token"),
        ("observed", 10, 3, None),
        ("missing", None, None, "unsupplied"),
    ]
    inclusive = surface_windows(account, spec.model_copy(update={"eligibility": "all-tokens"}))
    assert inclusive.windows[0].value == (2 + 42 * 10 + 10 * 3) / 14
    assert inclusive.windows[0].observed == 3
    assert (inclusive.windows[0].token_start, inclusive.windows[0].token_end) == (0, 3)
    unweighted = surface_windows(account, spec.model_copy(update={"reducer": "mean"}))
    assert unweighted.windows[0].value == 6


def test_unsupplied_and_reported_missing_reduce_coverage_but_ineligible_does_not():
    account, spec = setup(
        "AA BB CC DD",
        [
            measured(0, 2, 0),
            absent(3, 5, "missing", "no-reading"),
            absent(6, 8, "ineligible", "outside-task"),
        ],
        min_coverage=1 / 3,
        step=99,
    )
    result = surface_windows(account, spec)
    (window,) = result.windows
    assert (window.status, window.observed, window.eligible, window.value) == ("observed", 1, 3, 0)
    assert [s.reason for s in result.samples] == [None, "no-reading", "outside-task", "unsupplied"]
    strict = spec.model_copy(update={"min_coverage": math.nextafter(1 / 3, 1)})
    assert surface_windows(account, strict).windows[0].status == "below-coverage"
    with pytest.raises(ValueError, match="2 missing eligible"):
        surface_windows(
            account, spec.model_copy(update={"min_coverage": 0.0, "fail_on_missing": True})
        )


def test_observed_zero_weight_has_coverage_but_no_weighted_mean():
    account, spec = setup(
        "BB AA",
        [measured(0, 2, 9, 0), measured(3, 5, 0)],
        width=1,
        reducer="weighted-mean",
        min_coverage=1,
    )
    result = surface_windows(account, spec)
    assert [(w.eligible, w.observed, w.status, w.value) for w in result.windows] == [
        (1, 1, "zero-total-weight", None),
        (1, 1, "observed", 0),
    ]
    for reducer in ["sum", "maximum", "variance"]:
        w = surface_windows(account, spec.model_copy(update={"reducer": reducer})).windows[0]
        assert w.status == "observed" and w.value == (0 if reducer == "variance" else 9)


def test_exact_weighted_reduction_survives_overflow_and_cancellation():
    hi = sys.float_info.max
    lo = math.ulp(0.0)
    account, spec = setup(
        "AA BB CC",
        [measured(0, 2, hi, hi), measured(3, 5, -hi, hi), measured(6, 8, lo, lo)],
        width=2,
        reducer="weighted-mean",
    )
    result = surface_windows(account, spec)
    oracle = (Fraction(-hi) * Fraction(hi) + Fraction(lo) ** 2) / (Fraction(hi) + Fraction(lo))
    assert [w.value for w in result.windows] == [0, float(oracle), lo]
    account, spec = setup(
        "AA BB", [measured(0, 2, lo, lo), measured(3, 5, 0, hi)], reducer="weighted-mean"
    )
    w = surface_windows(account, spec).windows[0]
    assert (w.status, w.value) == ("unrepresentable", None)


def test_occurrence_spans_checked_even_when_outside_windows_and_for_masked_tokens():
    # In UTF-16, the astral character occupies [0,2) and the dot occupies [3,4).
    for bad in [(0, 1), (1, 2), (0, 4), (2, 3), (3, 5), (8, 9)]:
        account, spec = setup("𐐀 . AA", [measured(*bad, 1)], width=1, step=99)
        with pytest.raises(ValueError, match="complete token"):
            surface_windows(account, spec)
    account, spec = setup("𐐀 . AA", [measured(0, 2, 4), measured(5, 7, 8)])
    assert surface_windows(account, spec).windows[0].value == 6
    other = make_account((Document.create("another-session", "recall", "𐐀 . AA"),))
    with pytest.raises(ValueError, match="outside the supplied account"):
        surface_windows(other, spec)


def test_track_identity_derives_from_canonical_span_order_and_verified_readings():
    left, right = measured(0, 2, 1), measured(3, 5, 2)
    account, spec = setup("AA AA", [left, right])
    _, other = setup("AA AA", [right, left])
    assert spec.track == other.track
    assert spec.track.observations == (left, right)
    with pytest.raises(ValueError, match="duplicate token measurement span"):
        setup("AA AA", [left, left])
    forged = spec.track.model_copy(update={"observations": (left,)})
    with pytest.raises(ValueError, match="identity differs"):
        surface_windows(account, spec.model_copy(update={"track": forged}))


@pytest.mark.parametrize(
    "args",
    [
        dict(status="missing"),
        dict(status="ineligible", reason="x", weight=1),
        dict(status="missing", reason="x", value=0),
        dict(status="observed"),
        dict(status="observed", value=1, reason="x"),
        dict(status="observed", value=0, weight=-1),
        dict(status="observed", value=math.inf),
        dict(status="observed", value=1, weight=math.nan),
    ],
)
def test_invalid_measurement_shapes_are_rejected(args):
    with pytest.raises(ValueError):
        TokenMeasurement(span=Span(start=0, end=1), **args)


def test_sparse_raw_feature_windows_and_weighted_mean_match_jvm():
    path = Path(__file__).parents[1] / "evidence/measured-token-track/results.json"
    witness = json.loads(path.read_bytes())
    spans = [Span(start=t["start"], end=t["endExclusive"]) for t in witness["tokens"]]
    readings = []
    for data in witness["sparseInput"]:
        if data.get("status") == "Omitted":
            continue
        estimate = data["estimate"]
        readings.append(
            TokenMeasurement(
                span=spans[data["ordinal"]],
                status=estimate["state"].lower(),
                value=estimate.get("value"),
                reason=None
                if estimate["state"] == "Observed"
                else estimate.get("reason", "inapplicable"),
            )
        )
    bases = {"LexicalTokens": "lexical-tokens", "AllTokens": "all-tokens"}
    assert len(witness["windows"]) == 3
    for expected in witness["windows"]:
        plan = expected["plan"]
        account, spec = setup(
            witness["source"],
            readings,
            width=plan["width"],
            step=plan["step"],
            basis=bases[plan["basis"]],
            eligibility=bases[expected.get("eligibility", "LexicalTokens")],
            edge="drop-partial",
        )
        track = surface_windows(account, spec)
        assert [s.span for s in track.samples] == spans
        (window,) = track.windows
        assert (window.token_start, window.token_end) == (
            expected["tokenRange"]["start"],
            expected["tokenRange"]["endExclusive"],
        )
        assert (window.eligible, window.observed) == (
            expected["coverage"]["eligible"],
            expected["coverage"]["observed"],
        )
        assert window.value == expected["estimate"]["value"]

    for expected in witness["weightedMean"].values():
        measurements = [
            TokenMeasurement(
                span=spans[s["position"]],
                status="observed",
                value=s["value"]["value"],
                weight=s["weight"],
            )
            for s in expected["samples"]
        ]
        account, spec = setup(
            witness["source"], measurements, width=2, step=2, reducer="weighted-mean"
        )
        first = surface_windows(account, spec).windows[0]
        assert (first.eligible, first.observed) == (
            expected["coverage"]["eligible"],
            expected["coverage"]["observed"],
        )
        assert first.value == expected["result"].get("value")
        if expected["result"]["state"] == "Missing":
            assert "ZeroTotalWeight" in expected["result"]["reason"]
            assert first.status == "zero-total-weight"
        else:
            assert first.status == "observed"
