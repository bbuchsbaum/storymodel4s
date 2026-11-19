"""V9 widens entity roles without changing the historical account wire contracts."""

import pytest
from test_rich_account import fixture

from storymodel.model import (
    LEGACY_ENTITY_ROLES,
    EntityRole,
    Event,
    Participation,
)
from storymodel.rich_account import account_schema, pair_rich_accounts, validate_rich_account
from storymodel.serialization import digest

EXPANDED_ENTITY_ROLES: tuple[EntityRole, ...] = (
    "theme",
    "stimulus",
    "instrument",
    "beneficiary",
    "source",
    "destination",
    "cause",
    "result",
)


def with_role(role: EntityRole, version: str) -> object:
    """Build one role-bearing graph without stale links hiding its account-version gate."""
    account = fixture()
    original = account.events[0]
    event = Event(
        side=original.side,
        context=original.context,
        predicate=original.predicate,
        participants=(
            Participation(
                entity=account.entities[0].id,
                role=role,
                evidence=original.evidence,
            ),
        ),
        evidence=original.evidence,
    )
    return account.model_copy(
        update={
            "schema_version": version,
            "events": (event,),
            "relations": (),
            "circumstances": (),
        }
    )


def test_entity_role_alias_keeps_the_historical_six_explicit():
    assert LEGACY_ENTITY_ROLES == frozenset(
        {"agent", "patient", "speaker", "recipient", "experiencer", "location"}
    )
    assert not set(EXPANDED_ENTITY_ROLES) & LEGACY_ENTITY_ROLES


@pytest.mark.parametrize("role", EXPANDED_ENTITY_ROLES)
def test_expanded_entity_roles_require_v9_and_preserve_v9_identity(role):
    v9 = validate_rich_account(with_role(role, "storymodel.account/v9"))
    assert v9.events[0].participants[0].role == role
    assert validate_rich_account(v9.model_dump_json()) == v9
    for version in range(4, 9):
        with pytest.raises(ValueError, match="expanded entity roles require account v9"):
            validate_rich_account(with_role(role, f"storymodel.account/v{version}"))


def test_v8_schema_is_frozen_while_v9_declares_the_expanded_roles():
    assert digest(account_schema("v8")) == (
        "518e21d3a119ed59b3de958043d53556ed0aedebcf12bdc3580d0774580fdd93"
    )
    assert account_schema("v9")["properties"]["schema_version"]["const"] == "storymodel.account/v9"
    assert account_schema("v9")["$defs"]["Participation"]["properties"]["role"]["enum"] == [
        "agent",
        "patient",
        "speaker",
        "recipient",
        "experiencer",
        "location",
        *EXPANDED_ENTITY_ROLES,
    ]


def test_pairing_uses_v9_when_an_expanded_role_requires_it():
    source = validate_rich_account(with_role("theme", "storymodel.account/v9"))
    recall = fixture("recall")
    paired = pair_rich_accounts(source, recall)
    assert paired.schema_version == "storymodel.account/v9"
    assert paired.events[0].participants[0].role == "theme"
