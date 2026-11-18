import hashlib
import json
from collections import defaultdict
from pathlib import Path

import pytest
from pydantic import ValidationError

from storymodel.cli import main
from storymodel.interview import prepare_interview
from storymodel.interview_phenomenology import (
    ExperientialReadings,
    RatingCitation,
    ReportedRating,
    SourceCue,
    UnavailableRating,
    UnitCues,
    profile_interview_experience,
    scan_interview_cues,
    verify_interview_experience,
)
from storymodel.interview_protocol import InterviewProtocol, InterviewTurn
from storymodel.model import Span, text_support

JVM = json.loads(
    (Path(__file__).parents[1] / "evidence/interview-phenomenology/results.json").read_bytes()
)
KINDS = {
    "DirectMemory": "direct-memory",
    "Inference": "inference",
    "Photo": "photo",
    "Unknown": "unknown",
}


def protocol_for(turns, *, eol="\n"):
    text = "\n".join(line for _, line in turns)
    raw = text.replace("\n", eol).encode()
    offset = 0
    annotated = []
    for i, (speaker, line) in enumerate(turns):
        length = len(line.encode("utf-16-le")) // 2
        annotated.append(
            InterviewTurn(
                id=str(i), speaker=speaker, spans=(Span(start=offset, end=offset + length),)
            )
        )
        offset += length + 1
    return InterviewProtocol(
        key="cue-test",
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        speakers={"P": "participant", "I": "interviewer", "Q": "participant"},
        turns=tuple(annotated),
        export_permission="allowed",
    ), raw


@pytest.mark.parametrize("with_units", [True, False])
def test_supplied_evidence_reproduces_jvm_phenomenology_at_response_grain(with_units):
    case = JVM if with_units else JVM["ratingWithoutAssessments"]
    grouped = defaultdict(list)
    for assessment in case.get("input", []):
        grouped[assessment["unit"]].append(assessment)
    protocol, raw = protocol_for([("P", "AA BB")] * case["participantUnits"])
    prepared = prepare_interview(protocol, raw, "P")
    units = {}
    for rows, unit in zip(grouped.values(), prepared.account.units):
        span = text_support(unit.support).spans[0]
        first = tuple(span for r in rows if r["firstPerson"])
        sources = tuple(
            SourceCue(kind=KINDS[k], span=span)
            for row in rows
            for k in (row["sourceMonitoring"], *row["experientialSourceMonitoring"])
            if k
        )
        units[unit.id] = UnitCues(first_person=first, sources=sources)
    ratings = {
        "reliving": ReportedRating(
            value=case["ratings"]["reliving"]["value"],
            scale="test",
            source="supplied response form",
        )
    }
    readings = ExperientialReadings.bind(prepared, origin="witness", units=units, ratings=ratings)
    result = profile_interview_experience(protocol, raw, "P", readings)
    ref = case["output"]
    for stem, rate in (
        ("firstPerson", result.first_person),
        ("sourceMonitoring", result.source_monitoring),
    ):
        assert rate.rate == ref[stem + "Rate"].get("value")
        assert (rate.eligible, rate.observed) == tuple(
            ref[stem + "Coverage"][k] for k in ("eligible", "observed")
        )
    assert result.source_unit_counts == {
        KINDS[k]: v for k, v in ref["sourceMonitoringUnitCounts"].items()
    }
    assert result.ratings["reliving"].value == ref["explicitRating"]["value"]
    assert (
        verify_interview_experience(protocol, raw, "P", readings, result.model_dump_json())
        == result
    )


