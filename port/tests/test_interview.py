import hashlib
import json

import pytest

from storymodel.cli import main
from storymodel.interview import prepare_interview, verify_interview
from storymodel.interview_protocol import AudioSpan, InterviewProtocol, InterviewTurn, Probe
from storymodel.model import Span


def turn(name, speaker, *spans, **fields):
    return InterviewTurn(
        id=name, speaker=speaker, spans=tuple(Span(start=a, end=b) for a, b in spans), **fields
    )


def protocol(raw, *turns):
    return InterviewProtocol(
        key="ax",
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        speakers={"p": "participant", "i": "interviewer", "q": "participant"},
        turns=turns,
        export_permission="allowed",
    )


def text_units(prepared):
    text = prepared.account.documents[0].text
    return [u.support.spans[0].slice(text) for u in prepared.account.units]


def test_turn_boundary_recovers_response_and_preserves_canonical_coordinates():
    raw = "🟢?\r\nAA BB".encode()
    spec = protocol(
        raw,
        turn("t0", "i", (0, 3), probe=Probe(id="g", kind="general")),
        turn("t1", "p", (4, 9), answer_to="g"),
    )
    prepared = prepare_interview(spec, raw, "p")
    (unit,) = prepared.account.units
    assert unit.support.spans == (Span(start=4, end=9),)
    assert text_units(prepared) == ["AA BB"]
    assert prepared.units[0].unit == unit.id and prepared.units[0].phase == "general-probe"
    assert prepared.units[0].preceding_probe == "g" and prepared.excluded[0].reason == "interviewer"
    with pytest.raises(ValueError, match="transcript bytes"):
        verify_interview(spec, raw.replace(b"\r", b""), "p", prepared)
    split = protocol(raw, turn("bad", "p", (1, 3)))
    with pytest.raises(ValueError, match="UTF-16"):
        prepare_interview(split, raw, "p")


def test_global_unit_with_an_internal_uncovered_word_is_never_credited_whole():
    raw = b"AA XX BB"
    spec = protocol(raw, turn("t", "p", (0, 2), (6, 8)))
    result = prepare_interview(spec, raw, "p", boundary="transcript")
    assert result.units == () and [(x.turns, x.reason) for x in result.excluded] == [
        (("t",), "partial-turn")
    ]
    by_turn = prepare_interview(spec, raw, "p")
    assert text_units(by_turn) == ["AA", "BB"]
    assert [(x.support.slice(raw.decode()), x.reason) for x in by_turn.excluded] == [
        ("XX", "unattributed")
    ]


def test_unpunctuated_turn_change_keeps_people_and_empty_selections_separate():
    raw = b"AA BB CC"
    spec = protocol(raw, turn("t0", "i", (0, 2)), turn("t1", "p", (3, 5)), turn("t2", "q", (6, 8)))
    whole = prepare_interview(spec, raw, "p", boundary="transcript")
    assert [(r.turns, r.reason) for r in whole.excluded] == [(("t0", "t1", "t2"), "cross-turn")]
    p = prepare_interview(spec, raw, "p")
    q = prepare_interview(spec, raw, "q")
    assert text_units(p) == ["BB"] and text_units(q) == ["CC"]
    assert [r.reason for r in p.excluded] == ["interviewer", "other-participant"]
    assert p.account.recipe != q.account.recipe
    with pytest.raises(ValueError, match="declared participant"):
        prepare_interview(spec, raw, "i")
    empty = prepare_interview(protocol(raw, turn("i", "i", (0, 8))), raw, "p")
    assert empty.account.units == () and empty.timing.total_ms is None


def test_touching_spans_preserve_one_unit_and_timing_distinguishes_overlap_gap_and_point():
    raw = b"AA BB CC"
    spec = protocol(
        raw,
        turn("t0", "p", (0, 1), (1, 2), audio=AudioSpan(start_ms=0, end_ms=20)),
        turn("t1", "p", (3, 5), audio=AudioSpan(start_ms=10, end_ms=40)),
        turn("t2", "p", (6, 8)),
    )
    result = prepare_interview(spec, raw, "p")
    assert text_units(result) == ["AA", "BB", "CC"]
    assert result.timing.model_dump() == dict(turns=3, timed_turns=2, observed_ms=40, total_ms=None)
    point = protocol(raw, turn("t", "p", (0, 2), audio=AudioSpan(start_ms=9, end_ms=9)))
    assert prepare_interview(point, raw, "p").timing.total_ms == 0


