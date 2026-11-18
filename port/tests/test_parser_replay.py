"""Recorded exchange validation and occurrence-safe resolution on synthetic text."""

import json
from copy import deepcopy
from hashlib import sha256

import pytest

from storymodel.accounts import make_account
from storymodel.cli import main
from storymodel.model import Document, Span, Support, Unit
from storymodel.parser_replay import (
    ParserBinding,
    ParserOccurrence,
    replay_parser,
    verify_parser_replay,
)
from storymodel.serialization import canonical, digest


def recording():
    text = "X 😀 Y"
    doc = Document.create("parser-axis", "recall", text)
    unit = Unit(kind="recall", support=Support(document=doc.id, spans=(Span(start=0, end=6),)))
    account = make_account((doc,), units=(unit,), export_permission="allowed")
    tokens = [
        dict(id=f"t{i}", start=a, end=b, text=w)
        for i, (a, b, w) in enumerate(((0, 1, "X"), (2, 4, "😀"), (5, 6, "Y")))
    ]
    item = dict(
        id="r",
        sentenceId="s",
        sentenceStart=0,
        sentenceEnd=6,
        text=text,
        textChecksum=sha256(text.encode()).hexdigest(),
        tokens=tokens,
    )
    header = dict(runtimeFingerprint="local-fixture", configChecksum="a" * 64)
    request = dict(
        schema="storymodel4s.parser.request/v1", **header, params=[], seed=None, items=[item]
    )
    row = dict(
        id="r",
        tokens=deepcopy(tokens),
        modelInput=text,
        result=dict(
            status="proposed",
            penman="(x / x~e.0,2)",
            alignmentDialect="explicit-index-list/v1",
            alignmentSchema="storymodel4s.parser.marker-sidecar/v1",
            alignments=[dict(ordinal=0, providerNodeId="parser-key", tokenIndices=[0, 2])],
        ),
    )
    response = dict(
        schema="storymodel4s.parser.result/v2",
        **header,
        items=[row],
        diagnostics=dict(durationMillis=0, stderrBytes=0),
    )
    return account, request, response


def bound(account, q, r, **choices):
    request, response = [canonical(payload).encode() for payload in (q, r)]
    binding = ParserBinding(
        account_sha256=digest(account.model_dump(mode="json")),
        request_sha256=sha256(request).hexdigest(),
        response_sha256=sha256(response).hexdigest(),
        origin="synthetic-control",
        occurrences={
            item["id"]: ParserOccurrence(
                owner=account.units[0].id, document=account.documents[0].id
            )
            for item in q["items"]
        },
        choices=choices,
    )
    return binding, request, response


def replay(account, q, r, **choices):
    return replay_parser(account, *bound(account, q, r, **choices))


def test_grounded_recording_preserves_discontinuous_spans_and_exact_bytes():
    account, q, r = recording()
    binding, request, response = bound(account, q, r)
    result = replay_parser(account, binding, request, response)
    chart = result.charts.observations[0]
    assert chart.owner == account.units[0].id
    assert chart.supports_for("x")[0].spans == (Span(start=0, end=1), Span(start=5, end=6))
    assert verify_parser_replay(account, binding, request, response, result) == result
    with pytest.raises(ValueError, match="wire bytes"):
        replay_parser(account, binding, request, response + b" ")
    with pytest.raises(ValueError, match="another account revision"):
        replay_parser(
            account.model_copy(update={"export_permission": "denied"}), binding, request, response
        )
    with pytest.raises(ValueError, match="differs from original"):
        verify_parser_replay(
            account, binding, request, response, result.model_copy(update={"selected": {}})
        )


