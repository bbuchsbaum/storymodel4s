import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from storymodel.accounts import make_account
from storymodel.cli import main
from storymodel.interview import prepare_interview
from storymodel.interview_induction import EpisodeReadings, UnitReading
from storymodel.interview_protocol import InterviewProtocol, InterviewTurn
from storymodel.interview_routing import (
    DetailWeight,
    InterviewDetailWeights,
    route_interview_details,
)
from storymodel.interview_scores import ScorePolicy
from storymodel.interview_scoring import score_interview
from storymodel.model import Detail, Span, text_support


def fixture(lines, *, rows=None, kinds=None, discourses=None, cue=""):
    raw = "\n".join(lines).encode()
    offset = 0
    turns = []
    for i, line in enumerate(lines):
        end = offset + len(line.encode("utf-16-le")) // 2
        turns.append(InterviewTurn(id=f"t{i}", speaker="P", spans=(Span(start=offset, end=end),)))
        offset = end + 1
    protocol = InterviewProtocol(
        key="synthetic-routing",
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        speakers={"P": "participant"},
        turns=tuple(turns),
        export_permission="allowed",
    )
    prepared = prepare_interview(protocol, raw, "P")
    units = prepared.account.units
    assert len(lines) == len(units)
    rows = rows or [UnitReading(function="episodic-assertion") for u in units]
    readings = EpisodeReadings.bind(
        prepared,
        origin="fixture",
        cue=cue,
        units={u.id: r for u, r in zip(units, rows, strict=True)},
        export_permission="allowed",
    )
    details = tuple(
        Detail(
            unit=u.id,
            kind=kinds[i] if kinds else "event",
            content=f"C{i}",
            support=text_support(u.support),
            address="unresolved",
            discourse=discourses[i] if discourses else "content",
        )
        for i, u in enumerate(units)
    )
    account = make_account(
        prepared.account.documents, units=units, details=details, export_permission="allowed"
    )
    return protocol, raw, "P", account, readings


def shares(assessment):
    total = sum(a.weight for a in assessment.addresses)
    return {(a.kind, a.ref): a.weight / total for a in assessment.addresses}


def test_tied_targets_produce_distinct_reusable_score_sheets():
    args = fixture(["another time AA", "another year BB"], kinds=["spatial", "mental"])
    account = args[3]
    weights = InterviewDetailWeights.count_admitted(account)
    result = route_interview_details(*args, weights)
    assert result.induction.target is None
    assert [h.target for h in result.hypotheses] == [1, 2]
    for branch, place, thought in zip(result.hypotheses, [0.85, 0.12], [0.12, 0.85], strict=True):
        sheet = branch.scores.pooled
        assert sheet.expected["internal-place"].point == pytest.approx(place)
        assert sheet.expected["internal-thought-emotion"].point == pytest.approx(thought)
        assert sheet.expected["external-event"].point == pytest.approx(0.845)
        assert sheet.resolution.unresolved_mass == pytest.approx(0.185)
        assert sheet.coverage.observed == 2
        assert score_interview(*args[:4], branch.assessments) == branch.scores


def test_single_target_keeps_declared_primary_mass_and_missing_count():
    args = fixture(["AA", "BB"])
    first, second = args[3].details
    weights = InterviewDetailWeights.bind(
        args[3],
        origin="manual",
        details={
            first.id: DetailWeight(count_mass=None, count_missing_reason="unavailable"),
            second.id: DetailWeight(count_mass=2),
        },
    )
    (h,) = route_interview_details(*args, weights).hypotheses
    sheet = h.scores.pooled
    assert h.target == 0
    assert shares(h.assessments.assessments[0]) == {
        ("episode", "episode:0"): 0.85,
        ("unresolved", None): 0.15,
    }
    assert sheet.expected["internal-event"].point == pytest.approx(1.7)
    assert sheet.resolution.unresolved_mass == pytest.approx(0.3)
    assert sheet.coverage.missing_by_reason == {"unavailable": 1}
    assert sheet.coverage.eligible == 2 and sheet.coverage.observed == 1


