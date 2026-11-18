"""Replay the Scala parser witness onto an interview and project its mental embedding offline."""

import hashlib
import json
import sys
from pathlib import Path

from storymodel.artifacts import export_supported_account, publish_json
from storymodel.interview import prepare_interview
from storymodel.interview_projection import InterviewProjection, project_interview_details
from storymodel.interview_protocol import InterviewProtocol, InterviewTurn
from storymodel.model import Span
from storymodel.parser_replay import ParserBinding, ParserOccurrence, ParserReplay, replay_parser
from storymodel.rich_account import RichAccount, upgrade_account
from storymodel.serialization import digest


def build(
    fixture: Path,
) -> tuple[InterviewProtocol, bytes, RichAccount, ParserBinding, ParserReplay, InterviewProjection]:
    request = (fixture / "request.json").read_bytes()
    response = (fixture / "result.json").read_bytes()
    items = json.loads(request)["items"]
    raw = " ".join(item["text"] for item in items).encode("utf-8")
    protocol = InterviewProtocol(
        key="parser-replay-interview",
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        speakers={"P": "participant"},
        turns=tuple(
            InterviewTurn(
                id=item["id"],
                speaker="P",
                spans=(Span(start=item["sentenceStart"], end=item["sentenceEnd"]),),
            )
            for item in items
        ),
        export_permission="allowed",
    )
    prepared = prepare_interview(protocol, raw, "P")
    graph = upgrade_account(prepared.account)
    binding = ParserBinding(
        account_sha256=digest(graph.model_dump(mode="json")),
        request_sha256=hashlib.sha256(request).hexdigest(),
        response_sha256=hashlib.sha256(response).hexdigest(),
        origin="scala-parser-replay-witness",
        occurrences={
            item["id"]: ParserOccurrence(owner=unit.unit, document=graph.documents[0].id)
            for item, unit in zip(items, prepared.units, strict=True)
        },
    )
    replay = replay_parser(graph, binding, request, response)
    projection = project_interview_details(protocol, raw, "P", graph, mental_charts=replay.charts)
    return protocol, raw, graph, binding, replay, projection


def run(output: Path, fixture: Path) -> None:
    protocol, raw, graph, binding, replay, projection = build(fixture)
    assert len(projection.account.details) == 1
    detail = projection.account.details[0]
    assert detail.kind == "mental"
    assert projection.structure.readings[detail.id].kind == "mental"
    output.mkdir(parents=True, exist_ok=False)
    (output / "transcript.txt").write_bytes(raw)
    export_supported_account(output / "graph.json", graph)
    for name, artifact in (
        ("protocol", protocol),
        ("binding", binding),
        ("replay", replay),
        ("mental-charts", replay.charts),
        ("projection", projection),
    ):
        publish_json(output / f"{name}.json", artifact.model_dump(mode="json"))


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    run(Path(sys.argv[1]), root / "evidence" / "parser-replay")
