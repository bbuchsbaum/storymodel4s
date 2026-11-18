"""Score the existing synthetic account-inference example with evidence-backed charts."""

import sys
from pathlib import Path

from account_inference import control

from storymodel.artifacts import export_supported_account, publish_json
from storymodel.chart_evidence import ChartEvidence, project_situation_charts
from storymodel.local_evidence import LocalEvidenceSpec, RecallSelection, infer_accounts
from storymodel.local_reference import LocalReferenceSpec, local_reference
from storymodel.source_transitions import SourceProjectionPolicy


def run(output: Path) -> None:
    source = control("source", "AA PP BB\nAA QQ BB")
    recall = control("recall", "AA PP BB\nBB PP AA\nAA PP BB")
    spec = LocalEvidenceSpec(
        schema_version="storymodel.local-evidence-spec/v2",
        units=tuple(
            RecallSelection(unit=u.id, function="episodic-assertion") for u in recall.units
        ),
        projection=SourceProjectionPolicy(
            memberships={s.id: u.id for s, u in zip(source.states, source.units, strict=True)}
        ),
        charts=ChartEvidence(
            source=project_situation_charts(source), recall=project_situation_charts(recall)
        ),
    )
    inference = infer_accounts(source, recall, spec)
    reference_spec = LocalReferenceSpec(evidence=spec, level=0)
    reference = local_reference(source, recall, reference_spec)
    assert spec.charts is not None
    reversed_cell = next(
        c
        for c in inference.evidence.cells
        if c.unit == recall.units[1].id and c.target == source.states[0].id
    )
    assert reversed_cell.chart is not None
    compared = reversed_cell.chart.compared[0]
    assert "role-reversal" in compared.excluded_by
    assert reversed_cell.chart.recall_observation is not None
    pair = (
        spec.charts.source.lookup(source, compared.observation),
        spec.charts.recall.lookup(recall, reversed_cell.chart.recall_observation),
    )
    output.mkdir(parents=True, exist_ok=False)
    export_supported_account(output / "source.json", source)
    export_supported_account(output / "recall.json", recall)
    publish_json(
        output / "role-evidence.json",
        [
            {
                "observation": obs.id,
                "owner": obs.owner,
                "roles": [
                    {
                        "relation": edge.model_dump(mode="json"),
                        "support": [s.model_dump(mode="json") for s in obs.supports_for(edge)],
                    }
                    for edge in obs.chart.relations
                ],
            }
            for obs in pair
        ],
    )
    for name, artifact in (
        ("spec", spec),
        ("evidence", inference.evidence),
        ("inference", inference),
        ("reference-spec", reference_spec),
        ("reference", reference),
    ):
        publish_json(output / f"{name}.json", artifact.model_dump(mode="json"))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
