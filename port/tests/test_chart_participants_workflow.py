"""The chart participant example retains role outcomes and conditional holder identity."""

import json
import subprocess
import sys
from pathlib import Path

from storymodel.artifacts import publish_json, read_supported_account
from storymodel.attribution import attribution_table, resolve_context_holders
from storymodel.chart_construction import (
    ChartConstruction,
    ChartConstructionPlan,
    SituationSelection,
)
from storymodel.cli import main

PILOT = Path(__file__).resolve().parents[1]


def test_chart_participant_example_replays_cli_and_keeps_attribution_conditional(
    tmp_path: Path,
) -> None:
    destination = tmp_path / "example"
    process = subprocess.run(
        [sys.executable, str(PILOT / "examples/chart_participants.py"), str(destination)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert process.returncode == 0, process.stderr

    args = [
        str(destination / name)
        for name in ("graph.json", "mental-charts.json", "construction-plan.json")
    ]
    assert main(["verify-chart-construction", *args, str(destination / "construction.json")]) == 0
    exported = tmp_path / "account-only.json"
    assert (
        main(["construct-chart-situations", *args, "--account-only", "--output", str(exported)])
        == 0
    )
    assert exported.read_bytes() == (destination / "account.json").read_bytes()
    result = ChartConstruction.model_validate_json((destination / "construction.json").read_bytes())
    account = read_supported_account(destination / "account.json")
    assert result.schema_version == "storymodel.chart-construction/v2"
    assert account == result.account
    assert result.holder_proposals is not None
    rows = {row.selection.concept: row for row in result.rows}
    w, g, s = rows["w"], rows["g"], rows["s"]
    assert w.situation is not None and g.situation is not None and s.situation is not None
    w_state = next(state for state in account.states if state.id == w.situation)
    g_event = next(event for event in account.events if event.id == g.situation)
    s_event = next(event for event in account.events if event.id == s.situation)
    assert len(w_state.participants) == len(g_event.participants) == 1
    assert w_state.participants[0].role == g_event.participants[0].role == "agent"
    assert w_state.participants[0].entity == g_event.participants[0].entity
    assert s_event.participants == ()
    assert any(reading.outcome == "non-entity-target" for reading in w.role_readings or ())
    assert any(reading.outcome == "unnormalized-role" for reading in s.role_readings or ())

    annotations = (destination / "identity-annotations.json").read_text()
    omitted = (destination / "identity-annotations-omitted.json").read_text()
    proposals = (destination / "holder-proposals.json").read_text()
    named = resolve_context_holders(account, annotations, proposals)
    open_result = resolve_context_holders(account, omitted, proposals)
    assert any(holder.status == "named" for holder in named.holders)
    assert any(holder.status == "unattributed" for holder in open_result.holders)
    table = attribution_table(account, annotations, proposals, named, include_enclosing=True)
    desire_row = next(row for row in table if row.situation == g_event.id)
    assert desire_row.holder.status == "named"
    assert json.loads((destination / "attribution-table.json").read_bytes()) == [
        row.model_dump(mode="json") for row in table
    ]


def test_v1_chart_construction_packet_still_replays_through_cli(tmp_path: Path) -> None:
    from test_interview_chart_projection import inputs

    _, _, graph, _, replay, _ = inputs()
    observation = next(
        observation
        for observation in replay.charts.observations
        if "g" in observation.chart.concepts
    )
    plan = ChartConstructionPlan(
        selections=(SituationSelection(observation=observation.id, concept="g", kind="event"),)
    )
    paths = {
        "account": tmp_path / "graph.json",
        "inventory": tmp_path / "charts.json",
        "plan": tmp_path / "plan.json",
        "result": tmp_path / "v1.json",
    }
    publish_json(paths["account"], graph.model_dump(mode="json"))
    publish_json(paths["inventory"], replay.charts.model_dump(mode="json"))
    publish_json(paths["plan"], plan.model_dump(mode="json"))
    args = [str(paths["account"]), str(paths["inventory"]), str(paths["plan"])]
    assert main(["construct-chart-situations", *args, "--output", str(paths["result"])]) == 0
    packet = json.loads(paths["result"].read_bytes())
    assert packet["schema_version"] == "storymodel.chart-construction/v1"
    assert "holder_proposals" not in packet
    assert "role_readings" not in packet["rows"][0]
    assert main(["verify-chart-construction", *args, str(paths["result"])]) == 0
