"""Offline role-exchange control built from chart evidence rather than handwritten graph roles."""

import sys
from pathlib import Path
from typing import Literal

from storymodel.accounts import make_account
from storymodel.artifacts import export_supported_account, publish_json
from storymodel.chart_construction import (
    ChartConstructionPlan,
    SituationSelection,
    construct_chart_situations,
)
from storymodel.chart_evidence import AccountCharts, ChartAlignment, ChartObservation
from storymodel.local_evidence import (
    LocalEvidenceSpec,
    RecallSelection,
    infer_accounts,
    verify_account_inference,
)
from storymodel.model import Document, Span, Support, Unit
from storymodel.proposition import (
    Concept,
    ConceptKind,
    NodeTarget,
    ParticipantRole,
    PropositionChart,
    PropositionRelation,
    RoleAssignment,
    SourceRole,
)
from storymodel.serialization import digest
from storymodel.source_transitions import SourceProjectionPolicy


def _construct(
    output: Path, side: Literal["source", "recall"], key: str, roles: tuple[tuple[str, str], ...]
):
    text = "AA PP BB"
    document = Document.create(key, side, text)
    support = Support(document=document.id, spans=(Span(start=0, end=len(text)),))
    unit = Unit(kind="row" if side == "source" else "recall", support=support)
    account = make_account((document,), units=(unit,), export_permission="allowed")
    chart = PropositionChart(
        focus="p",
        concepts={
            "a": Concept(lemma="AA", kind=ConceptKind.ENTITY),
            "p": Concept(lemma="PP", kind=ConceptKind.PREDICATE),
            "b": Concept(lemma="BB", kind=ConceptKind.ENTITY),
        },
        relations=tuple(
            PropositionRelation(
                from_id="p",
                to=NodeTarget(id=node),
                role=RoleAssignment(
                    source=SourceRole.named(role), normalized=ParticipantRole(role)
                ),
            )
            for node, role in roles
        ),
    )
    observation = ChartObservation(
        owner=unit.id,
        support=(support,),
        chart=chart,
        alignments=(
            ChartAlignment(
                target=("a",), support=Support(document=document.id, spans=(Span(start=0, end=2),))
            ),
            ChartAlignment(
                target=("p",), support=Support(document=document.id, spans=(Span(start=3, end=5),))
            ),
            ChartAlignment(
                target=("b",), support=Support(document=document.id, spans=(Span(start=6, end=8),))
            ),
        ),
        producer="abstract role-exchange control",
        receipt_sha256=digest(chart.model_dump(mode="json")),
    )
    inventory = AccountCharts(
        account_sha256=digest(account.model_dump(mode="json")), observations=(observation,)
    )
    plan = ChartConstructionPlan(
        selections=(SituationSelection(observation=observation.id, concept="p", kind="state"),),
        participants="aligned-mentions/v1",
    )
    result = construct_chart_situations(account, inventory, plan)
    export_supported_account(output / f"{key}-base.json", account)
    export_supported_account(output / f"{key}.json", result.account)
    for suffix, artifact in (("charts", inventory), ("plan", plan), ("construction", result)):
        publish_json(output / f"{key}-{suffix}.json", artifact.model_dump(mode="json"))
    return result


def run(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=False)
    original = (("a", "agent"), ("b", "patient"))
    source = _construct(output, "source", "source", original)
    (row,) = source.rows
    if row.situation is None:
        raise ValueError("source control lacks its selected situation")
    projection = SourceProjectionPolicy(memberships={row.situation: row.placement.owner})
    for name, roles in (
        ("faithful", original),
        ("swapped", (("a", "patient"), ("b", "agent"))),
        ("missing", (("a", "agent"),)),
    ):
        recall = _construct(output, "recall", name, roles)
        spec = LocalEvidenceSpec(
            schema_version="storymodel.local-evidence-spec/v4",
            units=(
                RecallSelection(unit=recall.account.units[0].id, function="episodic-assertion"),
            ),
            projection=projection,
        )
        result = infer_accounts(source.account, recall.account, spec)
        verify_account_inference(source.account, recall.account, spec, result)
        publish_json(output / f"{name}-spec.json", spec.model_dump(mode="json"))
        publish_json(output / f"{name}-inference.json", result.model_dump(mode="json"))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