def test_routing_splits_competing_share_across_three_equal_leaders():
    args = fixture(["another time AA", "another year BB", "last year CC"])
    result = route_interview_details(*args, InterviewDetailWeights.count_admitted(args[3]))
    assert len(result.hypotheses) == 3
    weights = shares(result.hypotheses[0].assessments.assessments[0])
    assert weights == pytest.approx(
        {
            ("episode", "episode:1"): 0.85,
            ("episode", "episode:2"): 0.0225,
            ("episode", "episode:3"): 0.0225,
            ("unresolved", None): 0.105,
        }
    )


def test_no_target_still_scores_semantic_and_preserves_unassessed_detail():
    args = fixture(
        ["usually AA", "BB"],
        rows=[UnitReading(function="episodic-assertion"), UnitReading(function="not-assessed")],
    )
    (h,) = route_interview_details(*args, InterviewDetailWeights.count_admitted(args[3])).hypotheses
    assert h.target is None and h.assessments.episodes == {
        "episode:repeated": "repeated-or-categoric"
    }
    sheet = h.scores.pooled
    assert sheet.expected["external-semantic"].point == pytest.approx(0.60)
    assert sheet.expected["external-event"].point == pytest.approx(0.32)
    assert sheet.resolution.unresolved_mass == pytest.approx(1.08)


def test_detail_discourse_and_earlier_repetition_are_independent_of_episode():
    args = fixture(
        ["AA", "BB", "CC", "DD"], discourses=["content", "inference", "repetition", "repetition"]
    )
    account = args[3]
    first, _, third, last = account.details
    weights = InterviewDetailWeights.count_admitted(account)
    weights = weights.model_copy(
        update={
            "details": {
                **weights.details,
                third.id: DetailWeight(count_mass=2, repetition_of=first.id),
            }
        }
    )
    policy = ScorePolicy(repetition_rule="ignore")
    (h,) = route_interview_details(*args, weights, policy=policy).hypotheses
    assert shares(h.assessments.assessments[1]) == {
        ("inference", None): 0.9,
        ("unresolved", None): 0.1,
    }
    assert shares(h.assessments.assessments[-1]) == {("unresolved", None): 1}
    assert h.scores.pooled.resolution.excluded_mass == pytest.approx(1.8)
    assert h.scores.pooled.resolution.unresolved_mass == pytest.approx(1.45)
    future = weights.model_copy(
        update={
            "details": {
                **weights.details,
                third.id: DetailWeight(count_mass=1, repetition_of=last.id),
            }
        }
    )
    with pytest.raises(ValueError, match="earlier detail"):
        route_interview_details(*args, future)


def test_coarse_attribute_requires_supplied_facets_and_bindings_reject_stale_inputs():
    args = fixture(["AA"], kinds=["attribute"])
    weights = InterviewDetailWeights.count_admitted(args[3])
    with pytest.raises(ValueError, match="supply facets"):
        route_interview_details(*args, weights)
    (d,) = args[3].details
    manual = InterviewDetailWeights.bind(
        args[3],
        origin="coded",
        details={d.id: DetailWeight(count_mass=1, facets={"place": 1, "perceptual": 1})},
    )
    sheet = route_interview_details(*args, manual).hypotheses[0].scores.pooled
    assert (
        sheet.expected["internal-place"].point
        == sheet.expected["internal-perceptual"].point
        == pytest.approx(0.425)
    )
    with pytest.raises(ValueError, match="another account"):
        route_interview_details(
            *args, manual.model_copy(update={"detail_account_sha256": "0" * 64})
        )
    with pytest.raises(ValueError, match="one weight record"):
        route_interview_details(*args, manual.model_copy(update={"details": {}}))
    with pytest.raises(ValidationError):
        DetailWeight(count_mass=0, count_missing_reason="unavailable")


