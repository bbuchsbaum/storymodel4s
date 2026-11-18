"""Import producer-written archives and exercise them through normal account inference."""

from __future__ import annotations

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest
from test_segment_summaries import account, spec

from storymodel.accounts import make_account
from storymodel.cli import main
from storymodel.local_evidence import infer_accounts
from storymodel.model import Document, Span, Support, Unit
from storymodel.scala_summary_import import (
    ScalaSummaryImportRequest,
    ScalaSummaryImportResult,
    import_scala_summaries,
    verify_scala_summary_import,
)
from storymodel.segment_summaries import SummaryGap

ARCHIVES = Path(__file__).resolve().parents[1] / "evidence/scala-summary-import"


def archive(version="0.7.0", case="stated"):
    return (ARCHIVES / f"model-{version}-{case}.json").read_bytes()


def wire_edit(change):
    model = json.loads(archive())
    (segment,) = model["graph"]["segments"].values()
    change(model, segment)
    return json.dumps(model).encode()


@pytest.mark.parametrize("version", ["0.5.0", "0.6.0", "0.7.0"])
def test_jvm_stated_claim_reaches_python_inference(version):
    raw = archive(version)
    source = account("source", "anchor")
    row = source.units[0].id
    imported = import_scala_summaries(source, raw)
    assert imported.archive_version == version
    assert imported.archive_sha256 == sha256(raw).hexdigest()
    assert [(r.target, r.matching, r.status) for r in imported.segments] == [
        (row, "unique-support", "imported")
    ]
    summary = imported.projection.policy.summaries.entries[row]
    assert (summary.text, summary.status) == ("violetmarker", "hypothesized")
    assert summary.credence.raw.value == 1.0
    assert summary.credence.calibrated is None
    assert [(a.text, a.credence.raw.value) for a in summary.alternatives] == [("ambermarker", 0.5)]
    (record,) = imported.segments
    original = record.segment.summary.meta
    if version == "0.5.0":
        assert record.segment.meta is None
    else:
        assert record.segment.meta.id != original.id
    (cite,) = original.evidence
    assert (cite.spans[0].start, cite.spans[0].end) == (0, 6)
    assert cite.spans[0].unit and cite.extractor and cite.stage
    for word, expected in (("violetmarker", [0.5]), ("anchor", [0.5]), ("ambermarker", [])):
        recall = account("recall", word)
        result = infer_accounts(source, recall, spec(recall, imported.projection.policy))
        assert [c.terms["semantic"] for c in result.evidence.cells] == expected
    readback = ScalaSummaryImportResult.model_validate_json(imported.model_dump_json())
    assert verify_scala_summary_import(source, raw, readback) == imported
    with pytest.raises(ValueError):
        verify_scala_summary_import(source, raw, imported.model_copy(update={"segments": ()}))


@pytest.mark.parametrize("reason", ["not-proposed", "not-accepted", "not-emitted"])
def test_jvm_gap_does_not_consume_or_replace_source_support(reason):
    source, recall = account("source", "anchor"), account("recall", "anchor")
    imported = import_scala_summaries(source, archive(case=reason))
    assert imported.projection.policy.summaries.entries[source.units[0].id] == SummaryGap(
        reason=reason
    )
    actual = infer_accounts(source, recall, spec(recall, imported.projection.policy))
    assert actual.evidence.cells[0].terms["semantic"] == 0.0


def test_duplicate_support_requires_a_checked_occurrence_binding():
    seed = account("source", "anchor")
    row = seed.units[0]
    scene = Unit(kind="scene", support=row.support)
    source = make_account(seed.documents, units=(scene, row))
    raw = archive()
    pending = import_scala_summaries(source, raw)
    (record,) = pending.segments
    assert (record.status, record.target) == ("ambiguous", None)
    assert pending.projection.policy.summaries.entries == {}
    declared = ScalaSummaryImportRequest.for_source(
        source, raw, document=seed.documents[0].id, bindings={record.segment.id: scene.id}
    )
    imported = import_scala_summaries(source, raw, declared)
    assert [(r.target, r.matching) for r in imported.segments] == [(scene.id, "explicit")]
    assert row.id not in imported.projection.policy.summaries.entries
    with pytest.raises(ValueError):
        import_scala_summaries(
            source, raw, declared.model_copy(update={"bindings": {record.segment.id: "invented"}})
        )


def test_equal_text_on_two_editions_requires_document_and_hull_does_not_match_support():
    docs = tuple(Document.create(key, "source", "anchor") for key in ("one", "two"))
    units = tuple(
        Unit(
            kind="row",
            support=Support(document=doc.id, spans=(Span(start=0, end=2), Span(start=3, end=6))),
        )
        for doc in docs
    )
    source = make_account(docs, units=units)
    raw = archive()
    with pytest.raises(ValueError, match="exactly one"):
        import_scala_summaries(source, raw)
    request = ScalaSummaryImportRequest.for_source(source, raw, document=docs[0].id)
    imported = import_scala_summaries(source, raw, request)
    assert [s.status for s in imported.segments] == ["unmatched"]
    bound = request.model_copy(update={"bindings": {imported.segments[0].segment.id: units[0].id}})
    with pytest.raises(ValueError, match="support"):
        import_scala_summaries(source, raw, bound)


