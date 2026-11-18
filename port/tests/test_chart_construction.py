"""Check the actual graph a downstream consumer sees after admitting chart readings."""

from pathlib import Path

import pytest
from test_chart_placement import specimen
from test_interview_chart_projection import inputs

from storymodel.accounts import make_account
from storymodel.chart_construction import (
    ChartConstructionPlan,
    SituationSelection,
    construct_chart_situations,
)
from storymodel.chart_evidence import AccountCharts, project_situation_charts
from storymodel.model import Document, Span, Support, Unit
from storymodel.parser_replay import ParserOccurrence, replay_parser
from storymodel.proposition import Polarity
from storymodel.rich_account import situation_table, upgrade_temporal_account
from storymodel.serialization import digest


def plan(obs, *readings):
    return ChartConstructionPlan(
        selections=tuple(
            SituationSelection(observation=obs, concept=n, kind=k) for n, k in readings
        )
    )


@pytest.mark.parametrize("side", ["source", "recall"])
def test_same_recorded_bytes_build_independent_graphs_before_any_situation_exists(side):
    _, _, recall, binding, _, _ = inputs()
    doc = Document.create("recorded", side, recall.documents[0].text)
    units = tuple(
        Unit(
            kind="row" if side == "source" else "recall",
            support=Support(document=doc.id, spans=u.support.spans),
        )
        for u in recall.units
    )
    graph = make_account((doc,), units=units)
    rebound = binding.model_copy(
        update={
            "account_sha256": digest(graph.model_dump(mode="json")),
            "occurrences": {
                k: ParserOccurrence(owner=units[i].id, document=doc.id)
                for k, v in binding.occurrences.items()
                for i, u in enumerate(recall.units)
                if u.id == v.owner
            },
        }
    )
    directory = Path(__file__).resolve().parents[1] / "evidence/parser-replay"
    charts = replay_parser(
        graph,
        rebound,
        (directory / "request.json").read_bytes(),
        (directory / "result.json").read_bytes(),
    ).charts
    obs = next(o for o in charts.observations if o.chart.embedded)
    readings = plan(obs.id, ("w", "state"), ("g", "event"), ("b", "event"))
    result = construct_chart_situations(graph, charts, readings)
    assert (
        construct_chart_situations(
            graph, charts, ChartConstructionPlan(selections=readings.selections[::-1])
        )
        == result
    )
    output = result.account
    assert output.schema_version == "storymodel.account/v5"
    assert output.export_permission == "denied" and output.units == units
    assert [r.side for r in situation_table(output)] == [side, side]
    root, desire = output.contexts
    assert (root.kind, desire.kind, desire.parent) == ("narrated", "desire", root.id)
    assert desire.evidence[0].spans == (Span(start=8, end=13),)
    (go,) = output.events
    (want,) = output.states
    assert (go.context, go.predicate, go.evidence[0].spans) == (
        desire.id,
        "go",
        (Span(start=17, end=19),),
    )
    assert (want.context, want.predicate, want.polarity) == (root.id, "want", "positive")
    boy, go_receipt, want_receipt = result.rows
    assert boy.refusal == "unsupported-concept-kind" and boy.situation is None
    assert (go_receipt.situation, go_receipt.contexts) == (go.id, (desire.id,))
    assert go_receipt.placement.result.steps[0].holders.nodes == ("b",)
    assert want_receipt.situation == want.id and not output.entities
    assert {charts.account_sha256, result.inventory_sha256, result.plan_sha256} <= set(
        output.recipe.input_sha256
    )
    with pytest.raises(ValueError, match="different account revision"):
        construct_chart_situations(output, charts, readings)
    projected = project_situation_charts(output)
    projected_reading = plan(
        projected.observations[0].id, (projected.observations[0].chart.focus, "event")
    )
    with pytest.raises(ValueError, match="source row or recall unit"):
        construct_chart_situations(output, projected, projected_reading)
    reobserved = charts.model_copy(
        update={"account_sha256": digest(output.model_dump(mode="json"))}
    )
    again = construct_chart_situations(output, reobserved, readings)
    assert all(row.refusal == "unit-already-modeled" for row in again.rows)
    assert again.account == output


