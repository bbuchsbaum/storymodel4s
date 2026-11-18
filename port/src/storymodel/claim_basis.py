"""Shared evidence, provenance, and credence rules for attributed claims."""

from typing import Annotated, Literal

from pydantic import AfterValidator, Field, FiniteFloat, model_validator

from ._base import Model, Name
from .chronology import EpistemicStatus
from .model import AnySupport

# Equal signed zeroes must hash to the same claim identity. The historical alias is retained
# because hierarchy-thread wire schemas have always been generated through this name.
type _Score = Annotated[FiniteFloat, AfterValidator(lambda value: value if value else 0.0)]
type _UnitInterval = Annotated[_Score, Field(ge=0, le=1)]


class RawClaimScore(Model):
    """A finite measurement with the identity of its scorer."""

    value: _Score
    scorer: Name


class CalibratedClaim(Model):
    """A producer-reported probability under a named calibration model."""

    probability: _UnitInterval
    model: Name


class ClaimCredence(Model):
    """Record unmeasured, raw, calibrated and rule-determined judgments explicitly."""

    raw: RawClaimScore | None = None
    calibrated: CalibratedClaim | None = None
    determining_rule: Name | None = None

    @model_validator(mode="after")
    def valid_basis(self) -> "ClaimCredence":
        if self.calibrated is not None and (self.raw is None or self.determining_rule is not None):
            raise ValueError(
                "a calibrated claim requires a raw score and excludes a determining rule"
            )
        return self


def canonical_premises(premises: tuple[str, ...]) -> tuple[str, ...]:
    """Give content identity one order-independent spelling of upstream claim IDs."""
    return tuple(sorted(set(premises)))


def validate_claim_basis(
    *,
    status: EpistemicStatus,
    evidence: tuple[AnySupport, ...],
    premises: tuple[Name, ...],
    adjudicator: Name | None,
    subject: Literal["membership", "summary"],
) -> None:
    """Enforce the common evidence and attribution contract for one stated claim."""
    if status == "surface-explicit" and not evidence:
        raise ValueError(f"explicit {subject} requires direct evidence")
    if (
        status in ("linguistically-entailed", "world-knowledge-inferred", "structurally-derived")
        and not premises
    ):
        raise ValueError(f"inferred {subject} requires upstream claims")
    if not evidence and not premises:
        raise ValueError(f"{subject} requires evidence or upstream claims")
    if (status == "human-adjudicated") != (adjudicator is not None):
        raise ValueError(f"only human-adjudicated {subject}s name an adjudicator")
