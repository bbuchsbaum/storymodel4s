import hashlib
import json
from collections import defaultdict
from pathlib import Path

import pytest

from storymodel.cli import main
from storymodel.interview import prepare_interview
from storymodel.interview_profile import (
    _participant_words,
    profile_interview,
    verify_interview_profile,
)
from storymodel.interview_protocol import AudioSpan, CustomPhase, InterviewProtocol, InterviewTurn
from storymodel.interview_scores import AddressWeight, Assessment
from storymodel.interview_scoring import InterviewAssessments
from storymodel.model import Detail, Span, Support

WITNESS = json.loads(
    (Path(__file__).parents[1] / "evidence/interview-unit-profile/results.json").read_bytes()
)
METRICS = {
    "episodicDensityPerWord": "episodic_density_per_word",
    "episodicDensityPerSecond": "episodic_density_per_second",
    "eventPurity": "event_purity",
    "semanticization": "semanticization",
    "otherEventDrift": "other_event_drift",
    "redundancy": "redundancy",
    "probeGain": "post_free_recall_target_share",
}
PHASES = {
    "FreeRecall": "free-recall",
    "GeneralProbe": "general-probe",
    "SpecificProbe": "specific-probe",
}
SCOPES = {
    "TargetSpecific": "target-specific",
    "OtherSpecific": "other-specific",
    "RepeatedOrCategoric": "repeated-or-categoric",
}


def profile_inputs(rows, participant_units):
    """Give each JVM unit its own two-word response and one second of synthetic timing."""
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["unit"]].append(row)
    for i in range(participant_units - len(grouped)):
        grouped[f"empty-{i}"] = []
    phases = {
        key: PHASES[entries[0]["phase"]] if entries else "free-recall"
        for key, entries in grouped.items()
    }
    order = sorted(grouped, key=lambda key: list(PHASES.values()).index(phases[key]))
    raw = ("AA BB\n" * participant_units).encode()
    protocol = InterviewProtocol(
        key="unit-profile",
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        speakers={"P": "participant"},
        turns=tuple(
            InterviewTurn(
                id=key,
                speaker="P",
                spans=(Span(start=i * 6, end=i * 6 + 5),),
                phase=phases[key],
                audio=AudioSpan(start_ms=i * 1000, end_ms=(i + 1) * 1000),
            )
            for i, key in enumerate(order)
        ),
        export_permission="allowed",
    )
    prepared = prepare_interview(protocol, raw, "P")
    catalog = {}
    details, assessments = [], []
    for i, unit in enumerate(prepared.units):
        for j, row in enumerate(grouped[unit.turn]):
            assert PHASES[row["phase"]] == unit.phase
            span = Span(start=i * 6 + j * 3, end=i * 6 + j * 3 + 2)
            detail = Detail(
                unit=unit.unit,
                kind="event",
                content=span.slice(prepared.account.documents[0].text),
                support=Support(document=prepared.account.documents[0].id, spans=(span,)),
                address="unresolved",
            )
            addresses = []
            for dest in row["address"]:
                kind = dest["kind"]
                ref = None
                if kind.startswith("Episode:"):
                    ref = SCOPES[kind.split(":")[1]]
                    catalog[ref] = ref
                    kind = "episode"
                elif kind == "Repetition":
                    ref = details[0].id
                    kind = "repetition"
                else:
                    kind = {"GeneralKnowledge": "general-knowledge", "Unresolved": "unresolved"}[
                        kind
                    ]
                addresses.append(AddressWeight(kind=kind, ref=ref, weight=dest["weight"]))
            details.append(detail)
            assessments.append(
                Assessment(
                    detail=detail.id,
                    count_mass=row["mass"].get("value"),
                    addresses=tuple(addresses),
                    facets={"event": 1},
                )
            )
    account = prepared.account.model_copy(update={"details": tuple(details)})
    readings = InterviewAssessments.bind(
        prepared,
        account,
        origin="pinned JVM inputs",
        episodes=catalog,
        assessments=tuple(assessments),
    )
    return protocol, raw, "P", account, readings


@pytest.mark.parametrize("empty", [False, True])
def test_unit_profile_end_to_end_matches_pinned_jvm(empty):
    ref = WITNESS["empty" if empty else "output"]["metrics"]
    inputs = profile_inputs(
        [] if empty else WITNESS["input"], 0 if empty else WITNESS["call"]["participantUnits"]
    )
    result = profile_interview(*inputs)
    measures = result.measures
    for jvm_name, field in METRICS.items():
        record = ref[jvm_name]
        assert getattr(measures, field) == record["estimate"].get("value")
        assert measures.participant_units == record["coverage"]["eligible"]
        observed = measures.target_units if jvm_name == "probeGain" else measures.assessed_units
        assert observed == record["coverage"]["observed"]
    if not empty:
        assert (result.participant_words, result.timing.total_ms) == (22, 11000)
        assert (measures.target_units, measures.other_specific_units, measures.assessed_units) == (
            4,
            1,
            8,
        )
        units = {u.owner.turn: u for u in result.units}
        assert set(units["both"].contributors) == {"target", "other-specific"}
        assert len(units["free"].contributors["target"]) == 2
        assert len(units["missing"].contributors["target"]) == 1
        assert units["unresolved"].details and not units["unresolved"].contributors
        # The Scala call supplies phases but has no observation of prompt delivery.
        assert (
            measures.post_free_recall_target_share == 0.5 and measures.post_probe_target_share == 0
        )
    assert verify_interview_profile(*inputs, result.model_dump_json()) == result


