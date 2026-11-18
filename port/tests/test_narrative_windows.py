import math
from fractions import Fraction

import pytest

from storymodel.accounts import make_account
from storymodel.evidence_features import EvidenceFeatureSpec, evidence_features
from storymodel.model import Context, Document, Event, Span, Support, Unit
from storymodel.narrative_windows import NarrativeKernel, NarrativeWindowSpec, narrative_windows
from storymodel.serialization import digest
from storymodel.surface_windows import TokenFeatureTrack, TokenMeasurement


def setup(members=((0, 2), (2, 3), (1,)), values=(2, 11, 7, 9), weights=(1, 1, 1, 1)):
    doc = Document.create("run", "source", "AA BB CC DD")
    spans = tuple(Span(start=i * 3, end=i * 3 + 2) for i in range(4))
    root = Context(side="source", kind="narrated")
    owners = tuple(
        Event(
            side="source",
            predicate=f"p{i}",
            context=root.id,
            evidence=(Support(document=doc.id, spans=tuple(spans[t] for t in member)),),
        )
        for i, member in enumerate(members)
    )
    scene = Unit(kind="scene", support=Support(document=doc.id, spans=(Span(start=0, end=11),)))
    account = make_account((doc,), events=owners, units=(scene,))
    measure = TokenFeatureTrack(
        document=doc.id,
        name="readings",
        units="score",
        producer="control",
        receipt_sha256=digest("control"),
        observations=tuple(
            TokenMeasurement(span=span, status="observed", value=v, weight=w)
            for span, v, w in zip(spans, values, weights, strict=True)
            if v is not None
        ),
    )
    spec = NarrativeWindowSpec(
        document=doc.id,
        targets=tuple(o.id for o in owners),
        measure=measure,
        family="situation",
        half_width=1,
    )
    return account, spec


def test_caller_order_clips_edges_and_counts_shared_words_once():
    account, spec = setup()
    result = narrative_windows(account, spec)
    assert [r.target for r in result.rows] == list(spec.targets)
    assert [(r.member_start, r.member_end) for r in result.rows] == [(0, 2), (0, 3), (1, 3)]
    assert [(r.observed, r.eligible, r.value) for r in result.rows] == [
        (3, 3, 6),
        (4, 4, 7.25),
        (3, 3, 9),
    ]
    assert result.rows[0].token_ranges == ((0, 1), (2, 4))
    assert [(s.start, s.end) for s in result.spans_for(spec.targets[0])] == [
        (0, 2),
        (6, 8),
        (9, 11),
    ]
    assert result.members[0].evidence == account.events[0].evidence
    rearranged = spec.model_copy(
        update={"targets": (spec.targets[2], spec.targets[0], spec.targets[1])}
    )
    assert narrative_windows(account, rearranged).rows[1].value == 7.25
    reversed_result = narrative_windows(
        account, spec.model_copy(update={"targets": spec.targets[::-1]})
    )
    assert [r.value for r in reversed_result.rows] == [9, 7.25, 6]
    with pytest.raises(ValueError, match="unknown narrative window"):
        result.spans_for("unknown")


@pytest.mark.parametrize(
    "reducer", ["sum", "mean", "maximum", "slope", "variance", "weighted-mean"]
)
def test_width_zero_is_per_owner_and_full_width_matches_document_position_oracle(reducer):
    account, spec = setup(weights=(1, 0, 3, 2))
    direct = evidence_features(
        account,
        EvidenceFeatureSpec(
            document=spec.document, targets=spec.targets, measure=spec.measure, reducer=reducer
        ),
    )
    narrow = narrative_windows(
        account, spec.model_copy(update={"half_width": 0, "reducer": reducer})
    )
    assert [(r.status, r.value, r.token_ranges) for r in narrow.rows] == [
        (r.status, r.value, r.token_ranges) for r in direct.rows
    ]
    full = narrative_windows(
        account, spec.model_copy(update={"half_width": 10**6, "reducer": reducer})
    )
    ys = [2, 11, 7, 9]
    mean = sum(ys) / 4
    expected = {
        "mean": mean,
        "sum": sum(ys),
        "maximum": 11,
        "variance": sum((v - mean) ** 2 for v in ys) / 4,
        "slope": sum((i - 1.5) * (y - mean) for i, y in enumerate(ys)) / 5,
        "weighted-mean": 41 / 6,
    }
    assert [r.value for r in full.rows] == [expected[reducer]] * 3


def test_nearest_owner_sets_distance_even_if_a_farther_owner_cites_the_same_token():
    account, spec = setup(weights=(9, 30, 2, 0))
    kernel = NarrativeKernel(shape="triangular", bandwidth=2.0)
    result = narrative_windows(account, spec.model_copy(update={"kernel": kernel}))
    middle = result.rows[1]
    assert [(r.start, r.end, r.distance) for r in middle.distance_runs] == [(0, 2, 1), (2, 4, 0)]
    assert middle.value == 7.5
    assert middle.observed == 4 and middle.eligible == 4


