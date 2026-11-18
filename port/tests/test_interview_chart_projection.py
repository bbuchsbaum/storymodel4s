"""End-to-end projection of the offline parser witness's grounded mental embedding."""

import json
from collections.abc import Callable
from pathlib import Path
from runpy import run_path
from typing import cast

import pytest

from storymodel.artifacts import export_supported_account, publish_json
from storymodel.cli import main
from storymodel.interview import prepare_interview
from storymodel.interview_induction import EpisodeReadings, UnitReading
from storymodel.interview_projection import InterviewProjection, project_interview_details
from storymodel.interview_protocol import InterviewProtocol
from storymodel.interview_routing import route_interview_details
from storymodel.interview_structure import MentalFact, profile_interview_structure
from storymodel.parser_replay import ParserBinding, ParserReplay
from storymodel.proposition import EmbeddingKind
from storymodel.rich_account import RichAccount

type ChartInputs = tuple[
    InterviewProtocol, bytes, RichAccount, ParserBinding, ParserReplay, InterviewProjection
]

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "evidence" / "parser-replay"
BUILD = cast(
    Callable[[Path], ChartInputs],
    run_path(str(ROOT / "examples" / "interview_chart_projection.py"))["build"],
)


def inputs() -> ChartInputs:
    return BUILD(FIXTURE)


def readings(protocol: InterviewProtocol, raw: bytes) -> EpisodeReadings:
    prepared = prepare_interview(protocol, raw, "P")
    return EpisodeReadings.bind(
        prepared,
        origin="synthetic parser chart routing",
        cue="want",
        units={
            unit.unit: UnitReading(function="episodic-assertion", lemmas=("want",))
            for unit in prepared.units
        },
        export_permission="allowed",
    )


def test_parser_replay_desire_projects_to_one_mental_detail_and_profile() -> None:
    protocol, raw, graph, _, replay, projection = inputs()
    assert len(replay.charts.observations) == 2
    (detail,) = projection.account.details
    assert detail.kind == "mental"
    assert [(s.start, s.end) for s in detail.support.spans] == [(4, 7), (8, 13), (17, 19)]
    assert projection.weights.details[detail.id].facets == {"thought-emotion": 1}
    assert projection.structure.readings[detail.id] == MentalFact(state="desire")
    wanted = next(
        (observation, embedding)
        for observation in replay.charts.observations
        for embedding in observation.chart.embedded
        if embedding.kind == EmbeddingKind.DESIRE
    )
    observation, embedding = wanted
    (receipt,) = projection.facts
    assert receipt.source == (
        "chart-embedding",
        observation.id,
        embedding.container,
        embedding.kind.value,
        embedding.content,
    )
    assert receipt.chart_holder == "b" and receipt.detail == detail.id
    assert projection.account.documents == graph.documents
    assert projection.account.units == graph.units
    assert projection.account.contexts == graph.contexts
    assert projection.account.events == graph.events == ()
    episode_readings = readings(protocol, raw)
    (branch,) = route_interview_details(
        protocol, raw, "P", projection.account, episode_readings, projection.weights
    ).hypotheses
    assert branch.scores.pooled.coverage.observed == 1
    assert branch.scores.pooled.expected["internal-thought-emotion"].point == pytest.approx(0.85)
    profile = profile_interview_structure(
        protocol, raw, "P", projection.account, branch.assessments, projection.structure
    )
    assert profile.mental["desire"].count == 1
    assert profile.mental["desire"].units == (detail.unit,)


def test_cli_replays_exact_full_mental_projection(tmp_path: Path) -> None:
    protocol, raw, graph, _, replay, projection = inputs()
    paths = {
        "protocol": tmp_path / "protocol.json",
        "transcript": tmp_path / "transcript.txt",
        "graph": tmp_path / "graph.json",
        "charts": tmp_path / "mental-charts.json",
        "result": tmp_path / "projection.json",
    }
    publish_json(paths["protocol"], protocol.model_dump(mode="json"))
    paths["transcript"].write_bytes(raw)
    export_supported_account(paths["graph"], graph)
    publish_json(paths["charts"], replay.charts.model_dump(mode="json"))
    args = [
        str(paths["protocol"]),
        str(paths["transcript"]),
        "P",
        str(paths["graph"]),
        "--mental-charts",
        str(paths["charts"]),
    ]
    assert main(["project-interview-details", *args, "--output", str(paths["result"])]) == 0
    assert main(["verify-interview-projection", *args, str(paths["result"])]) == 0
    assert json.loads(paths["result"].read_bytes()) == projection.model_dump(mode="json")
    payload = json.loads(paths["result"].read_bytes())
    payload["charts_sha256"] = "0" * 64
    paths["result"].write_text(json.dumps(payload))
    assert main(["verify-interview-projection", *args, str(paths["result"])]) == 2


def test_foreign_or_incompatible_chart_projection_inputs_are_refused() -> None:
    protocol, raw, graph, _, replay, _ = inputs()
    foreign = replay.charts.model_copy(update={"account_sha256": "0" * 64})
    with pytest.raises(ValueError, match="different account revision"):
        project_interview_details(protocol, raw, "P", graph, mental_charts=foreign)
    with pytest.raises(ValueError, match="separate counting method"):
        project_interview_details(
            protocol,
            raw,
            "P",
            graph,
            mental_charts=replay.charts,
            unit_readings=readings(protocol, raw),
        )
    with pytest.raises(ValueError, match="separate counting method"):
        project_interview_details(
            protocol, raw, "P", graph, mental_charts=replay.charts, experience_predicates=True
        )