def test_bytes_account_and_edition_are_bound_separately():
    raw = archive()
    first = account("source", "anchor")
    second = account("source", "anchor", name="different-edition")
    request = ScalaSummaryImportRequest.for_source(first, raw, document=first.documents[0].id)
    with pytest.raises(ValueError, match="account or archive"):
        import_scala_summaries(second, raw, request)
    with pytest.raises(ValueError, match="account or archive"):
        import_scala_summaries(first, raw + b"\n", request)
    with pytest.raises(ValueError, match="exactly one"):
        import_scala_summaries(account("source", "Anchor"), raw)


def test_import_preserves_existing_claim_on_conflict_and_is_idempotent():
    source = account("source", "anchor")
    raw = archive()
    first = import_scala_summaries(source, raw)
    for data, status in [
        (raw, "already-present"),
        (archive(case="not-accepted"), "existing-summary-conflict"),
    ]:
        requested = ScalaSummaryImportRequest.for_source(
            source, data, document=source.documents[0].id, projection=first.projection.policy
        )
        again = import_scala_summaries(source, data, requested)
        assert again.segments[0].status == status
        assert again.projection == first.projection


@pytest.mark.parametrize(
    "mode,reason", [("human", "unknown-adjudicator"), ("upstream", "unbound-premises")]
)
def test_unportable_evidence_remains_archived_without_becoming_a_scoring_claim(mode, reason):
    def alter(_, segment):
        meta = segment["summary"]["value"]["meta"]
        if mode == "human":
            meta["status"] = "HumanAdjudicated"
        else:
            meta["evidence"][0]["upstream"] = [segment["meta"]["id"]]
            meta["evidence"][0].pop("spans")

    source = account("source", "anchor")
    saved = import_scala_summaries(source, wire_edit(alter))
    (row,) = saved.segments
    assert (row.status, row.target) == (reason, source.units[0].id)
    assert saved.projection.policy.summaries.entries == {}
    assert row.segment.summary.text == "violetmarker"


@pytest.mark.parametrize("field", ["rawChecksum", "canonicalChecksum", "canonicalText"])
def test_wrong_source_in_archive_fails_before_matching(field):
    source = account("source", "anchor")
    raw = wire_edit(lambda model, _: model["source"].update({field: "0" * 64}))
    with pytest.raises(ValueError):
        import_scala_summaries(source, raw)


def test_explicit_bindings_must_preserve_primary_ancestry():
    def add_child(model, segment):
        child = deepcopy(segment)
        child.update(id="child", kind="Scene", level=1)
        segment["level"] = 2
        child["meta"]["id"] = "child-exists"
        child["summary"] = {"summary": "unsummarized", "gap": "not-proposed"}
        model["graph"]["segments"]["child"] = child
        event_edge = model["hierarchy"]["containment"][0]
        edge = deepcopy(event_edge)
        event_edge["parent"] = "child"
        edge["meta"]["id"] = "parent-edge"
        model["hierarchy"]["containment"].append(edge)
        edge["member"] = {"type": "Segment", "id": "child"}

    raw = wire_edit(add_child)
    seed = account("source", "anchor")
    scene = Unit(kind="scene", support=seed.units[0].support)
    child = Unit(kind="row", parent=scene.id, support=scene.support)
    source = make_account(seed.documents, units=(scene, child))
    root = "segment-summary-archive:root"

    def bind(bindings):
        spec = ScalaSummaryImportRequest.for_source(
            source, raw, document=seed.documents[0].id, bindings=bindings
        )
        return import_scala_summaries(source, raw, spec)

    compatible = bind({root: scene.id, "child": child.id})
    assert {r.segment.id: r.target for r in compatible.segments} == {
        root: scene.id,
        "child": child.id,
    }
    with pytest.raises(ValueError, match="ancestry"):
        bind({root: child.id, "child": scene.id})
    with pytest.raises(ValueError, match="distinct"):
        bind({root: child.id, "child": child.id})


@pytest.mark.parametrize(
    "change",
    [
        lambda m, s: m.update(schemaVersion="0.8.0"),
        lambda m, s: s.update(id="wrong-map-key"),
        lambda m, s: s["summary"]["value"]["meta"]["evidence"][0]["spans"][0].update(
            unit="foreign"
        ),
        lambda m, s: s["summary"]["value"]["meta"]["credence"]["score"].update(
            value="0x7ff8000000000000"
        ),
        lambda m, s: m["hierarchy"]["containment"][0].update(
            member={"type": "Segment", "id": s["id"]}
        ),
    ],
    ids=["unknown-version", "map-key", "foreign-unit", "nan-bits", "cycle"],
)
def test_malformed_archive_refused_at_intake(change):
    with pytest.raises(ValueError):
        import_scala_summaries(account("source", "anchor"), wire_edit(change))