def test_cli_binds_speaker_boundaries_grants_and_raw_bytes(tmp_path):
    raw = b"AA BB"
    spec = protocol(raw, turn("t1", "p", (0, 5)))
    s, t, out, acc = [tmp_path / k for k in ["spec", "raw", "result", "account"]]
    s.write_text(spec.model_dump_json())
    t.write_bytes(raw)
    args = [str(s), str(t), "p"]
    assert main(["prepare-interview", *args, "--output", str(out)]) == 0
    assert main(["verify-interview", *args, str(out)]) == 0
    assert main(["prepare-interview", *args, "--output", str(acc), "--account-only"]) == 0
    saved = json.loads(out.read_bytes())
    assert json.loads(acc.read_bytes()) == saved["account"]
    assert main(["verify-interview", *args, str(out), "--boundary", "transcript"]) == 2
    saved["units"][0]["turn"] = "wrong"
    out.write_text(json.dumps(saved))
    assert main(["verify-interview", *args, str(out)]) == 2
    s.write_text(spec.model_copy(update={"export_permission": "denied"}).model_dump_json())
    assert main(["prepare-interview", *args, "--output", str(tmp_path / "denied")]) == 2
    assert not (tmp_path / "denied").exists()


def test_participant_intake_against_pinned_jvm_attribution():
    from pathlib import Path

    from storymodel.recall_intake import prepare_recall

    path = Path(__file__).parents[1] / "evidence/interview-turns/interview-turns-jvm.json"
    for case in json.loads(path.read_bytes())["cases"]:
        raw = case["text"].encode()
        turns = case["inputs"]["turns"]
        probes = {
            p["turn"]: Probe(id=p["id"], kind=p["kind"].lower()) for p in case["inputs"]["probes"]
        }
        phases = {"FreeRecall": "free-recall", "GeneralProbe": "general-probe"}
        spec = InterviewProtocol(
            key="jvm",
            raw_sha256=hashlib.sha256(raw).hexdigest(),
            speakers={t["speaker"]: t["role"].lower() for t in turns},
            turns=tuple(
                turn(
                    t["id"],
                    t["speaker"],
                    *((s["start"], s["endExclusive"]) for s in t["support"]),
                    probe=probes.get(t["id"]),
                    phase=phases[t["phase"]],
                )
                for t in turns
            ),
        )
        global_units = prepare_recall("jvm", case["text"]).units
        assert [(u.support.start, u.support.end) for u in global_units] == [
            (u["start"], u["endExclusive"]) for u in case["fullRecallSegmenterUnits"]
        ]
        whole = prepare_interview(spec, raw, "P", boundary="transcript")
        by_turn = prepare_interview(spec, raw, "P")
        expected = case["participantUnits"]
        if case["name"] == "ordinary-participant-interviewer-probe":
            for actual in (whole, by_turn):
                assert text_units(actual) == [u["text"] for u in expected]
                assert [(u.turn, u.phase, u.preceding_probe) for u in actual.units] == [
                    (
                        u["turn"],
                        phases[u["phase"]],
                        u["precedingProbe"] and u["precedingProbe"]["id"],
                    )
                    for u in expected
                ]
        elif case["crossing"]:
            assert expected == [] and whole.units == () and whole.excluded[0].reason == "cross-turn"
            assert text_units(by_turn) == ["AA"]
        else:
            assert len(expected) == 1 and "XX" in expected[0]["text"]
            assert whole.units == () and whole.excluded[0].reason == "partial-turn"
            wanted = ["AA", "CC."] if case["name"].startswith("discontinuous") else ["AA"]
            assert text_units(by_turn) == wanted


def test_explicit_answer_can_refer_back_past_most_recent_probe():
    raw = b"AA BB CC"
    spec = protocol(
        raw,
        turn("i0", "i", (0, 2), probe=Probe(id="g", kind="general")),
        turn("i1", "i", (3, 5), probe=Probe(id="s", kind="specific")),
        turn("p2", "p", (6, 8), answer_to="g"),
    )
    (unit,) = prepare_interview(spec, raw, "p").units
    assert (unit.phase, unit.preceding_probe, unit.answer_to) == ("specific-probe", "s", "g")