def test_cli_recomputes_hypotheses_and_checks_supplied_weight_grant(tmp_path):
    protocol, raw, _, account, readings = fixture(["another time AA", "another time BB"])
    w = InterviewDetailWeights.count_admitted(account)
    paths = {}
    for name, m in [
        ("protocol", protocol),
        ("account", account),
        ("readings", readings),
        ("weights", w),
    ]:
        paths[name] = tmp_path / name
        paths[name].write_text(m.model_dump_json())
    rawpath = tmp_path / "raw"
    rawpath.write_bytes(raw)
    args = list(map(str, (paths["protocol"], rawpath, "P", paths["account"], paths["readings"])))
    out = tmp_path / "saved"
    assert main(["route-interview-details", *args, "--count-admitted", "--output", str(out)]) == 0
    assert (
        main(
            ["verify-interview-routing", *args, "--detail-weights", str(paths["weights"]), str(out)]
        )
        == 0
    )
    saved = json.loads(out.read_text())
    saved["hypotheses"].pop()
    out.write_text(json.dumps(saved))
    assert main(["verify-interview-routing", *args, "--count-admitted", str(out)]) != 0
    paths["weights"].write_text(
        w.model_copy(update={"export_permission": "denied"}).model_dump_json()
    )
    refused = tmp_path / "refused"
    assert (
        main(
            [
                "route-interview-details",
                *args,
                "--detail-weights",
                str(paths["weights"]),
                "--output",
                str(refused),
            ]
        )
        != 0
    )
    assert not refused.exists()


def test_jvm_default_routes_and_named_residual_corrections():
    cases = json.loads(
        (Path(__file__).parents[1] / "evidence/interview-routing/results.json").read_bytes()
    )["cases"]
    names = {c["name"] for c in cases}
    assert names == {
        "unique-target-no-close-alternative",
        "other-specific",
        "unattached",
        "ambiguous",
        "habitual",
        "general-fact",
        "discourse-and-uninterpretable",
    }
    functions = {
        "EpisodicAssertion": "episodic-assertion",
        "SourceMonitoring": "source-monitoring",
        "Uninterpretable": "uninterpretable",
    }
    for case in cases:
        inputs = case["input"]
        rows = [
            UnitReading(
                function=functions[u["function"]],
                lemmas=tuple(u["proposition"]["lemmas"]),
                locations=tuple(u["proposition"]["locations"]),
                times=tuple(u["proposition"]["times"]),
            )
            for u in inputs
        ]
        args = fixture([u["text"] for u in inputs], rows=rows, cue=case["cue"])
        routed = route_interview_details(*args, InterviewDetailWeights.count_admitted(args[3]))
        (h,) = routed.hypotheses
        for d, ref in zip(h.assessments.assessments, case["output"], strict=True):
            assert ref["detailCount"] > 0
            expected = {_jvm_address(e["address"]): e["mass"] for e in ref["addressDistribution"]}
            if case["name"] == "unique-target-no-close-alternative":
                assert expected == pytest.approx(
                    {
                        ("episode", "episode:0"): 0.85 / 0.955,
                        ("unresolved", None): 0.105 / 0.955,
                    }
                )
                expected = {("episode", "episode:0"): 0.85, ("unresolved", None): 0.15}
            if case["name"] == "unattached" and ref["ordinal"] == 0:
                # The JVM directs the entire competitor share to its first alternate.
                assert expected.pop(("episode", "episode:1")) == pytest.approx(0.045)
                expected.update(
                    {("episode", "episode:1"): 0.0225, ("episode", "episode:2"): 0.0225}
                )
            assert shares(d) == pytest.approx(expected), case["name"]


def _jvm_address(a):
    if a["kind"] == "Episode":
        cluster = a["episodeId"].split(":")[-1]
        return "episode", "episode:" + (
            "0" if cluster == "target" else cluster.removeprefix("other")
        )
    kind = a.get("personalKnowledgeKind", a.get("function", a["kind"]))
    return {
        "Metacognitive": "metacognitive",
        "HabitOrRoutine": "habit-or-routine",
        "AutobiographicalFact": "autobiographical-fact",
        "GeneralKnowledge": "general-knowledge",
        "Unresolved": "unresolved",
    }[kind], None


def test_two_details_in_one_response_can_have_different_addresses():
    protocol, raw, p, base, readings = fixture(["AA BB"])
    (event,) = base.details
    aside = Detail(
        unit=event.unit,
        kind="discourse",
        content="B",
        address="unresolved",
        discourse="repair",
        support=event.support,
    )
    account = make_account(base.documents, units=base.units, details=(event, aside))
    (h,) = route_interview_details(
        protocol, raw, p, account, readings, InterviewDetailWeights.count_admitted(account)
    ).hypotheses
    summary = h.scores.pooled
    assert summary.expected["internal-event"].point == pytest.approx(0.85)
    assert summary.expected["other"].point == pytest.approx(0.90)
    assert summary.resolution.unresolved_mass == pytest.approx(0.25)
    assert h.scores.units[0].details == (event.id, aside.id)
