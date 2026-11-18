"""Checked, sparse expansion of evidenced entity-to-group membership declarations."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from ._base import Model, Name
from .model import Evidence, Side, acyclic
from .rich_account import SupportedAccount, _validate_citations


class EntityMembership(Model):
    """An evidenced member-to-group declaration used to expand observed casts."""

    member: Name
    group: Name
    evidence: Evidence
    origin: Name


def _expand_entity_memberships(
    account: SupportedAccount,
    memberships: Iterable[EntityMembership],
    side: Side,
    observed: Iterable[str],
) -> dict[str, frozenset[str]]:
    """Validate links and expand only requested entities without an all-entity closure."""
    links = tuple(memberships)
    origins = {document.id for document in account.documents if document.side == side}
    origins.update(media.id for media in account._media_sources() if media.side == side)
    entities = {entity.id for entity in account.entities if entity.origin_source in origins}
    groups: dict[str, set[str]] = defaultdict(set)
    members: dict[str, set[str]] = defaultdict(set)
    for link in links:
        if link.group not in entities or link.member not in entities:
            raise ValueError("group and member must be existing entities on the selected side")
        groups[link.member].add(link.group)
        members[link.group].add(link.member)
    acyclic(
        ((child, parent) for child, parents in groups.items() for parent in parents),
        "entity membership",
    )
    _validate_citations(account, (support for link in links for support in link.evidence), side)

    expanded: dict[str, frozenset[str]] = {}
    for entity in set(observed):
        if entity not in entities:
            raise ValueError("observed entity must be an existing entity on the selected side")
        ancestors: set[str] = set()
        pending = list(groups.get(entity, ()))
        while pending:
            parent = pending.pop()
            if parent not in ancestors:
                ancestors.add(parent)
                pending.extend(groups.get(parent, ()))
        # Membership is intentionally asymmetric: containing groups are transitive, while
        # peers enter only when a participating entity is itself their direct group.
        expanded[entity] = frozenset((entity,)).union(ancestors, members.get(entity, ()))
    return expanded
