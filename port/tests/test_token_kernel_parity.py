import json
from pathlib import Path

import pytest

from storymodel.accounts import make_account
from storymodel.feature_reduction import Kernel
from storymodel.model import Document, Span
from storymodel.serialization import digest
from storymodel.surface_windows import (
    MeasuredWindowSpec,
    TokenFeatureTrack,
    TokenMeasurement,
    surface_windows,
)


def test_pinned_scala_token_kernels_and_corrected_ambiguous_or_underflowed_centers():
    receipt = json.loads(
        (Path(__file__).parents[1] / "evidence/token-kernels/results.json").read_bytes()
    )
    doc = Document.create("jvm-kernels", "source", receipt["source"])
    account = make_account((doc,))
    track = TokenFeatureTrack(
        document=doc.id,
        producer="jvm",
        name="readings",
        units="score",
        receipt_sha256=digest(receipt),
        observations=tuple(
            TokenMeasurement(
                span=Span(start=t["start"], end=t["endExclusive"]),
                status=t["reading"]["state"].lower(),
                value=t["reading"].get("value"),
                reason=t["reading"].get("reason"),
            )
            for t in receipt["tokens"]
        ),
    )
    axes = {"AllTokens": "all-tokens", "LexicalTokens": "lexical-tokens"}
    edges = {"KeepPartial": "keep-partial", "Pad": "pad"}
    fixes = {
        ("zero-tie", 1): ({"state": "Observed", "value": 7}, 10),
        ("zero-tie", 4): ({"state": "Observed", "value": 19}, 21),
        ("tiny-gaussian", 1): (
            {"state": "Missing", "reason": "Undefined(OutsideKernelSupport)"},
            10,
        ),
        ("tiny-gaussian", 4): (
            {"state": "Missing", "reason": "Undefined(OutsideKernelSupport)"},
            21,
        ),
    }
    seen = set()
    assert {c["id"] for c in receipt["cases"]} == {
        "zero-tie",
        "tiny-gaussian",
        "odd-lexical",
        "normal-gaussian",
        "even-all",
        "pad",
    }
    for case in receipt["cases"]:
        recipe = case["recipe"]
        spec = MeasuredWindowSpec(
            track=track,
            width=recipe["width"],
            step=recipe["step"],
            basis=axes[recipe["basis"]],
            eligibility=axes[recipe["eligibility"]],
            edge=edges[recipe["edge"]],
            reducer=Kernel(shape=recipe["shape"], bandwidth=recipe["bandwidth"]),
        )
        for row, ref in zip(surface_windows(account, spec).windows, case["rows"], strict=True):
            assert (row.token_start, row.token_end) == (
                ref["tokenRange"]["start"],
                ref["tokenRange"]["endExclusive"],
            )
            (support,) = ref["support"]
            assert row.support == Span(start=support["start"], end=support["endExclusive"])
            assert (row.observed, row.eligible) == (
                ref["coverage"]["observed"],
                ref["coverage"]["eligible"],
            )
            key = case["id"], row.token_start
            estimate = ref["estimate"]
            if key in fixes:
                jvm, python = fixes[key]
                assert estimate == jvm and (row.status, row.value) == ("observed", python)
                seen.add(key)
            elif estimate["state"] == "Missing":
                assert estimate["reason"] == "Undefined(OutsideKernelSupport)"
                assert (row.status, row.value) == ("outside-kernel-support", None)
            elif case["id"] == "normal-gaussian":
                assert row.status == "observed"
                assert row.value == pytest.approx(estimate["value"], rel=1e-14)
            else:
                assert row.status == estimate["state"].lower()
                assert row.value == estimate.get("value")
    assert seen == fixes.keys()
