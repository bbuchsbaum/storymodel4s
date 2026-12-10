"""V10 event qualifiers preserve old events and make supplied distinctions inspectable."""

import pytest
from test_rich_account import fixture

from storymodel.model import Event, EventQualifiers
from storymodel.rich_account import (
    account_schema,
    pair_rich_accounts,
    situation_table,
    validate_rich_account,
)
from storymodel.serialization import digest


def qualified_event() -> Event:
    """Reuse checked links while changing only the event's declared qualifications."""
    original = fixture().events[0]
    return Event(
        side=original.side,
        context=original.context,
        predicate=original.predicate,
        participants=original.participants,
        evidence=original.evidence,
        qualifiers=EventQualifiers(polarity="negative", modality="possible", aspect="perfective"),
    )


def test_absent_qualifiers_keep_historical_event_content_and_wire_shape():
    original = fixture().events[0]
    rebuilt = Event(
        side=original.side,
        context=original.context,
        predicate=original.predicate,
        participants=original.participants,
        evidence=original.evidence,
    )
    assert rebuilt.id == original.id
    assert "qualifiers" not in rebuilt.model_dump(mode="json")


def test_qualifiers_require_v10_and_round_trip_there():
    account = fixture().model_copy(update={"events": (qualified_event(),), "relations": ()})
    for version in range(4, 10):
        with pytest.raises(ValueError, match="event qualifiers require account v10"):
            validate_rich_account(
                account.model_copy(update={"schema_version": f"storymodel.account/v{version}"})
            )
    accepted = validate_rich_account(
        account.model_copy(update={"schema_version": "storymodel.account/v10"})
    )
    assert accepted.events[0].qualifiers == EventQualifiers(
        polarity="negative", modality="possible", aspect="perfective"
    )
    assert validate_rich_account(accepted.model_dump_json()) == accepted


def test_v10_pairing_and_situation_readout_preserve_event_qualifiers():
    source = validate_rich_account(
        fixture().model_copy(
            update={
                "schema_version": "storymodel.account/v10",
                "events": (qualified_event(),),
                "relations": (),
            }
        )
    )
    recall = validate_rich_account(
        fixture("recall").model_copy(update={"schema_version": "storymodel.account/v10"})
    )
    paired = pair_rich_accounts(source, recall)
    event, *_ = situation_table(paired)
    assert paired.schema_version == "storymodel.account/v10"
    assert (event.polarity, event.modality, event.aspect) == ("negative", "possible", "perfective")


def test_historical_schemas_exclude_event_qualifiers_while_v10_declares_them():
    for version in range(4, 10):
        schema = account_schema(f"v{version}")
        assert "qualifiers" not in schema["$defs"]["Event"]["properties"]
    v10 = account_schema("v10")
    assert v10["properties"]["schema_version"]["const"] == "storymodel.account/v10"
    assert v10["$defs"]["Event"]["properties"]["qualifiers"] == {
        "anyOf": [{"$ref": "#/$defs/EventQualifiers"}, {"type": "null"}],
        "default": None,
    }


def test_v9_schema_is_frozen_after_v10_declares_event_qualifiers():
    # Computed from the commit before account v10 existed; the description is part of it.
    assert digest(account_schema("v9")) == (
        "74464080934c625139ad156415a419b10fef16ac4357ac7c0ebc20f246d7de71"
    )
