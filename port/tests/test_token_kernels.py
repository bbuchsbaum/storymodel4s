import json
import math
from decimal import Decimal, localcontext

import pytest

from storymodel.accounts import make_account
from storymodel.artifacts import publish_json
from storymodel.cli import main
from storymodel.feature_reduction import Kernel
from storymodel.model import Document, Span
from storymodel.serialization import digest
from storymodel.surface_windows import (
    MeasuredWindowSpec,
    SurfaceWindowSpec,
    TokenFeatureTrack,
    TokenMeasurement,
    surface_windows,
)


def test_triangular_kernel_uses_actual_token_ordinals_and_cli_replays(tmp_path):
    document = Document.create("kernel", "recall", "A, bb ccc")
    account = make_account((document,), export_permission="allowed")
    spec = SurfaceWindowSpec(
        document=document.id,
        width=2,
        basis="all-tokens",
        reducer=Kernel(shape="triangular", bandwidth=2.0),
    )
    result = surface_windows(account, spec)
    assert result.windows[0].token_start == 0
    assert (result.windows[0].token_end, result.windows[0].eligible, result.windows[0].value) == (
        2,
        1,
        1,
    )
    paths = [tmp_path / name for name in ("account.json", "spec.json", "result.json")]
    publish_json(paths[0], account.model_dump(mode="json"))
    publish_json(paths[1], spec.model_dump(mode="json"))
    assert main(["surface-windows", str(paths[0]), str(paths[1]), "--output", str(paths[2])]) == 0
    assert json.loads(paths[2].read_bytes()) == result.model_dump(mode="json")
    assert main(["verify-surface-windows", *map(str, paths)]) == 0


def measured(values, shape, bw, **options):
    doc = Document.create("kernel-test", "source", " ".join(["AA"] * len(values)))
    track = TokenFeatureTrack(
        document=doc.id,
        name="control",
        units="u",
        producer="test",
        receipt_sha256=digest("control"),
        observations=tuple(
            TokenMeasurement(
                span=Span(start=3 * i, end=3 * i + 2), status="observed", value=v, weight=0
            )
            for i, v in enumerate(values)
            if v is not None
        ),
    )
    spec = MeasuredWindowSpec(
        track=track, width=len(values), reducer=Kernel(shape=shape, bandwidth=bw), **options
    )
    return surface_windows(make_account((doc,)), spec).windows[0]


@pytest.mark.parametrize("shape", ["rectangular", "triangular", "gaussian"])
def test_zero_pools_nearest_ties_independent_of_input_order_and_supplied_weight(shape):
    for values in ((1000, 3, None, None, 9, None), (None, 9, None, None, 3, 1000)):
        row = measured(values, shape, 0)
        assert (row.eligible, row.observed, row.value) == (6, 3, 6)
        assert measured(values, shape, 0, min_coverage=0.6).status == "below-coverage"
    assert measured((None, None), shape, 0).status == "all-missing"


@pytest.mark.parametrize("shape", ["rectangular", "triangular", "gaussian"])
@pytest.mark.parametrize("width", [4, 5, 8])
def test_kernel_matches_direct_weights_over_original_positions(shape, width):
    values = (7, None, -11, 3, -2, 13, None, -5)[:width]
    positions = [(abs(i - (width - 1) / 2), v) for i, v in enumerate(values) if v is not None]
    for bw in (0.01, 0.5, math.nextafter(0.5, 1.0), 1, 1.5, 3, 1e300):
        with localcontext() as ctx:
            ctx.prec = 100
            dists = [Decimal(d) for d, v in positions]
            b = Decimal.from_float(bw)
            if shape == "gaussian":
                weights = [(-(d * d - min(dists) ** 2) / (2 * b * b)).exp() for d in dists]
            elif shape == "triangular":
                weights = [max(0, b - d) for d in dists]
            else:
                weights = [int(d <= b) for d in dists]
            row = measured(values, shape, bw)
            if sum(weights):
                expected = sum(w * v for w, (_, v) in zip(weights, positions, strict=True)) / sum(
                    weights
                )
                assert row.status == "observed" and row.value == pytest.approx(
                    float(expected), rel=1e-12
                )
            else:
                assert (row.status, row.value) == ("outside-kernel-support", None)


def test_gaussian_handles_representable_tails_unrepresentable_results_and_exact_zero():
    # With the central reading zero and one contributing neighbor, exp(-800)*1e308 survives.
    with localcontext() as ctx:
        ctx.prec = 100
        b = Decimal(0.025)
        tail = (-1 / (2 * b * b)).exp()
        expected = float(tail * Decimal(1e308) / (1 + tail))
    assert measured((1e308, 0, None), "gaussian", 0.025).value == pytest.approx(
        expected, rel=1e-12, abs=0
    )
    small = measured((1e308, 0, None), "gaussian", 0.01)
    assert (small.status, small.value) == ("unrepresentable", None)
    assert measured((1e308, 0, -1e308), "gaussian", 0.01).value == 0
    flat = measured((1e308, -1e308, None), "gaussian", 1e308)
    assert flat.value == pytest.approx(-2.5e-309, rel=1e-12, abs=0)


def test_lexical_and_sentence_bases_use_token_geometry_and_real_edges_only():
    doc = Document.create("sentence-kernel", "source", "AA ! ! BB. Then CCCC!")
    account = make_account((doc,))
    # The punctuation between the lexical endpoints still occupies token positions.
    base = SurfaceWindowSpec(
        document=doc.id, width=2, reducer=Kernel(shape="rectangular", bandwidth=0.5)
    )
    assert surface_windows(account, base).windows[0].status == "outside-kernel-support"
    sentences = base.model_copy(
        update={
            "basis": "sentences",
            "width": 5,
            "edge": "pad",
            "reducer": Kernel(shape="rectangular", bandwidth=0),
        }
    )
    row = surface_windows(account, sentences).windows[0]
    assert row.padding == 2 and row.support.end == len(doc.text)
    assert row.value == 2