def test_conflicting_proposals_survive_reordering_and_require_explicit_choice():
    account, q, r = recording()
    rival = deepcopy(r["items"][0])
    rival.update(id="other")
    rival["result"]["penman"] = "(y / y~e.0,2)"
    r["items"].insert(0, rival)
    q["items"].append(dict(q["items"][0], id="other"))
    owner = account.units[0].id
    result = replay(account, q, r)
    assert result.response_order == ("other", "r") and result.unresolved == {owner: ("r", "other")}
    assert not result.charts.observations
    picked = replay(account, q, r, **{owner: "other"})
    assert picked.charts.observations[0].chart.focus == "y" and len(picked.attempts) == 2
    assert picked.attempts == result.attempts
    with pytest.raises(ValueError, match="own occurrence"):
        replay(account, q, r, **{"foreign": "other"})


def test_duplicate_missing_extra_abstained_and_failed_do_not_replace_observed_siblings():
    account, q, r = recording()
    original = q["items"][0]
    q["items"] += [dict(original, id=k) for k in ("missing", "dup", "skip", "fail")]
    row = r["items"][0]
    r["items"] += [dict(row, id=k) for k in ("extra", "dup", "dup")]
    r["items"] += [
        dict(row, id=k, result=dict(status=status, code="fixture"))
        for k, status in (("skip", "abstained"), ("fail", "failed"))
    ]
    result = replay(account, q, r)
    assert [(a.status, a.reason) for a in result.attempts] == [
        ("proposed", None),
        ("rejected", "missing output"),
        ("rejected", "duplicate output"),
        ("abstained", "fixture"),
        ("failed", "fixture"),
    ]
    assert result.duplicate_ids == ("dup",) and result.unexpected_ids == ("extra",)
    assert result.selected == {account.units[0].id: "r"}


@pytest.mark.parametrize(
    ("field", "change", "why"),
    [
        ("alignmentDialect", "ibm-isi-range/v1", "unsupported alignment dialect"),
        ("penman", "(x / x~e.1)", "disagrees"),
        ("penman", "(x / x~z.0,2)", "disagrees"),
        ("alignments", [], "marker count"),
        (
            "alignments",
            [{"ordinal": 0, "providerNodeId": "bad id", "tokenIndices": [0, 2]}],
            "provider node",
        ),
        ("alignments", [{"ordinal": 0, "providerNodeId": "ok", "tokenIndices": [0, 0]}], "unique"),
        ("alignments", [{"ordinal": 0, "providerNodeId": "ok", "tokenIndices": [0, 3]}], "outside"),
    ],
)
def test_untrusted_sidecar_rejects_only_its_proposal(field, change, why):
    account, q, r = recording()
    r["items"][0]["result"][field] = change
    result = replay(account, q, r)
    assert result.attempts[0].status == "rejected" and why in result.attempts[0].reason
    assert result.charts.observations == ()


def test_preflight_rejects_lost_text_wrong_axis_and_mismatched_runtime():
    account, q, r = recording()
    r["runtimeFingerprint"] = "another"
    with pytest.raises(ValueError, match="runtime"):
        replay(account, q, r)
    r["runtimeFingerprint"] = q["runtimeFingerprint"]
    r["items"][0]["tokens"][0]["id"] = "tampered"
    assert replay(account, q, r).attempts[0].reason == "token echo mismatch"
    q["items"][0]["tokens"].pop(1)
    with pytest.raises(ValueError, match="omits non-whitespace"):
        replay(account, q, r)
    account, q, r = recording()
    q["items"][0]["tokens"][1]["end"] = 3
    with pytest.raises(UnicodeDecodeError):
        replay(account, q, r)


def test_cli_replay_rejects_denied_export_and_detects_tampering(tmp_path):
    account, q, r = recording()
    binding, req, resp = bound(account, q, r)
    paths = [tmp_path / k for k in ("account", "binding", "request", "response", "result")]
    for path, raw in zip(
        paths[:4],
        (account.model_dump_json().encode(), binding.model_dump_json().encode(), req, resp),
        strict=True,
    ):
        path.write_bytes(raw)
    argv = list(map(str, paths[:4]))
    assert main(["replay-parser", *argv, "--output", str(paths[4])]) == 0
    assert main(["verify-parser-replay", *argv, str(paths[4])]) == 0
    payload = json.loads(paths[4].read_bytes())
    payload["attempts"][0]["observation"]["receipt_sha256"] = "b" * 64
    paths[4].write_text(json.dumps(payload))
    assert main(["verify-parser-replay", *argv, str(paths[4])]) == 2
    paths[0].write_text(
        account.model_copy(update={"export_permission": "denied"}).model_dump_json()
    )
    denied = tmp_path / "denied"
    assert main(["replay-parser", *argv, "--inventory-only", "--output", str(denied)]) == 2
    assert not denied.exists()


