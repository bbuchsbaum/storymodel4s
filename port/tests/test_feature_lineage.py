import json
from hashlib import sha256
from pathlib import Path

import pytest

from storymodel.accounts import make_account
from storymodel.artifacts import publish_json
from storymodel.evidence_features import EvidenceFeatureSpec, evidence_features
from storymodel.feature_lineage import (
    DependencyIndex,
    FeatureLineage,
    FeatureLineageRequest,
    feature_lineage,
    verify_feature_lineage,
)
from storymodel.feature_windows import Lexicon
from storymodel.model import Document, Span, Support, Unit
from storymodel.narrative_windows import NarrativeWindowSpec, narrative_windows
from storymodel.serialization import digest
from storymodel.surface_windows import (
    MeasuredWindowSpec,
    SurfaceWindowSpec,
    TokenFeatureTrack,
    TokenMeasurement,
    surface_windows,
)


def case():
    doc = Document.create("xyz", "source", "AA BB AA")
    scene = Unit(kind="scene", support=Support(document=doc.id, spans=(Span(start=0, end=2),)))
    account = make_account((doc,), units=(scene,), export_permission="allowed")
    ratings = Lexicon(name="ratings", units="points", entries={"aa": 5, "bb": 2})
    native = SurfaceWindowSpec(document=doc.id, width=2, measure="lexicon", lexicon=ratings)
    graph = EvidenceFeatureSpec(document=doc.id, targets=(scene.id,), measure=ratings)
    neighborhood = NarrativeWindowSpec(
        document=doc.id, targets=(scene.id,), measure=ratings, family="scene", half_width=1
    )
    track = TokenFeatureTrack(
        document=doc.id,
        name="external",
        units="points",
        producer="control",
        receipt_sha256=digest("input-file"),
        observations=(TokenMeasurement(span=Span(start=0, end=2), status="observed", value=5),),
    )
    measured = MeasuredWindowSpec(track=track, width=2)
    return account, FeatureLineageRequest(specs=(native, graph, neighborhood, measured))


def test_lineage_joins_exact_artifacts_and_shared_readings_across_four_workflows(tmp_path):
    account, request = case()
    native, graph, neighborhood, measured = request.specs
    lineage = feature_lineage(account, request)
    expected = (
        surface_windows(account, native),
        evidence_features(account, graph),
        narrative_windows(account, neighborhood),
        surface_windows(account, measured),
    )
    for i, (out, actual) in enumerate(zip(lineage.outputs, expected, strict=True)):
        path = tmp_path / f"result-{i}.json"
        publish_json(path, actual.model_dump(mode="json"))
        assert out.artifact_sha256 == sha256(path.read_bytes()).hexdigest()
    assert [r.recipe for r in lineage.outputs] == [
        "recipe:" + digest(s.model_dump(mode="json")) for s in request.specs
    ]
    idx = lineage.dependencies()
    keys = [o.measurement for o in lineage.outputs]
    assert all(
        idx.is_raw(k) for k in (account.documents[0].id, account.units[0].id, native.lexicon.id)
    )
    assert idx.stale_descendants(native.lexicon.id).intersection(keys) == set(keys[:3])
    assert idx.stale_descendants(account.units[0].id).intersection(keys) == set(keys[1:3])
    receipt = "receipt:" + measured.track.receipt_sha256
    assert idx.stale_descendants(receipt).intersection(keys) == {keys[3]}
    assert idx.inputs_of(measured.track.id) == {account.documents[0].id, receipt}
    assert all(account.documents[0].id in idx.ancestors(k) for k in keys)
    readings = {n.key for n in lineage.nodes if n.kind == "token-readings"}
    assert len(readings) == 2
    assert len(set.intersection(*(set(idx.inputs_of(k)) & readings for k in keys[:3]))) == 1
    assert len(set(keys)) == 4
    verify_feature_lineage(
        account, request, FeatureLineage.model_validate_json(lineage.model_dump_json())
    )


def test_unrelated_account_edit_rebinds_artifact_without_changing_measurement():
    account, request = case()
    original = feature_lineage(account, request)
    extra = Document.create("other", "source", "XX")
    expanded = make_account(
        (*account.documents, extra), units=account.units, export_permission="allowed"
    )
    revised = feature_lineage(expanded, request)
    assert revised.account_sha256 != original.account_sha256
    assert revised.nodes == original.nodes
    assert all(
        a.measurement == b.measurement and a.artifact_sha256 != b.artifact_sha256
        for a, b in zip(original.outputs, revised.outputs, strict=True)
    )
    with pytest.raises(ValueError, match="replayed"):
        verify_feature_lineage(expanded, request, original)


