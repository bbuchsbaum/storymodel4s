"""Independent local references for two abstract propositions in one recall unit."""

import sys
from pathlib import Path

from account_inference import control

from storymodel.artifacts import export_supported_account, publish_json
from storymodel.local_evidence import LocalEvidenceSpec, RecallSelection
from storymodel.local_reference import (
    LocalReferenceSpec,
    PropositionReferenceSpec,
    proposition_reference,
)
from storymodel.model import Span, Support, Unit


def run(output: Path) -> None:
    source = control("source", "AA PP BB\nAA QQ BB")
    recall = control("recall", "AA PP BB\nAA QQ BB")
    document = recall.documents[0]
    utterance = Unit(
        kind="recall",
        support=Support(document=document.id, spans=(Span(start=0, end=len(document.text)),)),
    )
    recall = recall.model_copy(update={"units": (utterance,)})
    local = LocalEvidenceSpec(
        units=(RecallSelection(unit=utterance.id, function="episodic-assertion"),),
        max_candidates=1,
    )
    spec = PropositionReferenceSpec(reference=LocalReferenceSpec(evidence=local))
    result = proposition_reference(source, recall, spec)
    (unit,) = result.units
    for claim, expressed, target in zip(unit.claims, recall.states, source.states, strict=True):
        assert claim.evidence == expressed.evidence
        assert [(n.target, n.score) for n in claim.retrieval.nominations] == [(target.id, 0.0)]
        assert claim.reference.status == "computed"
    output.mkdir(parents=True, exist_ok=False)
    export_supported_account(output / "source.json", source)
    export_supported_account(output / "recall.json", recall)
    publish_json(output / "spec.json", spec.model_dump(mode="json"))
    publish_json(output / "result.json", result.model_dump(mode="json"))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
