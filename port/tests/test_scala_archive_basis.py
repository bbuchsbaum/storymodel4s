"""Imported segment wording must be grounded in the exact recovered claims."""

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest
from test_segment_summaries import account as recall_account
from test_segment_summaries import spec

from storymodel.cli import main
from storymodel.local_evidence import infer_accounts
from storymodel.rich_account import situation_table
from storymodel.scala_source_import import _import_source, import_scala_source, verify_scala_source
from storymodel.scala_summary_import import (
    ScalaSummaryImportRequest,
    import_scala_summaries,
    verify_scala_summary_import,
)
from storymodel.serialization import canonical, digest

DIRECTORY = Path(__file__).resolve().parents[1] / "evidence/scala-source-import"
FIXTURE = DIRECTORY / "summary-premises-0.7.0.json"
ROOT = "segment-summary-archive:root"
EVENT = "segment-summary-archive:event"


def root_segment(result):
    return next(row for row in result.segments if row.segment.id == ROOT)


def test_jvm_upstream_only_summary_reaches_retrieval_with_original_grounding():
    raw = FIXTURE.read_bytes()
    source = import_scala_source(raw)
    rows = {s.situation: s for s in situation_table(source.account)}
    ids = source.bindings.situation_ids
    (manner,) = rows[ids[EVENT]].circumstances
    (time,) = rows[ids["outcome"]].circumstances
    assert (manner.kind, manner.label, time.kind, time.label) == ("manner", "ca", "time", "ed")
    assert not rows[ids["condition"]].circumstances
    assert len(source.account.entities) == 3
    assert source.archive_only == {"trajectory.steps": 2, "graph.relations.participants": 1}
    (agent,) = source.retained_participants
    assert (agent.meta.id, agent.meta.status) == ("agent-claim", "hypothesized")
    assert len(source.account.temporal_relations) == 1
    root = root_segment(source.summaries)
    policy = source.summaries.projection.policy
    summary = policy.summaries.entries[root.target]
    assert summary.text == "violetmarker" and summary.status == "linguistically-entailed"
    assert summary.evidence == ()
    assert set(summary.premises) == {
        time.id,
        manner.id,
        ids["outcome"],
        ids[EVENT],
    }
    assert summary.alternatives[0].text == "ambermarker" and summary.credence.raw.value == 1.0
    assert {(r.meta.id, r.live_id, r.reason) for r in source.circumstance_records} == {
        ("cause-manner-circumstance", manner.id, None),
        ("outcome-time-circumstance", time.id, None),
    }
    recall = recall_account("recall", "violetmarker")
    inferred = infer_accounts(source.account, recall, spec(recall, policy))
    nominations = inferred.evidence.retrieval[0].nominations
    assert [n.target for n in nominations] == [root.target]
    # One of four distinct source lemmas matches. The conjectured agent adds no name.
    assert nominations[0].score == pytest.approx(1 / 4)
    (cell,) = inferred.evidence.cells
    assert cell.terms["semantic"] == pytest.approx(3 / 4)
    assert any(
        m.state == cell.state.id and m.probability > 0 for m in inferred.inference.posterior[0].mass
    )
    assert verify_scala_source(raw, source) == source


def test_summary_premises_resolve_to_the_actual_temporal_and_causal_claims():
    wire = json.loads(FIXTURE.read_bytes())
    relations = wire["graph"]["relations"]
    basis = wire["graph"]["segments"][ROOT]["summary"]["value"]["meta"]["evidence"][0]
    basis["upstream"] = [relations[layer][0]["meta"]["id"] for layer in ("temporal", "causal")]
    result = import_scala_source(canonical(wire).encode())
    root = root_segment(result.summaries)
    summary = result.summaries.projection.policy.summaries.entries[root.target]
    assert set(summary.premises) == {
        result.account.temporal_relations[0].id,
        result.account.relations[0].id,
    }