def test_exact_half_membership_and_sum_within_each_assessment():
    protocol, raw, person, account, readings = profile_inputs(WITNESS["input"][:2], 1)
    target = AddressWeight(kind="episode", ref="target-specific", weight=1)
    semantic = AddressWeight(kind="general-knowledge", weight=1)
    almost = readings.assessments[0].model_copy(
        update={"addresses": (target, semantic, AddressWeight(kind="unresolved", weight=1e-25))}
    )
    other = readings.assessments[1].model_copy(
        update={
            "addresses": (
                AddressWeight(kind="general-knowledge", weight=3),
                AddressWeight(kind="habit-or-routine", weight=3),
                AddressWeight(kind="unresolved", weight=6),
            )
        }
    )
    inputs = (
        protocol,
        raw,
        person,
        account,
        readings.model_copy(update={"assessments": (almost, other)}),
    )
    output = profile_interview(*inputs)
    assert output.units[0].contributors == {"semantic": (other.detail,)}
    assert output.measures.target_units == 0
    assert output.measures.semanticization == 1 and output.measures.event_purity is None
    assert output.measures.episodic_density_per_second == 0
    with pytest.raises(ValueError, match="differs from replay"):
        verify_interview_profile(*inputs, output.model_copy(update={"participant_words": 9}))
    with pytest.raises(ValueError, match="unknown episode"):
        profile_interview(*inputs[:-1], inputs[-1].model_copy(update={"episodes": {}}))


def test_word_denominator_requires_continuous_support_for_a_whole_token():
    text = "😀AA BB CC DD"

    # UTF-16 positions: emoji 0..2, AA 2..4, BB 5..7, CC 8..10, DD 11..13.
    def turn(key, speaker, *bounds):
        return InterviewTurn(
            id=key, speaker=speaker, spans=tuple(Span(start=a, end=b) for a, b in bounds)
        )

    protocol = InterviewProtocol(
        key="words",
        raw_sha256=hashlib.sha256(text.encode()).hexdigest(),
        speakers={"P": "participant", "Q": "participant"},
        turns=(
            turn("a", "P", (0, 3), (3, 4), (5, 6)),
            turn("b", "Q", (6, 10)),
            turn("c", "P", (11, 13)),
        ),
    )
    assert _participant_words(text, protocol, "P") == 2
    assert _participant_words(text, protocol, "Q") == 1


def test_custom_phase_partial_timing_and_grants(tmp_path):
    protocol, raw, person, account, readings = profile_inputs(WITNESS["input"][:2], 2)
    turns = (
        *protocol.turns[:1],
        protocol.turns[1].model_copy(update={"audio": None, "phase": CustomPhase(label="later")}),
    )
    protocol = protocol.model_copy(update={"turns": turns})
    prepared = prepare_interview(protocol, raw, person)
    readings = InterviewAssessments.bind(
        prepared,
        account,
        origin=readings.origin,
        episodes=readings.episodes,
        assessments=readings.assessments,
    )
    inputs = protocol, raw, person, account, readings
    result = profile_interview(*inputs)
    assert result.timing.observed_ms == 1000 and result.measures.episodic_density_per_second is None
    assert (result.measures.participant_units, result.measures.assessed_units) == (2, 1)
    paths = [tmp_path / p for p in ("protocol", "raw", "account", "readings", "profile")]
    files = (
        protocol.model_dump_json().encode(),
        raw,
        account.model_dump_json().encode(),
        readings.model_dump_json().encode(),
    )
    for path, data in zip(paths[:4], files, strict=True):
        path.write_bytes(data)
    args = [str(paths[0]), str(paths[1]), person, str(paths[2]), str(paths[3])]
    assert main(["profile-interview", *args, "--output", str(paths[4])]) == 0
    assert main(["verify-interview-profile", *args, str(paths[4])]) == 0
    for idx in (0, 2):
        paths[idx].write_text(json.dumps({**json.loads(files[idx]), "export_permission": "denied"}))
        assert main(["verify-interview-profile", *args, str(paths[4])]) == 2
        assert main(["profile-interview", *args]) == 2
        paths[idx].write_bytes(files[idx])


def test_resegmenting_detail_evidence_within_a_response_preserves_unit_estimates():
    rows = WITNESS["input"]
    once = profile_interview(
        *profile_inputs([r for r in rows if r["id"] != "free-anchor-copy"], 11)
    )
    twice = profile_interview(*profile_inputs(rows, 11))
    assert once.measures == twice.measures
    one = next(u for u in once.units if u.owner.turn == "free")
    two = next(u for u in twice.units if u.owner.turn == "free")
    assert (len(one.contributors["target"]), len(two.contributors["target"])) == (1, 2)
    assert once.assessments_sha256 != twice.assessments_sha256
