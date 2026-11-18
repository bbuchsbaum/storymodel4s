import json
from pathlib import Path

import pytest

from storymodel.accounts import make_account
from storymodel.artifacts import publish_json
from storymodel.cli import main
from storymodel.feature_windows import Lexicon
from storymodel.model import Document, Span
from storymodel.serialization import digest
from storymodel.surface_windows import (
    MeasuredWindowSpec,
    SurfaceWindowSpec,
    TokenFeatureTrack,
    TokenMeasurement,
    surface_windows,
)


def control():
    doc = Document.create("sentences", "source", "  𐐀 AA! BB CC?\n\n...\n\nDD  ")
    return doc, make_account((doc,), export_permission="allowed")


def test_single_sentences_keep_exact_utf16_support_and_punctuation_only_occurrences():
    doc, account = control()
    result = surface_windows(
        account, SurfaceWindowSpec(document=doc.id, basis="sentences", width=1)
    )
    assert [
        (w.token_start, w.token_end, w.support.start, w.support.end, w.observed, w.value)
        for w in result.windows
    ] == [
        (0, 3, 2, 8, 2, 1.5),
        (3, 6, 9, 15, 2, 2.0),
        (6, 9, 17, 20, 0, None),
        (9, 10, 22, 24, 1, 2.0),
    ]
    assert result.windows[2].status == "ineligible"
    assert [w.eligible for w in result.windows] == [2, 2, 0, 1]


def test_sentence_splitter_respects_abbreviations_parentheses_and_numbers():
    doc = Document.create("syntax", "recall", "Dr. AA! (BB? CC) DD. Then 3.5.")
    spec = SurfaceWindowSpec(document=doc.id, basis="sentences", width=1)
    rows = surface_windows(make_account((doc,)), spec).windows
    assert [w.support.slice(doc.text) for w in rows] == ["Dr. AA!", "(BB? CC) DD.", "Then 3.5."]
    assert [w.eligible for w in rows] == [2, 3, 2]


@pytest.mark.parametrize("edge", ["keep-partial", "pad", "drop-partial"])
def test_stride_width_and_padding_count_sentences_and_coverage_counts_real_tokens(edge):
    doc, account = control()
    spec = SurfaceWindowSpec(
        document=doc.id,
        basis="sentences",
        width=3,
        step=2,
        edge=edge,
        measure="lexicon",
        lexicon=Lexicon(name="control", units="points", entries={"aa": 4, "cc": 2}),
    )
    rows = surface_windows(account, spec).windows
    expected = [(0, 9, True, 0, 4, 2, "observed", 3)]
    if edge != "drop-partial":
        expected.append((6, 10, False, int(edge == "pad"), 1, 0, "all-missing", None))
    assert [
        (
            w.token_start,
            w.token_end,
            w.complete,
            w.padding,
            w.eligible,
            w.observed,
            w.status,
            w.value,
        )
        for w in rows
    ] == expected
    assert rows[0].support.slice(doc.text) == "𐐀 AA! BB CC?\n\n..."


def test_measured_sentence_slope_uses_original_positions_across_missing_and_punctuation():
    doc, account = control()
    # The exclamation mark (ordinal 2) and CC (ordinal 4) rise by 6 over two positions.
    observations = (
        TokenMeasurement(span=Span(start=7, end=8), status="observed", value=1, weight=0),
        TokenMeasurement(span=Span(start=12, end=14), status="observed", value=7, weight=2),
    )
    track = TokenFeatureTrack(
        document=doc.id,
        name="control",
        units="u",
        producer="synthetic",
        receipt_sha256=digest("test"),
        observations=observations,
    )
    spec = MeasuredWindowSpec(
        track=track, width=2, step=4, basis="sentences", eligibility="all-tokens", reducer="slope"
    )
    (row,) = surface_windows(account, spec).windows
    assert (row.eligible, row.observed, row.value) == (6, 2, 3)
    (weighted,) = surface_windows(
        account, spec.model_copy(update={"reducer": "weighted-mean"})
    ).windows
    assert weighted.value == 7
    (limited,) = surface_windows(account, spec.model_copy(update={"min_coverage": 0.5})).windows
    assert (limited.status, limited.value) == ("below-coverage", None)
    (lexical,) = surface_windows(
        account, spec.model_copy(update={"eligibility": "lexical-tokens"})
    ).windows
    assert (lexical.eligible, lexical.observed, lexical.status) == (4, 1, "insufficient-positions")


def test_empty_or_whitespace_document_has_no_sentence_window():
    for text in ("", "   \n\n\t"):
        doc = Document.create("empty", "source", text)
        spec = SurfaceWindowSpec(document=doc.id, width=1, basis="sentences", edge="pad")
        assert surface_windows(make_account((doc,)), spec).windows == ()


