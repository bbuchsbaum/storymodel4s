import json
from pathlib import Path

from test_interview_chart_projection import inputs

from storymodel.artifacts import export_supported_account, publish_json
from storymodel.chart_construction import (
    ChartConstructionPlan,
    SituationSelection,
    construct_chart_situations,
)
from storymodel.cli import main


def test_construct_chart_situations_replays_full_packet_and_exports_account(tmp_path: Path) -> None:
    _, _, graph, _, replay, _ = inputs()
    observation = next(o for o in replay.charts.observations if o.chart.embedded)
    plan = ChartConstructionPlan(
        selections=(
            SituationSelection(observation=observation.id, concept="g", kind="event"),
            SituationSelection(observation=observation.id, concept="b", kind="event"),
        )
    )
    expected = construct_chart_situations(graph, replay.charts, plan)
    placed = next(row for row in expected.rows if row.selection.concept == "g")
    refused = next(row for row in expected.rows if row.selection.concept == "b")
    assert placed.situation is not None
    assert placed.contexts
    assert refused.refusal == "unsupported-concept-kind"
    assert expected.account.events

    paths = {
        "account": tmp_path / "graph.json",
        "inventory": tmp_path / "charts.json",
        "plan": tmp_path / "plan.json",
        "result": tmp_path / "construction.json",
        "account_only": tmp_path / "account-only.json",
    }
    export_supported_account(paths["account"], graph)
    publish_json(paths["inventory"], replay.charts.model_dump(mode="json"))
    publish_json(paths["plan"], plan.model_dump(mode="json"))
    args = [str(paths["account"]), str(paths["inventory"]), str(paths["plan"])]

    assert main(["construct-chart-situations", *args, "--output", str(paths["result"])]) == 0
    assert json.loads(paths["result"].read_bytes()) == expected.model_dump(mode="json")
    assert main(["verify-chart-construction", *args, str(paths["result"])]) == 0
    assert (
        main(
            [
                "construct-chart-situations",
                *args,
                "--account-only",
                "--output",
                str(paths["account_only"]),
            ]
        )
        == 0
    )
    assert json.loads(paths["account_only"].read_bytes()) == expected.account.model_dump(
        mode="json"
    )

    changed = expected.model_dump(mode="json")
    changed["rows"][0]["refusal"] = "changed"
    paths["result"].write_text(json.dumps(changed))
    assert main(["verify-chart-construction", *args, str(paths["result"])]) == 2


def test_construct_chart_situations_refuses_export_when_producer_denies(tmp_path: Path) -> None:
    _, _, graph, _, replay, _ = inputs()
    observation = next(o for o in replay.charts.observations if o.chart.embedded)
    plan = ChartConstructionPlan(
        selections=(SituationSelection(observation=observation.id, concept="g", kind="event"),)
    )
    denied = graph.model_copy(update={"export_permission": "denied"})
    paths = {
        "account": tmp_path / "denied.json",
        "inventory": tmp_path / "charts.json",
        "plan": tmp_path / "plan.json",
        "output": tmp_path / "output.json",
    }
    paths["account"].write_text(denied.model_dump_json())
    publish_json(paths["inventory"], replay.charts.model_dump(mode="json"))
    publish_json(paths["plan"], plan.model_dump(mode="json"))

    assert (
        main(
            [
                "construct-chart-situations",
                str(paths["account"]),
                str(paths["inventory"]),
                str(paths["plan"]),
                "--output",
                str(paths["output"]),
            ]
        )
        == 2
    )
    assert not paths["output"].exists()
