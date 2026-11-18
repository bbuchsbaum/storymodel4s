"""Evidence-backed, graded narrative memberships across a checked primary hierarchy."""

from collections import defaultdict
from typing import Literal, Self

from pydantic import field_validator, model_validator

from ._base import Digest, Identified, Model, Name, _validate_instance
from .chronology import EpistemicStatus
from .claim_basis import CalibratedClaim as CalibratedClaim
from .claim_basis import ClaimCredence as ClaimCredence
from .claim_basis import RawClaimScore as RawClaimScore
from .claim_basis import _UnitInterval, canonical_premises, validate_claim_basis
from .hierarchy import HierarchySpec, build_hierarchy
from .model import AnySupport, acyclic
from .rich_account import (
    RichAccount,
    SupportedAccount,
    _validate_citations,
    validate_supported_account,
)
from .serialization import digest

type ThreadKind = Literal["goal-arc", "entity-thread", "location-thread", "theme"]


class ThreadMembership(Identified):
    """One attributed interpretation of an existing member's participation in a segment."""

    namespace = "thread-membership/v1"
    member: Name
    parent: Name
    kind: ThreadKind
    weight: _UnitInterval
    status: EpistemicStatus
    evidence: tuple[AnySupport, ...] = ()
    premises: tuple[Name, ...] = ()
    origin: Name
    procedure: Name
    adjudicator: Name | None = None
    credence: ClaimCredence = ClaimCredence()

    @field_validator("premises")
    @classmethod
    def order_premises(cls, premises: tuple[str, ...]) -> tuple[str, ...]:
        return canonical_premises(premises)

    @model_validator(mode="after")
    def attributed(self) -> Self:
        validate_claim_basis(
            status=self.status,
            evidence=self.evidence,
            premises=self.premises,
            adjudicator=self.adjudicator,
            subject="membership",
        )
        if self.member == self.parent:
            raise ValueError("a segment cannot be its own auxiliary member")
        return self


class ThreadRequest(Model):
    """Bind thread declarations to the same account and groups used by the primary tree."""

    schema_version: Literal["storymodel.thread-request/v1"] = "storymodel.thread-request/v1"
    hierarchy: HierarchySpec
    memberships: tuple[ThreadMembership, ...]


class ThreadEntry(Model):
    """Read a membership beside the existing primary parent of its member."""

    claim: ThreadMembership
    primary_parent: Name | None


class ThreadResult(Model):
    """Auditable direct memberships in declaration order, bound to the resolved tree."""

    schema_version: Literal["storymodel.hierarchy-threads/v1"] = "storymodel.hierarchy-threads/v1"
    account_sha256: Digest
    hierarchy_sha256: Digest
    memberships: tuple[ThreadEntry, ...]


class ThreadQuery(Model):
    """Inspect incoming and outgoing auxiliary claims alongside one anchor's primary links."""

    schema_version: Literal["storymodel.thread-query/v1"] = "storymodel.thread-query/v1"
    threads_sha256: Digest
    anchor: Name
    kind: ThreadKind | None
    primary_parent: Name | None
    primary_children: tuple[Name, ...]
    as_member: tuple[ThreadEntry, ...]
    as_parent: tuple[ThreadEntry, ...]


class ThreadIndex:
    """Resolve the tree once and index direct auxiliary evidence by member and by parent."""

    def __init__(self, account: SupportedAccount, request: ThreadRequest) -> None:
        account = validate_supported_account(account)
        checked = _validate_instance(ThreadRequest, request)
        hierarchy = build_hierarchy(account, checked.hierarchy)
        self._nodes = {node.anchor: node for node in hierarchy.nodes}
        claims = checked.memberships
        ids = {c.id for c in claims}
        if len(ids) != len(claims):
            raise ValueError("duplicate membership claim")
        upstream = ids | {s.id for s in account._situations()} | {r.id for r in account.relations}
        if isinstance(account, RichAccount):
            upstream.update(r.id for r in account.temporal_relations)
            upstream.update(c.id for c in account.circumstances)
        _validate_citations(
            account, (support for c in claims for support in c.evidence), hierarchy.side
        )
        entries = []
        self._members: dict[str, list[ThreadEntry]] = defaultdict(list)
        self._parents: dict[str, list[ThreadEntry]] = defaultdict(list)
        for claim in claims:
            member = self._nodes.get(claim.member)
            parent = self._nodes.get(claim.parent)
            if member is None or parent is None or parent.kind != "segment":
                raise ValueError("membership requires an existing member and a segment parent")
            if any(p not in upstream for p in claim.premises):
                raise ValueError("membership cites an unknown upstream claim")
            entry = ThreadEntry(claim=claim, primary_parent=member.parent)
            entries.append(entry)
            self._members[claim.member].append(entry)
            self._parents[claim.parent].append(entry)
        acyclic(((c.id, p) for c in claims for p in c.premises if p in ids), "membership premises")
        self._result = ThreadResult(
            account_sha256=hierarchy.account_sha256,
            hierarchy_sha256=digest(hierarchy.model_dump(mode="json")),
            memberships=tuple(entries),
        )
        self._digest = digest(self._result.model_dump(mode="json"))

    @property
    def result(self) -> ThreadResult:
        """The verified auxiliary memberships, including zero-weight and alternative claims."""
        return self._result

    def query(self, anchor: str, kind: ThreadKind | None = None) -> ThreadQuery:
        """Look up direct claims in both directions, optionally restricted to one family."""
        if not isinstance(anchor, str) or anchor not in self._nodes:
            raise ValueError("unknown hierarchy anchor")
        node = self._nodes[anchor]
        return ThreadQuery(
            threads_sha256=self._digest,
            anchor=anchor,
            kind=kind,
            primary_parent=node.parent,
            primary_children=node.children,
            as_member=tuple(
                e for e in self._members.get(anchor, ()) if kind is None or e.claim.kind == kind
            ),
            as_parent=tuple(
                e for e in self._parents.get(anchor, ()) if kind is None or e.claim.kind == kind
            ),
        )


def verify_threads(account: SupportedAccount, request: ThreadRequest, result: ThreadResult) -> None:
    """Replay a saved thread result against its independently supplied account and declarations."""
    checked = _validate_instance(ThreadResult, result)
    if ThreadIndex(account, request).result != checked:
        raise ValueError("hierarchy threads differ from the replayed account and declarations")
