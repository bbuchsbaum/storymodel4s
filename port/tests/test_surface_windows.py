import json
from fractions import Fraction
from pathlib import Path

import pytest

from storymodel.accounts import make_account
from storymodel.feature_windows import Lexicon
from storymodel.model import Document
from storymodel.surface_windows import SurfaceWindowSpec, surface_windows


def source(text):
    return make_account((Document.create("fixture", "source", text),))


def track(text, **options):
    account = source(text)
    return surface_windows(account, SurfaceWindowSpec(document=account.documents[0].id, **options))


def norm(**entries):
    return Lexicon(name="control", units="score", entries=entries)


def test_denominator_excludes_punctuation_and_padding_but_counts_missing_words():
    result = track(
        "AA . BB _",
        width=5,
        basis="all-tokens",
        edge="pad",
        step=5,
        measure="lexicon",
        lexicon=norm(aa=0),
        min_coverage=0.5,
    )
    (row,) = result.windows
    assert (row.token_start, row.token_end, row.complete, row.padding) == (0, 4, False, 1)
    assert (row.observed, row.eligible, row.status, row.value) == (1, 2, "observed", 0.0)
    assert [(s.lexical, s.value) for s in result.samples] == [
        (True, 0),
        (False, None),
        (True, None),
        (False, None),
    ]
    assert (
        track(
            "AA . BB _",
            width=5,
            basis="all-tokens",
            step=5,
            measure="lexicon",
            lexicon=norm(aa=0),
            min_coverage=0.51,
        )
        .windows[0]
        .status
        == "below-coverage"
    )


def test_lexical_basis_includes_intervening_punctuation_in_utf16_support():
    text = "𐐀 ! AA BB"
    result = track(text, width=2, step=1)
    assert [s.value for s in result.samples] == [1, None, 2, 2]
    assert [
        (w.token_start, w.token_end, w.support.start, w.support.end) for w in result.windows
    ] == [
        (0, 3, 0, 7),
        (2, 4, 5, 10),
        (3, 4, 8, 10),
    ]
    assert [w.support.slice(text) for w in result.windows] == ["𐐀 ! AA", "AA BB", "BB"]
    assert [w.value for w in result.windows] == [1.5, 2, 2]


def test_frequency_population_is_the_document_and_empty_basis_retains_no_rows():
    result = track("AA BB aa", width=1, step=2, measure="type-frequency")
    assert [s.value for s in result.samples] == [2, 1, 2]
    assert [w.value for w in result.windows] == [2, 2]
    for text in ["", " . _ "]:
        assert track(text, width=1).windows == ()
    all_tokens = track(". _", width=2, basis="all-tokens", fail_on_missing=True)
    assert [(w.status, w.value) for w in all_tokens.windows] == [("ineligible", None)] * 2


def test_missing_policies_only_consider_samples_in_emitted_windows():
    options = dict(width=1, measure="lexicon", lexicon=norm(aa=5))
    assert [w.status for w in track("AA BB", **options).windows] == ["observed", "all-missing"]
    with pytest.raises(ValueError, match=r"window \[1, 2\) has 1 missing"):
        track("AA BB", **options, fail_on_missing=True)
    assert [w.value for w in track("AA BB", **options, step=2, fail_on_missing=True).windows] == [5]


