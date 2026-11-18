import json

import pytest
from test_parser_replay import bound, recording

from storymodel.amr import decode_penman
from storymodel.amr_export import InexpressibleChart, encode_penman, export_observation
from storymodel.cli import main
from storymodel.frame_lexicon import FrameLexicon
from storymodel.parser_replay import replay_parser
from storymodel.proposition import (
    UNKNOWN_TARGET,
    LiteralTarget,
    LiteralValue,
    Polarity,
    PropositionRelation,
    RoleAssignment,
    SourceRole,
)


def test_strict_export_detects_role_and_embedding_added_by_reimport():
    chart, _ = decode_penman("(w / want-01 :ARG1 (g / go-02))")
    original = chart.relations[0]
    partial = chart.model_copy(
        update={
            "relations": (
                original.model_copy(update={"role": RoleAssignment(source=original.role.source)}),
            ),
            "embedded": (),
        }
    )
    with pytest.raises(InexpressibleChart) as error:
        encode_penman(partial)
    lossy = encode_penman(partial, policy="lossy")
    assert error.value.differences == lossy.differences
    before, after, held = lossy.differences
    assert before.before["role"]["normalized"] is None and before.after is None
    assert after.after["role"]["normalized"] == "patient" and after.before is None
    assert held.before is None and held.after == {
        "container": "w",
        "kind": "desire",
        "content": "g",
    }
    assert decode_penman(lossy.penman)[0] == chart


def test_partial_chart_reports_missing_focus_unknown_polarity_concept_and_filler():
    graph, _ = decode_penman("(w / want-01)")
    partial = graph.model_copy(
        update={
            "focus": None,
            "polarity": {"w": Polarity.UNKNOWN},
            "concepts": {"w": graph.concepts["w"].model_copy(update={"gloss": "study annotation"})},
            "relations": (
                PropositionRelation(
                    from_id="w",
                    role=RoleAssignment(source=SourceRole.numbered(2)),
                    to=UNKNOWN_TARGET,
                ),
            ),
        }
    )
    result = encode_penman(partial, policy="lossy")
    changes = {d.field: d for d in result.differences}
    assert set(changes) == {"focus", "concept", "polarity", "relation"}
    assert (changes["focus"].before, changes["focus"].after) == (None, "w")
    assert (changes["polarity"].before, changes["polarity"].after) == ("unknown", "positive")
    assert changes["concept"].before["gloss"] == "study annotation"
    assert changes["concept"].after["gloss"] is None
    assert changes["relation"].after is None
    with pytest.raises(InexpressibleChart):
        encode_penman(partial)


def test_strict_conversion_uses_exact_frame_lexicon_and_compares_literal_types():
    empty = FrameLexicon(version="none", frames=())
    graph, _ = decode_penman("(w / want-01 :ARG0 (x / item) :quant 11)", lexicon=empty)
    perfect = encode_penman(graph, lexicon=empty)
    assert perfect.differences == () and perfect.lexicon_sha256 == empty.sha256
    with pytest.raises(InexpressibleChart):
        encode_penman(graph)
    relations = tuple(
        r.model_copy(update={"to": LiteralTarget(value=LiteralValue.symbol("11"))})
        if r.role.source.value == "quant"
        else r
        for r in graph.relations
    )
    changed = graph.model_copy(update={"relations": relations})
    with pytest.raises(InexpressibleChart):
        encode_penman(changed, lexicon=empty)
    report = encode_penman(changed, lexicon=empty, policy="lossy")
    assert [
        d.before["to"]["value"]["tag"] if d.before else d.after["to"]["value"]["tag"]
        for d in report.differences
    ] == ["symbol", "number"]