def test_same_numeric_values_still_distinguish_producer_and_selected_population():
    account, request = case()
    track_spec = request.specs[-1]
    replacement = TokenFeatureTrack(
        **{**track_spec.track.model_dump(exclude={"id"}), "receipt_sha256": digest("other-file")}
    )
    variants = FeatureLineageRequest(
        specs=(
            track_spec,
            track_spec.model_copy(update={"track": replacement}),
            track_spec.model_copy(update={"eligibility": "all-tokens"}),
        )
    )
    receipt = feature_lineage(account, variants)
    assert len({n.key for n in receipt.nodes if n.kind == "token-readings"}) == 3
    assert len({o.measurement for o in receipt.outputs}) == 3
    # Both changes preserve the numeric scores on this all-word input.
    scores = [tuple(w.value for w in surface_windows(account, s).windows) for s in variants.specs]
    assert scores[0] == scores[1] == scores[2]


def test_repeat_recipes_share_records_and_reordering_preserves_the_graph():
    account, request = case()
    a, b, *_ = request.specs
    first = feature_lineage(account, FeatureLineageRequest(specs=(a, b, a)))
    second = feature_lineage(account, FeatureLineageRequest(specs=(b, a)))
    assert first.nodes == second.nodes
    assert first.outputs == (second.outputs[1], second.outputs[0], second.outputs[1])
    empty = feature_lineage(account, FeatureLineageRequest(specs=()))
    assert empty.nodes == empty.outputs == ()


def test_graph_refuses_undeclared_nodes_duplicates_and_cycles_and_checks_artifact_binding():
    with pytest.raises(ValueError, match="undeclared"):
        DependencyIndex({"a": ["missing"]})
    for mapping in ({"a": ["a"]}, {"a": ["b"], "b": ["c"], "c": ["a"]}):
        with pytest.raises(ValueError, match="cycle"):
            DependencyIndex(mapping)
    idx = DependencyIndex({"a": ()})
    for query in (idx.is_raw, idx.ancestors, idx.inputs_of, idx.stale_descendants):
        with pytest.raises(ValueError, match="unknown"):
            query("misspelt")
    account, request = case()
    actual = feature_lineage(account, request)
    with pytest.raises(ValueError, match="duplicate"):
        FeatureLineage.model_validate(
            actual.model_copy(update={"nodes": actual.nodes + actual.nodes[:1]})
        )
    # A self-consistent graph and a syntactically valid digest do not authenticate a producer.
    output = actual.outputs[0].model_copy(update={"artifact_sha256": "1" * 64})
    tampered = actual.model_copy(update={"outputs": (output, *actual.outputs[1:])})
    with pytest.raises(ValueError, match="replayed"):
        verify_feature_lineage(account, request, tampered)


def test_iterative_graph_handles_a_chain_deeper_than_the_python_call_stack():
    nodes = {str(i): (str(i - 1),) if i else () for i in range(4500)}
    idx = DependencyIndex(nodes)
    assert idx.ancestors("4499") == set(nodes) - {"4499"}
    assert idx.stale_descendants("0") == set(nodes) - {"0"}


def test_jvm_diamond_and_checked_failure_modes():
    receipt = json.loads(
        (Path(__file__).parents[1] / "evidence/feature-lineage/results.json").read_bytes()
    )
    nodes = {
        "raw-a": (),
        "raw-b": (),
        "left": ("raw-a",),
        "right": ("raw-a", "raw-b"),
        "top": ("left", "right"),
        "other": ("raw-b",),
    }
    idx = DependencyIndex(nodes)
    assert {r["key"] for r in receipt["queries"]} == nodes.keys()
    for r in receipt["queries"]:
        k = r["key"]
        assert idx.is_raw(k) == r["raw"]
        assert idx.inputs_of(k) == set(r["inputs"])
        assert idx.ancestors(k) == set(r["ancestors"])
        assert idx.stale_descendants(k) == set(r["stale"])
    assert receipt["refused"] == {"duplicate": True, "self": True, "cycle": True}
    assert receipt["unknownIsRaw"] is True
    with pytest.raises(ValueError, match="unknown"):
        idx.is_raw("unknown")