@pytest.mark.parametrize("shape", ["rectangular", "triangular", "gaussian"])
def test_point_mass_uses_all_equally_near_observations_and_coverage_precedes_fallback(shape):
    account, spec = setup(members=((0, 2), (1,), (3,)), values=(2, None, 7, 9))
    spec = spec.model_copy(update={"kernel": NarrativeKernel(shape=shape, bandwidth=0.0)})
    row = narrative_windows(account, spec).rows[1]
    assert (row.status, row.observed, row.eligible, row.value) == ("observed", 3, 4, 6.0)
    denied = narrative_windows(account, spec.model_copy(update={"min_coverage": 1.0})).rows[1]
    assert (denied.status, denied.value) == ("below-coverage", None)
    with pytest.raises(ValueError, match="missing eligible"):
        narrative_windows(account, spec.model_copy(update={"fail_on_missing": True}))


def test_compact_support_is_separate_from_gaussian_underflow_and_triangular_boundary():
    account, spec = setup(members=((0, 2), (1,), (3,)), values=(2, None, 7, 9))

    def center(shape, bw):
        return narrative_windows(
            account, spec.model_copy(update={"kernel": NarrativeKernel(shape=shape, bandwidth=bw)})
        ).rows[1]

    assert center("rectangular", 1).value == 6
    for shape, bw in [("triangular", 1), ("rectangular", 0.5)]:
        row = center(shape, bw)
        assert (row.status, row.value) == ("outside-kernel-support", None)
    assert center("gaussian", math.ulp(0.0)).value == 6


def test_gaussian_uses_squared_distances_relative_to_nearest_observed_unit():
    account, spec = setup(members=((0,), (1,), (2,), (3,)), values=(2, None, 7, 9))
    spec = spec.model_copy(
        update={"half_width": 2, "kernel": NarrativeKernel(shape="gaussian", bandwidth=1.0)}
    )
    row = narrative_windows(account, spec).rows[1]
    ratio = Fraction(math.exp(-1.5))
    assert row.value == pytest.approx(float((9 + 9 * ratio) / (2 + ratio)))


def test_empty_basis_family_and_checked_account_selection():
    account, spec = setup()
    blank = narrative_windows(account, spec.model_copy(update={"targets": ()}))
    assert blank.members == blank.rows == ()
    scene = account.units[0].id
    assert (
        narrative_windows(account, spec.model_copy(update={"family": "scene", "targets": (scene,)}))
        .rows[0]
        .observed
        == 4
    )
    for changes, reason in [
        ({"targets": (spec.targets[0], scene)}, "declared family"),
        ({"targets": (spec.targets[0], spec.targets[0])}, "duplicate graph"),
        ({"targets": ("missing",)}, "unknown situation"),
        ({"half_width": -1}, "greater than or equal"),
        (
            {"reducer": "sum", "kernel": NarrativeKernel(shape="rectangular", bandwidth=1)},
            "mean reducer",
        ),
    ]:
        with pytest.raises(ValueError, match=reason):
            narrative_windows(account, spec.model_copy(update=changes))
    for bw in [-1.0, math.nan, math.inf]:
        with pytest.raises(ValueError):
            NarrativeKernel(shape="gaussian", bandwidth=bw)


def test_gaussian_tail_can_contribute_a_representable_weighted_reading():
    from decimal import Decimal, localcontext

    account, spec = setup(members=((0,), (1,)), values=(0, 1e308, None, None))
    bandwidth = 0.025
    with localcontext() as ctx:
        ctx.prec = 100
        tail = (-1 / (2 * Decimal(bandwidth) ** 2)).exp()
        expected = float(tail * Decimal(1e308) / (1 + tail))
    spec = spec.model_copy(
        update={"kernel": NarrativeKernel(shape="gaussian", bandwidth=bandwidth)}
    )
    value = narrative_windows(account, spec).rows[0].value
    assert expected > 0
    assert value == pytest.approx(expected, rel=1e-12, abs=0)