def test_independent_claims_about_the_same_phrase_keep_both_original_attributions():
    wire = json.loads(FIXTURE.read_bytes())
    graph = wire["graph"]
    original = graph["relations"]["circumstances"][0]
    corroborating = deepcopy(original)
    corroborating["meta"]["id"] = "independent-manner"
    corroborating["meta"]["evidence"][0].update(
        id="independent-citation", extractor="second-reader"
    )
    graph["relations"]["circumstances"].append(corroborating)
    graph["segments"][ROOT]["summary"]["value"]["meta"]["evidence"][0]["upstream"].append(
        "independent-manner"
    )
    result = import_scala_source(canonical(wire).encode())
    rows = [r for r in result.circumstance_records if r.kind == "manner"]
    assert len(rows) == 2 and rows[0].live_id == rows[1].live_id
    assert {r.meta.id for r in rows} == {"cause-manner-circumstance", "independent-manner"}
    assert len(result.account.circumstances) == 2
    assert "graph.relations.circumstances" not in result.archive_only
    root = root_segment(result.summaries)
    assert root.status == "imported" and len(root.segment.summary.meta.evidence[0].upstream) == 5
    assert len(result.summaries.projection.policy.summaries.entries[root.target].premises) == 4


@pytest.mark.parametrize(
    "replacement", ["foreign", "person-claim", "segment-summary-archive:summary", None]
)
def test_inference_withholds_the_whole_summary_if_any_premise_loses_its_owner(replacement):
    wire = json.loads(FIXTURE.read_bytes())
    summary = wire["graph"]["segments"][ROOT]["summary"]["value"]
    support = summary["meta"]["evidence"][0]
    if replacement:
        support["upstream"][-1] = replacement
    else:
        support["upstream"] = []
    result = import_scala_source(canonical(wire).encode())
    root = root_segment(result.summaries)
    assert root.status == "unbound-premises"
    assert root.target not in result.summaries.projection.policy.summaries.entries
    recall = recall_account("recall", "violetmarker")
    run = infer_accounts(result.account, recall, spec(recall, result.summaries.projection.policy))
    assert run.evidence.retrieval[0].nominations == ()


@pytest.mark.parametrize(
    "change", ["substring", "point", "unrelated-citation", "gap", "hypothesis"]
)
def test_unwitnessed_circumstance_keeps_record_and_withholds_dependent_wording(change):
    wire = json.loads(FIXTURE.read_bytes())
    row = wire["graph"]["relations"]["circumstances"][0]
    if change == "substring":
        row["label"] = "a"
    elif change == "point":
        row["support"] = [{"span": {"start": 1, "end": 1}}]
    elif change == "unrelated-citation":
        row["meta"]["evidence"][0]["spans"] = [{"span": {"start": 4, "end": 6}}]
    elif change == "gap":
        row.update(
            label="cs", support=[{"span": {"start": 0, "end": 1}}, {"span": {"start": 3, "end": 4}}]
        )
    else:
        row["meta"]["status"] = "Hypothesized"
    result = import_scala_source(canonical(wire).encode())
    assert len(result.account.circumstances) == 1
    (held,) = [r for r in result.circumstance_records if r.live_id is None]
    assert (
        held.label == row["label"] and held.meta.id == row["meta"]["id"] and held.reason is not None
    )
    assert held.meta.id not in result.bindings.claim_owners
    assert [(s.start, s.end) for s in held.support] == [
        (s["span"]["start"], s["span"]["end"]) for s in row["support"]
    ]
    assert result.archive_only["graph.relations.circumstances"] == 1
    assert root_segment(result.summaries).status == "unbound-premises"


def test_raw_unit_selectors_and_adjacent_piece_boundaries_survive_live_import():
    wire = json.loads(FIXTURE.read_bytes())
    row = wire["graph"]["relations"]["circumstances"][0]
    token = next(u["id"] for u in wire["atlas"]["units"] if u["kind"] == "Token")
    row["support"] = [{"unit": token, "span": {"start": i, "end": i + 1}} for i in (0, 1)]
    result = import_scala_source(canonical(wire).encode())
    receipt = next(r for r in result.circumstance_records if r.meta.id == row["meta"]["id"])
    assert [(s.start, s.end, s.unit) for s in receipt.support] == [(0, 1, token), (1, 2, token)]
    assert receipt.live_id is not None and root_segment(result.summaries).status == "imported"


