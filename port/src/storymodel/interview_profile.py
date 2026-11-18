"""Unit-level autobiographical interview measures from evidence-bound detail placements."""

from collections import Counter, defaultdict
from fractions import Fraction
from typing import Literal

from ._base import Digest, Model, Name, _validate_instance
from .interview import Boundary, TurnTiming, _regions, _utf16_offsets
from .interview_protocol import InterviewProtocol
from .interview_scores import _SEMANTIC_KINDS, Assessment, EpisodeScope
from .interview_scoring import InterviewAssessments, UnitDetails, _bind_units
from .recall_intake import _token_spans
from .rich_account import SupportedAccount
from .serialization import canonical, digest, strict_json

type Membership = Literal["target", "other-specific", "semantic", "repetition"]


class ProfileUnit(UnitDetails):
    """The detail occurrences establishing each membership for one participant response."""

    contributors: dict[Membership, tuple[Name, ...]]


class UnitMeasures(Model):
    """Observed unit counts and their rates on the named populations."""

    participant_units: int
    assessed_units: int
    target_units: int
    other_specific_units: int
    semantic_units: int
    repetition_units: int
    target_units_after_free_recall: int
    target_units_after_recorded_probe: int
    event_purity: float | None
    semanticization: float | None
    other_event_drift: float | None
    redundancy: float | None
    post_free_recall_target_share: float | None
    post_probe_target_share: float | None
    episodic_density_per_word: float | None
    episodic_density_per_second: float | None


class InterviewUnitProfile(Model):
    """Reproducible unit-level rates together with the response and timing evidence."""

    schema_version: Literal["storymodel.interview-unit-profile/v1"] = (
        "storymodel.interview-unit-profile/v1"
    )
    interview_sha256: Digest
    detail_account_sha256: Digest
    assessments_sha256: Digest
    participant: Name
    origin: Name
    participant_words: int
    timing: TurnTiming
    units: tuple[ProfileUnit, ...]
    measures: UnitMeasures


_HALF = Fraction(1, 2)


def _address_shares(
    row: Assessment, episodes: dict[str, EpisodeScope]
) -> dict[Membership, Fraction]:
    """Keep exact shares until the membership decision or final count conversion."""
    sums: dict[Membership, Fraction] = defaultdict(Fraction)
    total = Fraction(0)
    for address in row.addresses:
        weight = Fraction(address.weight)
        total += weight
        if address.kind == "episode":
            assert address.ref is not None  # checked at binding
            scope = episodes[address.ref]
            if scope == "target-specific":
                sums["target"] += weight
            elif scope == "other-specific":
                sums["other-specific"] += weight
            elif scope == "repeated-or-categoric":
                sums["semantic"] += weight
        elif address.kind in _SEMANTIC_KINDS:
            sums["semantic"] += weight
        elif address.kind == "repetition":
            sums["repetition"] += weight
    return {label: weight / total for label, weight in sums.items()}


def _participant_words(text: str, protocol: InterviewProtocol, participant: str) -> int:
    """Count full surface tokens supported by one continuous span of this speaker."""
    regions = iter(_regions(protocol, _utf16_offsets(text)))
    region = next(regions, None)
    count = 0
    for start, end in _token_spans(text, (0, len(text))):
        while region is not None and region.end <= start:
            region = next(regions, None)
        if region is None:
            break
        if end <= region.end and region.turn is not None and region.turn.speaker == participant:
            count += any(c.isalpha() or c.isdecimal() for c in text[start:end])
    return count


def _measures(units: tuple[ProfileUnit, ...], words: int, duration_ms: int | None) -> UnitMeasures:
    assessed = sum(bool(unit.details) for unit in units)
    counts = Counter(label for u in units for label in u.contributors)
    target, other = counts["target"], counts["other-specific"]
    post_free = sum("target" in u.contributors and u.owner.phase != "free-recall" for u in units)
    post_probe = sum(
        "target" in u.contributors and u.owner.preceding_probe is not None for u in units
    )

    def rate(numerator: int, denominator: int | None) -> float | None:
        if not assessed or not denominator:
            return None
        result = numerator / denominator
        if numerator and not result:
            raise ValueError("interview unit rate underflows binary64")
        return result

    return UnitMeasures(
        participant_units=len(units),
        assessed_units=assessed,
        target_units=target,
        other_specific_units=other,
        semantic_units=counts["semantic"],
        repetition_units=counts["repetition"],
        target_units_after_free_recall=post_free,
        target_units_after_recorded_probe=post_probe,
        event_purity=rate(target, target + other),
        semanticization=rate(counts["semantic"], assessed),
        other_event_drift=rate(other, assessed),
        redundancy=rate(counts["repetition"], assessed),
        post_free_recall_target_share=rate(post_free, target),
        post_probe_target_share=rate(post_probe, target),
        episodic_density_per_word=rate(target, words),
        episodic_density_per_second=rate(1000 * target, duration_ms),
    )


def profile_interview(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    detail_account: SupportedAccount,
    assessments: InterviewAssessments,
    *,
    boundary: Boundary = "turn",
) -> InterviewUnitProfile:
    """Measure membership across participant responses under the inclusive half-weight rule."""
    prepared, _, data, population = _bind_units(
        protocol, raw, participant, detail_account, assessments, boundary
    )
    readings = {a.detail: a for a in data.assessments}
    units = []
    for unit in population:
        contributors: dict[Membership, list[str]] = defaultdict(list)
        for key in unit.details:
            for label, share in _address_shares(readings[key], data.episodes).items():
                if share >= _HALF:
                    contributors[label].append(key)
        units.append(
            ProfileUnit(
                owner=unit.owner,
                inventory=unit.inventory,
                details=unit.details,
                contributors={label: tuple(ids) for label, ids in contributors.items()},
            )
        )
    words = _participant_words(prepared.account.documents[0].text, protocol, participant)
    return InterviewUnitProfile(
        interview_sha256=data.interview_sha256,
        detail_account_sha256=data.detail_account_sha256,
        assessments_sha256=digest(data.model_dump(mode="json")),
        participant=prepared.participant,
        origin=data.origin,
        participant_words=words,
        timing=prepared.timing,
        units=tuple(units),
        measures=_measures(tuple(units), words, prepared.timing.total_ms),
    )


def verify_interview_profile(
    protocol: InterviewProtocol,
    raw: bytes,
    participant: str,
    detail_account: SupportedAccount,
    assessments: InterviewAssessments,
    result: InterviewUnitProfile | bytes | str,
    *,
    boundary: Boundary = "turn",
) -> InterviewUnitProfile:
    """Recompute unit memberships, numerators and denominators from the original inputs."""
    saved = (
        _validate_instance(InterviewUnitProfile, result).model_dump(mode="json")
        if isinstance(result, InterviewUnitProfile)
        else strict_json(result)
    )
    computed = profile_interview(
        protocol, raw, participant, detail_account, assessments, boundary=boundary
    )
    if canonical(saved) != canonical(computed.model_dump(mode="json")):
        raise ValueError("saved interview profile differs from replay")
    return computed