def test_all_scala_window_estimates_coverages_and_source_spans():
    import json
    from pathlib import Path

    witness = json.loads(
        (Path(__file__).parents[1] / "evidence/narrative-windows/results.json").read_bytes()
    )
    doc = Document.create("jvm-control", "source", witness["source"])
    context = Context(side="source", kind="narrated")

    def span(record):
        return Span(start=record["start"], end=record["endExclusive"])

    track = TokenFeatureTrack(
        document=doc.id,
        name="scala",
        units="u",
        producer="witness",
        receipt_sha256=digest(witness),
        observations=tuple(
            TokenMeasurement(
                span=span(t),
                status=t["reading"]["state"].lower(),
                value=t["reading"].get("value"),
                reason=None
                if t["reading"]["state"] == "Observed"
                else t["reading"].get("reason", "inapplicable"),
            )
            for t in witness["tokens"]
        ),
    )
    recipes = {
        "Mean": ("mean", None),
        "Slope": ("slope", None),
        "Kernel(Gaussian(0.0))": ("mean", NarrativeKernel(shape="gaussian", bandwidth=0)),
        "Kernel(Gaussian(0.01))": ("mean", NarrativeKernel(shape="gaussian", bandwidth=0.01)),
        "Kernel(Gaussian(1.0))": ("mean", NarrativeKernel(shape="gaussian", bandwidth=1)),
        "Kernel(Rectangular(1.0))": ("mean", NarrativeKernel(shape="rectangular", bandwidth=1)),
        "Kernel(Rectangular(0.5))": ("mean", NarrativeKernel(shape="rectangular", bandwidth=0.5)),
        "Kernel(Triangular(2.0))": ("mean", NarrativeKernel(shape="triangular", bandwidth=2)),
    }
    assert {r["recipe"]["reducer"] for r in witness["runs"]} == set(recipes)
    for basis in witness["bases"]:
        units = sorted(basis["units"], key=lambda u: u["ordinal"])
        owners = tuple(
            Event(
                side="source",
                context=context.id,
                predicate=u["target"],
                evidence=(Support(document=doc.id, spans=tuple(map(span, u["support"]))),),
            )
            for u in units
        )
        account = make_account((doc,), events=owners)
        for run in (r for r in witness["runs"] if r["basis"] == basis["name"]):
            reducer, kernel = recipes[run["recipe"]["reducer"]]
            result = narrative_windows(
                account,
                NarrativeWindowSpec(
                    document=doc.id,
                    family="situation",
                    targets=tuple(o.id for o in owners),
                    half_width=run["recipe"]["halfWidth"],
                    measure=track,
                    reducer=reducer,
                    kernel=kernel,
                ),
            )
            assert len(run["outputs"]) == len(result.rows) == len(owners)
            for expected in run["outputs"]:
                ordinal = expected["basisOrdinal"]
                row = result.rows[ordinal]
                assert owners[ordinal].predicate == expected["target"]
                assert row.target == owners[ordinal].id
                assert result.spans_for(row.target) == tuple(map(span, expected["outputSupport"]))
                assert (row.eligible, row.observed) == (
                    expected["coverage"]["eligible"],
                    expected["coverage"]["observed"],
                )
                if run["recipe"]["reducer"] == "Kernel(Gaussian(0.01))" and ordinal == 1:
                    # Equal distances give equal weight to the two observed readings, 1 and 9.
                    assert expected["estimate"] == {
                        "state": "Missing",
                        "reason": "Undefined(OutsideKernelSupport)",
                    }
                    assert (row.status, row.value) == ("observed", 5.0)
                elif expected["estimate"]["state"] == "Missing":
                    assert expected["estimate"]["reason"] == "Undefined(OutsideKernelSupport)"
                    assert (row.status, row.value) == ("outside-kernel-support", None)
                else:
                    assert row.status == "observed"
                    assert row.value == pytest.approx(expected["estimate"]["value"], rel=1e-14)


def test_gaussian_positive_value_below_float_range_is_distinct_from_true_zero():
    kernel = NarrativeKernel(shape="gaussian", bandwidth=0.01)
    for values, expected in [
        ((0, 1e308, None, None), ("unrepresentable", None)),
        ((0, -1e308, None, None), ("unrepresentable", None)),
        ((0, 0, None, None), ("observed", 0.0)),
    ]:
        account, spec = setup(members=((0,), (1,)), values=values)
        row = narrative_windows(account, spec.model_copy(update={"kernel": kernel})).rows[0]
        assert (row.status, row.value) == expected

    # Two readings at the same distance cancel exactly even at vanishing weight.
    account, spec = setup(members=((0,), (1,), (2,)), values=(1e308, 0, -1e308, None))
    row = narrative_windows(account, spec.model_copy(update={"kernel": kernel})).rows[1]
    assert (row.status, row.value) == ("observed", 0.0)


def test_nearly_flat_gaussian_keeps_representable_difference_between_opposite_readings():
    # With x = 1 / (2 b²), (1-exp(-x))/(1+exp(-x)) = x/2 + O(x³).
    # At b=1e308 all higher terms are far below the binary64 range.
    account, spec = setup(members=((0,), (1,)), values=(1e308, -1e308, None, None))
    kernel = NarrativeKernel(shape="gaussian", bandwidth=1e308)
    value = narrative_windows(account, spec.model_copy(update={"kernel": kernel})).rows[0].value
    assert value == pytest.approx(2.5e-309, rel=1e-13, abs=0)
