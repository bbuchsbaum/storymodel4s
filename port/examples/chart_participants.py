"""Construct chart roles from pinned parser evidence, then resolve a supplied holder mention."""

import sys
from pathlib import Path

from interview_chart_projection import build

from storymodel.artifacts import export_supported_account, publish_json
from storymodel.attribution import attribution_table, resolve_context_holders
from storymodel.chart_construction import (
    ChartConstructionPlan,
    SituationSelection,
    construct_chart_situations,
)
from storymodel.serialization import canonical, digest


def _annotations(account, *, include_boy: bool) -> str:
    mentions = []
    if include_boy:
        (boy,) = [entity for entity in account.entities if entity.label == "boy"]
        (support,) = boy.evidence
        (span,) = support.spans
        document = next(
            document for document in account.documents if document.id == support.document
        )
        mentions.append(
            {
                "mention": boy.id,
                "status": "provided",
                "form": "nominal",
                "entity_type": {"kind": "person"},
                "quote": {"span": span.model_dump(mode="json"), "text": span.slice(document.text)},
            }
        )
    return canonical(
        {
            "schema_version": "storymodel.identity-annotations/v1",
            "account_sha256": digest(account.model_dump(mode="json")),
            "origin": "synthetic explicit mention annotation for the pinned parser fixture",
            "mentions": mentions,
        }
    )


def run(destination: Path, fixture: Path) -> None:
    _, _, graph, _, replay, _ = build(fixture)
    primary = next(
        observation
        for observation in replay.charts.observations
        if "w" in observation.chart.concepts
    )
    sleep = next(
        observation
        for observation in replay.charts.observations
        if "s" in observation.chart.concepts
    )
    plan = ChartConstructionPlan(
        selections=(
            SituationSelection(observation=primary.id, concept="w", kind="state"),
            SituationSelection(observation=primary.id, concept="g", kind="event"),
            SituationSelection(observation=sleep.id, concept="s", kind="event"),
        ),
        participants="aligned-mentions/v1",
    )
    destination.mkdir(parents=True, exist_ok=False)
    export_supported_account(destination / "graph.json", graph)
    publish_json(destination / "mental-charts.json", replay.charts.model_dump(mode="json"))
    publish_json(destination / "construction-plan.json", plan.model_dump(mode="json"))
    result = construct_chart_situations(graph, replay.charts, plan)
    publish_json(destination / "construction.json", result.model_dump(mode="json"))
    export_supported_account(destination / "account.json", result.account)
    assert result.holder_proposals is not None
    (boy,) = [entity for entity in result.account.entities if entity.label == "boy"]
    rows = {row.selection.concept: row for row in result.rows}
    assert {
        (reading.outcome, reading.mention)
        for reading in rows["w"].role_readings or ()
        if getattr(reading.relation.to, "id", None) == "b"
    } == {("bound", boy.id)}
    assert {
        (reading.outcome, reading.mention)
        for reading in rows["g"].role_readings or ()
        if getattr(reading.relation.to, "id", None) == "b"
    } == {("bound", boy.id)}
    assert any(reading.outcome == "non-entity-target" for reading in rows["w"].role_readings or ())
    assert any(reading.outcome == "unnormalized-role" for reading in rows["s"].role_readings or ())

    proposals = canonical(result.holder_proposals.model_dump(mode="json"))
    named_annotations = _annotations(result.account, include_boy=True)
    open_annotations = _annotations(result.account, include_boy=False)
    named = resolve_context_holders(result.account, named_annotations, proposals)
    open_result = resolve_context_holders(result.account, open_annotations, proposals)
    assert any(holder.status == "named" for holder in named.holders)
    assert any(holder.status == "unattributed" for holder in open_result.holders)
    table = attribution_table(
        result.account, named_annotations, proposals, named, include_enclosing=True
    )
    publish_json(
        destination / "holder-proposals.json", result.holder_proposals.model_dump(mode="json")
    )
    (destination / "identity-annotations.json").write_text(named_annotations, encoding="utf-8")
    (destination / "identity-annotations-omitted.json").write_text(
        open_annotations, encoding="utf-8"
    )
    publish_json(destination / "holder-attribution.json", named.model_dump(mode="json"))
    publish_json(destination / "holder-attribution-open.json", open_result.model_dump(mode="json"))
    publish_json(
        destination / "attribution-table.json", [row.model_dump(mode="json") for row in table]
    )
    print(
        "Constructed participants from aligned mentions. Holder naming depends on "
        "the saved annotation."
    )


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    run(Path(sys.argv[1]), root / "evidence" / "parser-replay")
