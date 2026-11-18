"""Profile supplied structure over the synthetic interview workflow's participant details."""

import sys
from pathlib import Path

from storymodel.artifacts import publish_json
from storymodel.detail_admission import admit_details, detail_request_digest, prepare_details
from storymodel.interview import prepare_interview
from storymodel.interview_protocol import InterviewProtocol
from storymodel.interview_scores import AddressWeight, Assessment
from storymodel.interview_scoring import InterviewAssessments
from storymodel.interview_structure import (
    RelationFact,
    SituationFact,
    StructuralReadings,
    profile_interview_structure,
)
from storymodel.model import Event, Relation, text_support
from storymodel.rich_account import RichAccount, upgrade_account, validate_rich_account
from storymodel.serialization import canonical


def _admit_details(protocol: InterviewProtocol, raw: bytes) -> RichAccount:
    prepared = prepare_interview(protocol, raw, "P")
    request = prepare_details(
        upgrade_account(prepared.account), tuple(row.unit for row in prepared.units)
    )
    document = prepared.account.documents[0]
    proposal_units = []
    kinds = (("temporal", "spatial"), ("relation", "event"))
    for unit, pair in zip(prepared.account.units, kinds, strict=True):
        start = text_support(unit.support).spans[0].start
        proposal_units.append(
            {
                "unit": unit.id,
                "status": "completed",
                "reason": "synthetic structural reading",
                "details": [
                    {
                        "key": f"{unit.id}-{offset}",
                        "kind": kind,
                        "address": "unresolved",
                        "discourse": "content",
                        "quotes": [
                            {
                                "span": {"start": start + offset, "end": start + offset + 2},
                                "text": document.text[start + offset : start + offset + 2],
                            }
                        ],
                    }
                    for offset, kind in ((0, pair[0]), (3, pair[1]))
                ],
            }
        )
    proposal = {
        "schema_version": "storymodel.detail-proposal/v1",
        "request_sha256": detail_request_digest(request),
        "units": proposal_units,
    }
    admitted = admit_details(request, canonical(proposal))
    assert all(receipt.status == "admitted" for receipt in admitted.receipts), admitted.receipts
    return admitted.account


def _account_with_structure(account: RichAccount) -> RichAccount:
    first, place, relation_detail, isolated = account.details
    root = next(
        context
        for context in account.contexts
        if context.side == "recall" and context.kind == "narrated"
    )
    first_event = Event(
        side="recall",
        context=root.id,
        predicate="abstract-first",
        evidence=(first.support, place.support),
    )
    second_event = Event(
        side="recall",
        context=root.id,
        predicate="abstract-second",
        evidence=(relation_detail.support,),
    )
    isolated_event = Event(
        side="recall",
        context=root.id,
        predicate="abstract-isolated",
        evidence=(isolated.support,),
    )
    relation = Relation(
        kind="before",
        source=first_event.id,
        target=second_event.id,
        context=root.id,
        evidence=(relation_detail.support,),
    )
    details = (
        first.model_copy(update={"event": first_event.id}),
        place.model_copy(update={"event": first_event.id}),
        relation_detail.model_copy(update={"event": second_event.id}),
        isolated.model_copy(update={"event": isolated_event.id}),
    )
    return validate_rich_account(
        RichAccount(
            schema_version=account.schema_version,
            documents=account.documents,
            units=account.units,
            contexts=account.contexts,
            entities=account.entities,
            events=(first_event, second_event, isolated_event),
            relations=(relation,),
            details=details,
            inventories=account.inventories,
            bindings=account.bindings,
            recipe=account.recipe,
            export_permission=account.export_permission,
        )
    )


def _assessments(
    protocol: InterviewProtocol, raw: bytes, account: RichAccount
) -> InterviewAssessments:
    prepared = prepare_interview(protocol, raw, "P")
    assessments = tuple(
        Assessment(
            detail=detail.id,
            count_mass=1,
            addresses=(AddressWeight(kind="episode", ref="target", weight=1),),
            facets={"event": 1},
        )
        for detail in account.details
    )
    return InterviewAssessments.bind(
        prepared,
        account,
        origin="synthetic structural assessment/v1",
        episodes={"target": "target-specific"},
        assessments=assessments,
    )


def main(interview_dir: Path, output: Path) -> None:
    raw = (interview_dir / "transcript.txt").read_bytes()
    protocol = InterviewProtocol.model_validate_json((interview_dir / "protocol.json").read_bytes())
    account = _account_with_structure(_admit_details(protocol, raw))
    first, place, relation_detail, isolated = account.details
    first_event, second_event, isolated_event = account.events
    relation = account.relations[0]
    readings = StructuralReadings.bind(
        account,
        origin="synthetic structural reading/v1",
        readings={
            first.id: SituationFact(kind="time-anchor", situation=first_event.id),
            place.id: SituationFact(kind="place-anchor", situation=first_event.id),
            relation_detail.id: RelationFact(kind="relation", claim=relation.id),
            isolated.id: SituationFact(kind="situation", situation=isolated_event.id),
        },
    )
    assessments = _assessments(protocol, raw, account)
    profile = profile_interview_structure(protocol, raw, "P", account, assessments, readings)
    assert profile.spatiotemporal_anchoring == 1
    assert profile.relational_integration == 2 / 3
    assert profile.fragmentation == 1 / 3
    output.mkdir(parents=True, exist_ok=False)
    for name, artifact in (
        ("account", account),
        ("assessments", assessments),
        ("readings", readings),
        ("profile", profile),
    ):
        publish_json(output / f"{name}.json", artifact.model_dump(mode="json"))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