def test_utf16_span_cannot_cut_a_surrogate_pair():
    # Six UTF-16 units, five Python characters. Offset 1 splits the initial character.
    text = "🌒chor"
    doc = Document.create("utf16", "source", text)
    row = Unit(kind="row", support=Support(document=doc.id, spans=(Span(start=0, end=6),)))
    source = make_account((doc,), units=(row,))

    def replace_text(model, segment, start=0):
        checksum = sha256(text.encode()).hexdigest()
        model["source"].update(
            rawText=text, canonicalText=text, rawChecksum=checksum, canonicalChecksum=checksum
        )
        segment["summary"]["value"]["meta"]["evidence"][0]["spans"][0]["span"]["start"] = start

    assert import_scala_summaries(source, wire_edit(replace_text)).segments[0].status == "imported"
    with pytest.raises(ValueError, match="UTF-16"):
        import_scala_summaries(source, wire_edit(lambda m, s: replace_text(m, s, 1)))


def test_calibration_and_signed_raw_score_are_independent():
    def measured(_, segment):
        belief = segment["summary"]["value"]["meta"]["credence"]
        belief["score"]["value"] = "0xc004000000000000"
        belief["basis"] = {
            "type": "Calibrated",
            "probability": "0x3fd0000000000000",
            "model": "calibration-A",
        }

    source = account("source", "anchor")
    result = import_scala_summaries(source, wire_edit(measured))
    belief = result.projection.policy.summaries.entries[source.units[0].id].credence
    assert (belief.raw.value, belief.calibrated.probability, belief.calibrated.model) == (
        -2.5,
        0.25,
        "calibration-A",
    )


def test_recorded_provider_provenance_survives_import():
    call = {
        "provider": "recorded",
        "model": "fixture",
        "version": "1",
        "promptTemplateVersion": "v1",
        "inputChecksum": "a" * 64,
        "outputChecksum": "b" * 64,
        "cached": False,
        "seed": 17,
        "params": {"temperature": "0"},
    }

    def add_call(_, segment):
        segment["summary"]["value"]["meta"]["provenance"]["calls"] = [call]

    source = account("source", "anchor")
    saved = import_scala_summaries(source, wire_edit(add_call))
    assert saved.segments[0].segment.summary.meta.provenance.calls[0].model_dump() == call
    call["seed"] = True
    with pytest.raises(ValueError, match="seed"):
        import_scala_summaries(source, wire_edit(add_call))


def test_anchored_evidence_cannot_be_reduced_to_its_text_spans():
    def anchored(_, segment):
        citation = segment["summary"]["value"]["meta"]["evidence"][0]
        citation["anchors"] = {
            "anchors": [{"type": "Text", "bundle": "b", "stream": "s", "spans": citation["spans"]}]
        }

    with pytest.raises(ValueError, match="anchored evidence"):
        import_scala_summaries(account("source", "anchor"), wire_edit(anchored))


@pytest.mark.parametrize(
    "location,status", [("segment", "unmatched"), ("claim", "empty-evidence-span")]
)
def test_zero_width_scala_spans_remain_inspectable(location, status):
    def add_point(_, segment):
        spans = (
            segment["support"]
            if location == "segment"
            else segment["summary"]["value"]["meta"]["evidence"][0]["spans"]
        )
        spans.append({"span": {"start": 2, "end": 2}})

    result = import_scala_summaries(account("source", "anchor"), wire_edit(add_point))
    assert result.segments[0].status == status
    assert result.projection.policy.summaries.entries == {}


def test_archive_cli_matches_api_and_denied_account_precedes_archive_read(tmp_path, capsys):
    source = account("source", "anchor")
    source_path = tmp_path / "source.json"
    source_path.write_text(source.model_dump_json())
    out = tmp_path / "result.json"
    inputs = [str(source_path), str(ARCHIVES / "model-0.7.0-stated.json")]
    assert main(["import-scala-summaries", *inputs, "--output", str(out)]) == 0
    assert json.loads(out.read_text()) == import_scala_summaries(source, archive()).model_dump(
        mode="json"
    )
    assert main(["verify-scala-summaries", *inputs, str(out)]) == 0
    source_path.write_text(
        source.model_copy(update={"export_permission": "denied"}).model_dump_json()
    )
    assert main(["import-scala-summaries", str(source_path), str(tmp_path / "missing.json")]) != 0
    assert "denies Scala summary export" in capsys.readouterr().err