def test_two_runs_reusing_a_request_id_need_an_occurrence_bound_pool_choice():
    from storymodel.parser_replay import replay_parser_pool

    account, q, r = recording()
    first = bound(account, q, r)
    r["items"][0]["result"]["penman"] = "(y / y~e.0,2)"
    second = bound(account, q, r)
    result = replay_parser_pool(account, (first, second))
    owner = account.units[0].id
    assert result.charts.observations == () and len(result.unresolved[owner]) == 2
    assert replay_parser_pool(account, (second, first)) == result
    chosen = replay_parser(account, *second).charts.observations[0]
    resolved = replay_parser_pool(account, (first, second), choices={owner: chosen.id})
    assert resolved.charts.observations == (chosen,) and resolved.replays == result.replays
    with pytest.raises(ValueError, match="own occurrence"):
        replay_parser_pool(account, (first, second), choices={owner: "r"})
    with pytest.raises(ValueError, match="duplicate"):
        replay_parser_pool(account, (first, first))


def test_scala_wire_witness_drives_the_same_ordered_charts_and_recall_prices(tmp_path):
    from pathlib import Path
    from runpy import run_path

    from storymodel.artifacts import read_supported_account

    root = Path(__file__).resolve().parents[1]
    fixture = root / "evidence/parser-replay"
    output = tmp_path / "analysis"
    run_path(str(root / "examples/parser_alignment.py"))["run"](output, fixture)
    account = read_supported_account(output / "source.json")
    binding = ParserBinding.model_validate_json((output / "source-binding.json").read_bytes())
    req, resp = [(fixture / p).read_bytes() for p in ("request.json", "result.json")]
    result = replay_parser(account, binding, req, resp)
    assert result.response_order == ("request-1", "request-0")
    assert [(a.request_id, a.status) for a in result.attempts] == [
        ("request-0", "proposed"),
        ("request-1", "proposed"),
    ]
    want, sleep = result.charts.observations
    assert (len(want.chart.concepts), len(sleep.chart.concepts)) == (3, 2)
    assert (len(want.chart.relations), len(sleep.chart.relations)) == (3, 1)
    assert want.chart.relations[0].role.normalized == "agent"
    assert want.chart.relations[1].role.normalized == "patient"
    assert want.chart.embedded[0].kind == "desire"
    assert want.supports_for("g")[0].spans == (Span(start=17, end=19),)
    assert sleep.supports_for("s")[0].spans == (Span(start=28, end=34),)
    inferred = json.loads((output / "inference.json").read_bytes())
    recall = read_supported_account(output / "recall.json")
    expected = {
        (u.id, e.id): 0.0 if i == j else 0.85
        for i, u in enumerate(recall.units)
        for j, e in enumerate(account.events)
    }
    assert {
        (c["unit"], c["target"]): c["terms"]["chart"] for c in inferred["evidence"]["cells"]
    } == pytest.approx(expected)
    altered = json.loads(resp)
    bad = next(item for item in altered["items"] if item["id"] == "request-0")
    assert bad["result"]["alignments"][0]["providerNodeId"] == "w"
    bad["result"]["alignments"][0]["providerNodeId"] = ""
    raw = canonical(altered).encode()
    rejected = replay_parser(
        account, binding.model_copy(update={"response_sha256": sha256(raw).hexdigest()}), req, raw
    )
    assert [(a.request_id, a.status) for a in rejected.attempts] == [
        ("request-0", "rejected"),
        ("request-1", "proposed"),
    ]