def test_lexical_scan_keeps_each_matching_occurrence_and_speaker():
    protocol, raw = protocol_for(
        [
            ("I", "I remember"),
            ("P", "😀 I remember photo PHOTO my mom said"),
            ("Q", "they told me"),
            ("P", "photograph videos"),
        ],
        eol="\r\n",
    )
    prepared = prepare_interview(protocol, raw, "P")
    scan = scan_interview_cues(protocol, raw, "P")
    profile = profile_interview_experience(protocol, raw, "P", scan)
    text = prepared.account.documents[0].text
    first, second = profile.units
    assert [s.slice(text) for s in first.cues.first_person] == ["I remember"]
    assert [(s.kind, s.span.slice(text)) for s in first.cues.sources] == [
        ("direct-memory", "I remember"),
        ("photo", "photo"),
        ("photo", "PHOTO"),
        ("hearsay", "my mom said"),
    ]
    assert second.cues == UnitCues(first_person=(), sources=())
    assert profile.first_person.rate == profile.source_monitoring.rate == 0.5
    assert profile.source_unit_counts == {"direct-memory": 1, "hearsay": 1, "photo": 1}
    assert profile.ratings == {}
    with pytest.raises(ValueError, match="differ from the declared scan"):
        profile_interview_experience(protocol, raw, "P", scan.model_copy(update={"units": {}}))
    with pytest.raises(ValueError, match="different interview"):
        profile_interview_experience(protocol, raw, "Q", scan)


def test_independent_missingness_and_explicit_ratings():
    protocol, raw = protocol_for([("P", "AA"), ("P", "BB"), ("P", "CC")])
    prepared = prepare_interview(protocol, raw, "P")
    a, b, c = prepared.account.units
    ratings = {
        "reliving": ReportedRating(
            value=0,
            scale="0-4",
            minimum=0,
            maximum=4,
            source="item 1",
            citation=RatingCitation(unit=a.id, span=Span(start=0, end=2)),
        ),
        "vividness": UnavailableRating(
            state="missing", reason="participant abstained", source="item 2"
        ),
        "confidence": UnavailableRating(state="ineligible", reason="skip rule", source="item 3"),
    }
    cue = SourceCue(kind="unknown", span=Span(start=3, end=5))
    rows = {
        a.id: UnitCues(first_person=()),
        b.id: UnitCues(sources=(cue, cue)),
        c.id: UnitCues(sources=()),
    }
    record = ExperientialReadings.bind(prepared, origin="supplied", ratings=ratings, units=rows)
    result = profile_interview_experience(protocol, raw, "P", record)
    assert result.ratings == ratings and result.first_person.model_dump() == dict(
        observed=1, positive=0, eligible=3, rate=0
    )
    assert result.source_monitoring.model_dump() == dict(
        observed=2, positive=1, eligible=3, rate=0.5
    )
    assert result.source_unit_counts == {"unknown": 1}
    with pytest.raises(ValueError, match="differs from replay"):
        verify_interview_experience(
            protocol, raw, "P", record, result.model_copy(update={"ratings": {}})
        )


def test_citations_validate_ownership_and_utf16_for_supplied_and_scanned_records():
    protocol, raw = protocol_for([("I", "AA"), ("P", "😀 BB")])
    prepared = prepare_interview(protocol, raw, "P")
    unit = prepared.units[0].unit
    for span, msg in [(Span(start=0, end=2), "own participant"), (Span(start=3, end=4), "UTF-16")]:
        with pytest.raises(ValueError, match=msg):
            ExperientialReadings.bind(
                prepared, origin="coding", units={unit: UnitCues(first_person=(span,))}
            )
        forged = scan_interview_cues(protocol, raw, "P").model_copy(
            update={
                "ratings": {
                    "reliving": ReportedRating(
                        value=0,
                        scale="0-4",
                        source="item",
                        citation=RatingCitation(unit=unit, span=span),
                    )
                }
            }
        )
        with pytest.raises(ValueError, match=msg):
            profile_interview_experience(protocol, raw, "P", forged)
    with pytest.raises(ValueError, match="unselected"):
        ExperientialReadings.bind(prepared, origin="coding", units={"foreign": UnitCues()})
    # A trace with no assessed response still retains the external form result.
    protocol, raw = protocol_for([("I", "AA")])
    prepared = prepare_interview(protocol, raw, "P")
    readings = ExperientialReadings.bind(
        prepared,
        origin="coding",
        units={},
        ratings={"reliving": ReportedRating(value=4, scale="0-4", source="item")},
    )
    profile = profile_interview_experience(protocol, raw, "P", readings)
    assert profile.ratings["reliving"].value == 4
    assert profile.first_person.rate is None and profile.first_person.eligible == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"value": float("nan")},
        {"minimum": 0},
        {"minimum": 4, "maximum": 1},
        {"minimum": 1, "maximum": 4},
        {"value": True},
    ],
)
def test_reported_rating_requires_finite_value_in_declared_scale(bad):
    with pytest.raises(ValidationError):
        ReportedRating(**{"value": 0, "scale": "rating", "source": "form", **bad})