def test_archive_phrase_offsets_count_utf16_units_including_surrogate_pairs():
    wire = json.loads(FIXTURE.read_bytes())
    text = "𐐀used"
    checksum = sha256(text.encode()).hexdigest()
    wire["source"].update(
        rawText=text, canonicalText=text, rawChecksum=checksum, canonicalChecksum=checksum
    )
    manner, _ = wire["graph"]["relations"]["circumstances"]
    manner["label"] = "𐐀"
    result = import_scala_source(canonical(wire).encode())
    assert {c.label for c in result.account.circumstances} == {"𐐀", "ed"}
    manner["support"][0]["span"]["end"] = 1
    with pytest.raises(ValueError, match="UTF-16"):
        import_scala_source(canonical(wire).encode())


def test_standalone_premise_replay_requires_the_reconstructed_account(tmp_path):
    raw = FIXTURE.read_bytes()
    source = import_scala_source(raw, export_permission="allowed")
    request = ScalaSummaryImportRequest.for_source(
        source.account, raw, document=source.account.documents[0].id, bind_recovered_premises=True
    )
    imported = import_scala_summaries(source.account, raw, request)
    assert imported.projection == source.summaries.projection
    assert verify_scala_summary_import(source.account, raw, imported, request) == imported
    # A new request digest for a valid subset of the very same account cannot license old IDs.
    partial = source.account.model_copy(update={"circumstances": ()})
    partial_request = ScalaSummaryImportRequest.for_source(
        partial, raw, document=request.document, bind_recovered_premises=True
    )
    with pytest.raises(ValueError, match="exact reconstructed"):
        import_scala_summaries(partial, raw, partial_request)
    # A caller may still select an explicit projection and supply the occurrence bindings.
    policy = source.summaries.projection.policy.model_copy(update={"summaries": None})
    bound = {row.segment.id: row.target for row in source.summaries.segments}
    wrong = request.model_copy(update={"bindings": {ROOT: bound["scene"]}})
    with pytest.raises(ValueError, match="recovered segment occurrence"):
        import_scala_summaries(source.account, raw, wrong)
    external = request.model_copy(update={"projection": policy, "bindings": bound})
    assert import_scala_summaries(source.account, raw, external).projection == imported.projection
    same_tree = external.model_copy(update={"bindings": {}})
    same_result = import_scala_summaries(source.account, raw, same_tree)
    assert same_result.projection == imported.projection
    assert all(row.matching == "explicit" for row in same_result.segments)
    catalog = imported.projection.policy.summaries
    foreign = catalog.model_copy(update={"account_sha256": "0" * 64})
    foreign_policy = imported.projection.policy.model_copy(update={"summaries": foreign})
    with pytest.raises(ValueError, match="another account snapshot"):
        import_scala_summaries(
            source.account, raw, request.model_copy(update={"projection": foreign_policy})
        )
    legacy = external.model_copy(
        update={"schema_version": "storymodel.scala-summary-import-request/v1"}
    )
    assert (
        root_segment(import_scala_summaries(source.account, raw, legacy)).status
        == "unbound-premises"
    )
    acct, specfile, result = (tmp_path / key for key in ("source.json", "spec.json", "result.json"))
    acct.write_text(source.account.model_dump_json())
    specfile.write_text(request.model_dump_json())
    assert (
        main(
            [
                "import-scala-summaries",
                str(acct),
                str(FIXTURE),
                "--spec",
                str(specfile),
                "--output",
                str(result),
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "verify-scala-summaries",
                str(acct),
                str(FIXTURE),
                str(result),
                "--spec",
                str(specfile),
            ]
        )
        == 0
    )


def test_v3_source_receipt_still_replays_its_original_coverage():
    w = json.loads((DIRECTORY / "groups-0.7.0.json").read_bytes())
    g = w["graph"]
    g["relations"]["circumstances"] = [
        dict(
            situation="unknown",
            kind="Time",
            label="zzz",
            support=[],
            meta=g["situations"]["condition"]["node"]["meta"],
        )
    ]
    raw = canonical(w).encode()
    old = _import_source(raw, "allowed", "storymodel.scala-source-import/v3")
    # Recorded against 9b04f392e before v4 implementation.
    assert (
        digest(old.model_dump(mode="json"))
        == "033bc8da737b2381accb0022cddb6f779f28441fc77b025101d95d6f8f429d47"
    )
    assert verify_scala_source(raw, old, export_permission="allowed") == old
    with pytest.raises(ValueError):
        import_scala_source(raw)