def test_sentence_cli_roundtrips_and_detects_edits(tmp_path):
    doc, account = control()
    spec = SurfaceWindowSpec(document=doc.id, basis="sentences", width=2)
    a, s, r = (tmp_path / name for name in ("account", "spec", "result"))
    publish_json(a, account.model_dump(mode="json"))
    publish_json(s, spec.model_dump(mode="json"))
    assert main(["surface-windows", str(a), str(s), "--output", str(r)]) == 0
    assert json.loads(r.read_bytes()) == surface_windows(account, spec).model_dump(mode="json")
    assert main(["verify-surface-windows", str(a), str(s), str(r)]) == 0
    changed = json.loads(r.read_bytes())
    changed["windows"][0]["token_end"] -= 1
    r.write_text(json.dumps(changed))
    assert main(["verify-surface-windows", str(a), str(s), str(r)]) == 2


def test_sentence_geometry_and_measured_features_match_the_jvm_workflow():
    receipt = json.loads(
        (Path(__file__).parents[1] / "evidence/sentence-windows/results.json").read_bytes()
    )
    doc = Document.create("scala-control", "source", receipt["source"])
    account = make_account((doc,))

    def span(record):
        return Span(start=record["start"], end=record["endExclusive"])

    observations = tuple(
        TokenMeasurement(
            span=span(t),
            status=t["reading"]["state"].lower(),
            value=t["reading"].get("value"),
            reason=t["reading"].get("reason"),
        )
        for t in receipt["tokens"]
    )
    track = TokenFeatureTrack(
        document=doc.id,
        name="scala",
        units="u",
        producer="jvm",
        receipt_sha256=digest(receipt),
        observations=observations,
    )

    def compare_measure(row, expected):
        (support,) = expected["support"]
        assert row.support == span(support)
        assert (row.observed, row.eligible) == (
            expected["coverage"]["observed"],
            expected["coverage"]["eligible"],
        )
        assert row.status == expected["estimate"]["state"].lower()
        assert row.value == expected["estimate"].get("value")

    edges = {"KeepPartial": "keep-partial", "DropPartial": "drop-partial", "Pad": "pad"}
    assert {run["id"] for run in receipt["runs"]} == {
        "sentence-1",
        "sentence-2-keep",
        "sentence-2-drop",
        "sentence-2-pad",
    }
    for run in receipt["runs"]:
        plan = run["plan"]
        spec = MeasuredWindowSpec(
            basis="sentences",
            width=plan["width"],
            step=plan["step"],
            track=track,
            edge=edges[plan["edge"]],
        )
        result = surface_windows(account, spec)
        for row, geometry, expected in zip(
            result.windows, run["surfaceWindows"], run["outputs"], strict=True
        ):
            assert geometry["tokenRange"] == expected["tokenRange"]
            assert (row.token_start, row.token_end, row.complete, row.padding) == (
                geometry["tokenRange"]["start"],
                geometry["tokenRange"]["endExclusive"],
                geometry["complete"],
                geometry["padding"],
            )
            compare_measure(row, expected)
    single = surface_windows(account, MeasuredWindowSpec(basis="sentences", width=1, track=track))
    for row, sentence, expected in zip(
        single.windows, receipt["sentences"], receipt["perSentence"], strict=True
    ):
        assert sentence["support"] == expected["support"]
        assert expected["target"] == f"Sentence({sentence['id']})"
        compare_measure(row, expected)


def test_sentence_observations_follow_document_order_past_ordinal_nine():
    receipt = json.loads(
        (Path(__file__).parents[1] / "evidence/sentence-windows/results.json").read_bytes()
    )
    probe = receipt["orderProbe"]
    doc = Document.create("repeat-order", "source", probe["source"])
    sentences = probe["sentences"]
    template = receipt["tokens"][:6]
    # Reconstruct the JVM's ordinal-valued token track from the first specimen's exact spans.
    observations = []
    for sentence in sentences:
        offset = sentence["support"][0]["start"]
        for t in template:
            observations.append(
                TokenMeasurement(
                    span=Span(start=offset + t["start"], end=offset + t["endExclusive"]),
                    status="observed",
                    value=len(observations),
                )
            )
    track = TokenFeatureTrack(
        document=doc.id,
        name="ordinal",
        units="position",
        producer="jvm",
        receipt_sha256=digest(probe),
        observations=tuple(observations),
    )
    spec = MeasuredWindowSpec(basis="sentences", width=1, track=track)
    rows = surface_windows(make_account((doc,)), spec).windows
    ordinals = {f"Sentence({s['id']})": s["ordinal"] for s in sentences}
    emitted = [ordinals[r["target"]] for r in probe["perSentence"]]
    assert emitted == [0, 1, 10, 11, 2, 3, 4, 5, 6, 7, 8, 9]
    assert [r.value for r in rows] == [6 * i + 1.5 for i in range(12)]
    for ref in probe["perSentence"]:
        row = rows[ordinals[ref["target"]]]
        (support,) = ref["support"]
        assert row.support == Span(start=support["start"], end=support["endExclusive"])
        assert row.value == ref["estimate"]["value"]
        assert (row.eligible, row.observed) == (
            ref["coverage"]["eligible"],
            ref["coverage"]["observed"],
        )