def test_cli_bound_observation_preserves_spans_and_checks_saved_output_and_grant(tmp_path):
    account, q, r = recording()
    binding, request, response = bound(account, q, r)
    inventory = replay_parser(account, binding, request, response).charts
    obs = inventory.observations[0]
    result = export_observation(account, inventory, obs.id)
    assert result.observation == obs and len(obs.alignments) == 1
    assert [(s.start, s.end) for s in result.observation.alignments[0].support.spans] == [
        (0, 1),
        (5, 6),
    ]
    assert result.graph.differences == ()
    a, i, out = (tmp_path / name for name in ("account.json", "charts.json", "result.json"))
    a.write_text(account.model_dump_json())
    i.write_text(inventory.model_dump_json())
    arguments = [str(a), str(i), obs.id]
    assert main(["export-penman", *arguments, "--output", str(out)]) == 0
    assert json.loads(out.read_bytes()) == result.model_dump(mode="json")
    assert main(["verify-penman-export", *arguments, str(out)]) == 0
    assert main(["export-penman", *arguments, "--output", str(out)]) == 2
    changed = json.loads(out.read_bytes())
    changed["graph"]["penman"] = "(f / forged)"
    out.write_text(json.dumps(changed))
    assert main(["verify-penman-export", *arguments, str(out)]) == 2
    assert (
        main(["export-penman", str(a), str(i), "unknown", "--output", str(tmp_path / "missing")])
        == 2
    )
    a.write_text(account.model_copy(update={"export_permission": "denied"}).model_dump_json())
    assert main(["export-penman", *arguments, "--output", str(tmp_path / "denied")]) == 2
    assert not (tmp_path / "denied").exists()


def test_strict_export_refuses_an_embedding_introduced_by_the_decoder():
    original, _ = decode_penman("(w / want-01 :ARG1 (g / go-02))")
    partial = original.model_copy(update={"embedded": ()})
    with pytest.raises(InexpressibleChart) as error:
        encode_penman(partial)
    (difference,) = error.value.differences
    assert difference.field == "embedding"
    assert difference.before is None
    assert difference.after == {"container": "w", "content": "g", "kind": "desire"}


def test_scala_export_witness_round_trips_and_legacy_strict_omission_is_detected():
    from pathlib import Path

    witness = Path(__file__).parents[1] / "evidence/amr-export/result.json"
    actual = json.loads(witness.read_bytes())["actual"]
    chart, _ = decode_penman(actual["penman"])
    result = encode_penman(chart)
    assert result.differences == () and actual["chartIsomorphic"]
    assert sorted(e.kind.value.title() for e in chart.embedded) == actual["embeddings"]
    assert sum(getattr(r.to, "id", None) == "a" for r in chart.relations) == 4
    assert any(
        r.from_id == "c" and r.role.source.value == "location" and r.to.id == "s"
        for r in chart.relations
    )
    assert any(r.role.source == SourceRole.extension("ns", "custom") for r in chart.relations)

    supplied, _ = decode_penman("(h / hit-01 :ARG0 (a / actor) :ARG1 (p / patient))")
    partial = supplied.model_copy(
        update={
            "relations": tuple(
                r.model_copy(update={"role": RoleAssignment(source=r.role.source)})
                for r in supplied.relations
            )
        }
    )
    legacy = actual["strictOmission"]
    assert legacy["strictRefused"] is False and legacy["reasons"] == []
    with pytest.raises(InexpressibleChart):
        encode_penman(partial)
    delta = encode_penman(partial, policy="lossy").differences
    assert (
        sorted(f"ARG{d.after['role']['source']['value']}" for d in delta if d.after)
        == legacy["normalizedAfter"]
    )
    assert all(d.before["role"]["normalized"] is None for d in delta if d.before)


def test_named_operand_converts_only_with_a_reported_role_change():
    chart, _ = decode_penman('(n / name :op1 "Mary")')
    operand = chart.relations[0]
    partial = chart.model_copy(
        update={
            "relations": (
                operand.model_copy(update={"role": RoleAssignment(source=SourceRole.named("op1"))}),
            )
        }
    )
    with pytest.raises(InexpressibleChart):
        encode_penman(partial)
    removed, added = encode_penman(partial, policy="lossy").differences
    assert removed.before["role"]["source"]["tag"] == "named"
    assert added.after["role"]["source"]["tag"] == "operand"


def test_wide_graph_with_lateral_edges_reimports_within_nesting_limit():
    count = 520
    children = [f" :part (n{i} / item :link n{i + 1})" for i in range(count - 1)]
    chart, _ = decode_penman(f"(r / root{''.join(children)} :part (n{count - 1} / item))")
    assert encode_penman(chart).differences == ()


def test_long_concept_id_is_remapped_to_a_readable_variable():
    chart, _ = decode_penman("(x / thing)")
    ident = "a" + "1" * 256
    renamed = chart.model_copy(update={"focus": ident, "concepts": {ident: chart.concepts["x"]}})
    result = encode_penman(renamed)
    assert result.differences == () and result.variables == {ident: "x"}