def test_cli_grants_readback_and_tamper_detection(tmp_path):
    protocol, raw = protocol_for([("P", "I remember")])
    p, t, r, o = [tmp_path / name for name in ("protocol", "transcript", "readings", "out")]
    p.write_text(protocol.model_dump_json())
    t.write_bytes(raw)
    args = [str(p), str(t), "P"]
    assert main(["scan-interview-cues", *args, "--output", str(r)]) == 0
    assert main(["profile-interview-experience", *args, str(r), "--output", str(o)]) == 0
    assert main(["verify-interview-experience", *args, str(r), str(o)]) == 0
    result = json.loads(o.read_bytes())
    o.write_text(json.dumps({**result, "units": []}))
    assert main(["verify-interview-experience", *args, str(r), str(o)]) == 2
    reading = json.loads(r.read_bytes())
    for file, doc in ((p, protocol.model_dump(mode="json")), (r, reading)):
        file.write_text(json.dumps({**doc, "export_permission": "denied"}))
        assert main(["profile-interview-experience", *args, str(r)]) == 2
        file.write_text(json.dumps(doc))


def test_source_rates_preserve_the_scope_of_the_coding():
    protocol, raw = protocol_for([("P", "AA")])
    prepared = prepare_interview(protocol, raw, "P")
    row = {prepared.units[0].unit: UnitCues(sources=())}
    readings = ExperientialReadings.bind(
        prepared, origin="subset", source_kinds=("diary",), units=row
    )
    result = profile_interview_experience(protocol, raw, "P", readings)
    assert result.source_monitoring.rate == 0 and result.source_kinds == ("diary",)
    with pytest.raises(ValueError, match="outside the declared"):
        ExperientialReadings.bind(
            prepared,
            origin="subset",
            source_kinds=("photo",),
            units={
                prepared.units[0].unit: UnitCues(
                    sources=(SourceCue(kind="diary", span=Span(start=0, end=2)),)
                )
            },
        )
    scan = scan_interview_cues(protocol, raw, "P")
    with pytest.raises(ValueError, match="vocabulary differs"):
        profile_interview_experience(
            protocol, raw, "P", scan.model_copy(update={"source_kinds": ("photo",)})
        )


def test_turn_boundaries_do_not_manufacture_words_or_join_partial_phrases():
    text = "xphoto photograph I remember photo"
    raw = text.encode()
    protocol = InterviewProtocol(
        key="boundaries",
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        speakers={"P": "participant", "I": "interviewer"},
        turns=tuple(
            InterviewTurn(id=str(i), speaker=who, spans=(Span(start=a, end=b),))
            for i, (who, a, b) in enumerate(
                (
                    ("I", 0, 1),
                    ("P", 1, 6),
                    ("P", 7, 12),
                    ("I", 12, 17),
                    ("P", 18, 19),
                    ("I", 20, 28),
                    ("P", 29, 34),
                )
            )
        ),
    )
    record = scan_interview_cues(protocol, raw, "P")
    first = [span for row in record.units.values() for span in row.first_person]
    sources = [cue for row in record.units.values() for cue in row.sources]
    assert first == []
    assert sources == [SourceCue(kind="photo", span=Span(start=29, end=34))]


def test_matched_sources_are_retained_on_pinned_induction_input():
    witness = JVM["lexicalInduction"]
    protocol, raw = protocol_for([("P", " ".join(witness["input"]["joinedCueFragments"]))])
    result = profile_interview_experience(
        protocol, raw, "P", scan_interview_cues(protocol, raw, "P")
    )
    assert witness["output"]["assessmentCount"] > 0
    assert witness["output"]["firstPersonFlags"] == [True] and result.first_person.positive == 1
    assert witness["output"]["monitoringKinds"] == ["Hearsay"]
    assert result.source_unit_counts == {"hearsay": 1, "photo": 1, "direct-memory": 1}
    assert result.source_monitoring.positive == 1 and result.ratings == {}
