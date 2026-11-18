"""Build the minimal rich recall graph consumed by interview-detail projection.

The first synthetic response has one checked event with explicit agent, place, and time
evidence.  The second response is deliberately inventoried as empty.  This is an input
fixture only: projection, scoring, and profile artifacts remain downstream operations.
"""

import sys
from pathlib import Path

from storymodel.artifacts import export_supported_account
from storymodel.interview import prepare_interview
from storymodel.interview_protocol import InterviewProtocol
from storymodel.model import Entity, Event, Participation, Span, Support
from storymodel.rich_account import (
    Circumstance,
    RichAccount,
    upgrade_account,
    validate_rich_account,
)


def _support(document: str, start: int, end: int) -> Support:
    return Support(document=document, spans=(Span(start=start, end=end),))


def _structured_account(protocol: InterviewProtocol, raw: bytes) -> RichAccount:
    prepared = prepare_interview(protocol, raw, "P")
    account = upgrade_account(prepared.account)
    document = account.documents[0]
    response = _support(document.id, 4, 12)
    time = _support(document.id, 4, 6)
    agent = _support(document.id, 7, 9)
    place = _support(document.id, 10, 12)
    root = next(context for context in account.contexts if context.side == "recall")
    participant = Entity.create(document.id, "participant", (agent,))
    location = Entity.create(document.id, "place", (place,))
    event = Event(
        side="recall",
        context=root.id,
        predicate="abstract-event",
        participants=(
            Participation(entity=participant.id, role="agent", evidence=(agent,)),
            Participation(entity=location.id, role="location", evidence=(place,)),
        ),
        evidence=(response,),
    )
    checked = validate_rich_account(
        RichAccount(
            schema_version=account.schema_version,
            documents=account.documents,
            units=account.units,
            contexts=account.contexts,
            entities=(participant, location),
            events=(event,),
            states=account.states,
            relations=account.relations,
            details=account.details,
            circumstances=(
                Circumstance(situation=event.id, kind="time", label="then", evidence=(time,)),
            ),
            inventories=account.inventories,
            bindings=account.bindings,
            recipe=account.recipe,
            export_permission=account.export_permission,
        )
    )
    return checked


def main(interview_dir: Path, output: Path) -> None:
    raw = (interview_dir / "transcript.txt").read_bytes()
    protocol = InterviewProtocol.model_validate_json((interview_dir / "protocol.json").read_bytes())
    account = _structured_account(protocol, raw)
    assert account.export_permission == "allowed"
    export_supported_account(output, account)


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