def signed(text, edges, polarities, **kwargs):
    graph, charts, _ = specimen(text, edges, **kwargs)
    (obs,) = charts.observations
    chart = obs.chart.model_copy(
        update={"polarity": {k: Polarity(v) for k, v in polarities.items()}}
    )
    obs = type(obs)(**{**obs.model_dump(exclude={"id", "chart"}), "chart": chart})
    return graph, AccountCharts(account_sha256=charts.account_sha256, observations=(obs,)), obs.id


@pytest.mark.parametrize("polarity", ["negative", "unknown"])
def test_denied_or_unknown_desire_does_not_admit_its_content_or_leave_a_frame(polarity):
    graph, charts, obs = signed("A B", [("A", "desire", "B")], {"A": polarity, "B": "positive"})
    only_go = construct_chart_situations(graph, charts, plan(obs, ("B", "event")))
    assert only_go.rows[0].refusal == "unaffirmed-embedding"
    assert only_go.account == graph
    result = construct_chart_situations(graph, charts, plan(obs, ("A", "state"), ("B", "state")))
    assert result.account.states[0].polarity == polarity
    assert len(result.account.contexts) == 1 and not result.account.events
    assert (
        construct_chart_situations(graph, charts, plan(obs, ("A", "event"))).rows[0].refusal
        == "unrepresentable-event-polarity"
    )


def test_reported_and_believed_contexts_reach_the_graph_in_order_and_preserve_newer_schema():
    graph, charts, obs = signed(
        "😀 A “B C”",
        [("A", "speech", "B"), ("B", "belief", "C")],
        {"A": "positive", "B": "positive", "C": "positive"},
    )
    from storymodel.rich_account import upgrade_account

    graph = upgrade_temporal_account(upgrade_account(graph))
    charts = charts.model_copy(update={"account_sha256": digest(graph.model_dump(mode="json"))})
    output = construct_chart_situations(graph, charts, plan(obs, ("C", "event")))
    root, speech, belief = output.account.contexts
    assert output.account.schema_version == "storymodel.account/v7"
    assert [(c.kind, c.parent) for c in (speech, belief)] == [
        ("reported", root.id),
        ("believed", speech.id),
    ]
    assert speech.evidence[0].spans == (Span(start=5, end=10),)
    assert belief.evidence[0].spans == (Span(start=6, end=7),)
    assert output.account.events[0].context == belief.id
    assert output.rows[0].placement.result.steps[0].anchors[0].spans == (Span(start=3, end=4),)


def test_unplaced_content_creates_no_graph_claim_or_upgrade():
    graph, charts, obs = signed("A B", [("A", "desire", "B")], {"A": "positive"}, omit=("B",))
    result = construct_chart_situations(graph, charts, plan(obs, ("B", "state")))
    assert result.account == graph and result.rows[0].refusal == "missing-alignment"
    with pytest.raises(ValueError, match="one interpretation"):
        plan(obs, ("A", "state"), ("A", "event"))


def test_distinct_embedding_predicates_sharing_one_marker_do_not_fuse_their_contexts():
    graph, charts, obs = signed(
        "A B C X Y",
        [("A", "desire", "B"), ("C", "desire", "Y")],
        {k: "positive" for k in "ABCY"},
        omit=("A", "C"),
        extra=((("A", "C"), 0, 1),),
    )
    with pytest.raises(ValueError, match="indistinguishable contexts"):
        construct_chart_situations(graph, charts, plan(obs, ("B", "event"), ("Y", "event")))


def test_quoted_siblings_share_one_reported_frame_without_an_invented_speaker():
    graph, charts, obs = signed("“A B”", [], {"A": "positive", "B": "positive"})
    output = construct_chart_situations(graph, charts, plan(obs, ("A", "event"), ("B", "event")))
    _, reported = output.account.contexts
    assert reported.kind == "reported" and reported.evidence[0].spans == (Span(start=0, end=5),)
    assert [e.context for e in output.account.events] == [reported.id, reported.id]
    assert all(r.placement.result.steps[0].holder_status == "unassessed" for r in output.rows)