@pytest.mark.parametrize("reducer", ["sum", "mean", "maximum", "variance", "slope"])
def test_sliding_reductions_match_direct_observed_position_oracle(reducer):
    text = "AA . BB CC AA DD"
    values = [-3, None, 9, None, -3, 7]
    for width, step in [(3, 1), (2, 4), (20, 7)]:
        result = track(
            text,
            width=width,
            step=step,
            basis="all-tokens",
            measure="lexicon",
            lexicon=norm(aa=-3, bb=9, dd=7),
            reducer=reducer,
        )
        for i, window in enumerate(result.windows):
            start = i * step
            pairs = [
                (x, values[x])
                for x in range(start, min(start + width, len(values)))
                if values[x] is not None
            ]
            xs = [x for x, y in pairs]
            ys = [y for x, y in pairs]
            if not ys or (reducer == "slope" and len(xs) < 2):
                assert window.value is None
                if ys:
                    assert window.status == "insufficient-positions"
                continue
            mean = Fraction(sum(ys), len(ys))
            if reducer == "slope":
                mx = Fraction(sum(xs), len(xs))
                expected = sum((x - mx) * (y - mean) for x, y in pairs) / sum(
                    (x - mx) ** 2 for x in xs
                )
            elif reducer == "variance":
                expected = sum((y - mean) ** 2 for y in ys) / len(ys)
            else:
                expected = {"sum": sum(ys), "mean": mean, "maximum": max(ys)}[reducer]
            assert window.status == "observed" and window.value == float(expected)


def test_finite_means_survive_intermediate_overflow_and_prefix_cancellation():
    maximum = float.fromhex("0x1.fffffffffffffp1023")
    options = dict(width=2, step=2, measure="lexicon", lexicon=norm(aa=maximum, bb=0.5))
    assert [w.value for w in track("AA AA BB BB", **options).windows] == [maximum, 0.5]
    rows = track("AA AA BB BB", **options, reducer="sum").windows
    assert [(w.status, w.value) for w in rows] == [("unrepresentable", None), ("observed", 1)]
    assert track("AA AA", **options, reducer="variance").windows[0].value == 0


def test_selection_and_invalid_options_refuse_before_reduction():
    account = source("AA")
    spec = SurfaceWindowSpec(document=account.documents[0].id, width=2)
    with pytest.raises(ValueError, match="outside the supplied account"):
        surface_windows(source("BB"), spec)
    for options in [
        dict(step=0),
        dict(width=-1),
        dict(min_coverage=float("nan")),
        dict(fail_on_missing=True, min_coverage=0.5),
        dict(measure="lexicon"),
        dict(lexicon=norm(aa=0)),
    ]:
        with pytest.raises(ValueError):
            surface_windows(account, spec.model_copy(update=options))


def test_window_ranges_coverage_and_reductions_match_scala_jvm():
    fixture = Path(__file__).parents[1] / "evidence/surface-windows/results.json"
    witness = json.loads(fixture.read_text())
    edges = {"DropPartial": "drop-partial", "KeepPartial": "keep-partial", "Pad": "pad"}
    bases = {"LexicalTokens": "lexical-tokens", "AllTokens": "all-tokens"}
    assert len(witness["runs"]) >= 5
    for run in witness["runs"]:
        plan = run["plan"]
        policy = run["missingPolicy"]
        floor = policy["RequireMinCoverage"] if isinstance(policy, dict) else 0.0
        result = track(
            witness["source"],
            width=plan["width"],
            step=plan["step"],
            basis=bases[plan["basis"]],
            edge=edges[plan["edgePolicy"]],
            measure="lexicon",
            lexicon=norm(**witness["lexiconInput"]),
            reducer=run["reducer"].lower(),
            min_coverage=floor,
        )
        for sample, token in zip(result.samples, witness["tokens"], strict=True):
            assert sample.span.slice(witness["source"]) == token["text"]
            assert (sample.lexical, sample.value) == (
                token["lexical"],
                token["lexicon"].get("value"),
            )
        for row, expected in zip(result.windows, run["windows"], strict=True):
            assert (row.token_start, row.token_end) == (
                expected["tokenRange"]["start"],
                expected["tokenRange"]["endExclusive"],
            )
            assert row.eligible == expected["lexicalTokenCount"] == expected["coverage"]["eligible"]
            assert row.observed == expected["coverage"]["observed"]
            assert (row.complete, row.padding) == (expected["complete"], expected["padding"])
            est = expected["estimate"]
            status = {
                "Observed": "observed",
                "Ineligible": "ineligible",
                "Missing": "below-coverage",
            }.get(est["state"])
            if est["state"] == "Missing":
                assert est["reason"] == "Excluded"
            assert (row.status, row.value) == (status, est.get("value"))
