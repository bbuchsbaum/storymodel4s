import hashlib
import json
import re
from pathlib import Path

import pytest

from storymodel.accounts import make_account
from storymodel.cli import main
from storymodel.interview import prepare_interview
from storymodel.interview_induction import EpisodeReadings, UnitReading
from storymodel.interview_protocol import InterviewProtocol, InterviewTurn
from storymodel.interview_repetition import RepetitionReadings, route_interview_repetitions
from storymodel.interview_routing import (
    DetailWeight,
    InterviewDetailWeights,
    route_interview_details,
)
from storymodel.interview_scores import ScorePolicy
from storymodel.model import Detail, Event, Span, State, Support, text_support
from storymodel.rich_account import RichAccount, upgrade_account


def fixture(
    lines,
    *,
    functions=None,
    lemmas=None,
    predicates=None,
    kinds=None,
    fact_codes=None,
    shared_event=False,
    threshold=0.6,
    reverse=False,
    locations=None,
    token_pattern=r"[A-Z][A-Z0-9]+",
):
    raw = "\n".join(lines).encode()
    turns = []
    offset = 0
    for i, line in enumerate(lines):
        end = offset + len(line.encode("utf-16-le")) // 2
        turns.append(InterviewTurn(id=f"t{i}", speaker="P", spans=(Span(start=offset, end=end),)))
        offset = end + 1
    proto = InterviewProtocol(
        key="abstract",
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        speakers={"P": "participant"},
        turns=tuple(turns),
        export_permission="allowed",
    )
    prep = prepare_interview(proto, raw, "P")
    units = prep.account.units
    assert len(lines) == len(units)
    event = (
        Event(
            side="recall",
            context=prep.account.contexts[0].id,
            predicate="act",
            evidence=tuple(u.support for u in units),
        )
        if shared_event
        else None
    )
    details = []
    codes = {}
    for i, (u, line) in enumerate(zip(units, lines, strict=True)):
        us = text_support(u.support)
        for j, m in enumerate(re.finditer(token_pattern, line)):
            start = us.spans[0].start + len(line[: m.start()].encode("utf-16-le")) // 2
            d = Detail(
                unit=u.id,
                kind=kinds[i][j] if kinds else "event",
                content=m.group(),
                address="unresolved",
                event=event.id if event else None,
                support=Support(
                    document=us.document, spans=(Span(start=start, end=start + len(m.group())),)
                ),
            )
            details.append(d)
            if fact_codes and (i, j) in fact_codes:
                codes[d.id] = fact_codes[i, j]
    account = make_account(
        prep.account.documents,
        units=units,
        details=reversed(details) if reverse else details,
        events=(event,) if event else (),
        export_permission="allowed",
    )
    ep = EpisodeReadings.bind(
        prep,
        origin="abstract",
        cue="",
        units={
            u.id: UnitReading(
                function=functions[i] if functions else "episodic-assertion",
                lemmas=lemmas[i] if lemmas is not None else ("x", "y"),
                locations=locations[i] if locations else (),
            )
            for i, u in enumerate(units)
        },
        export_permission="allowed",
    )
    pred = predicates if predicates is not None else ["act"] * len(units)
    evidence = RepetitionReadings.bind(
        prep,
        account,
        origin="synthetic codes",
        predicates={u.id: p for u, p in zip(units, pred, strict=True) if p},
        fact_keys=codes,
        lemma_threshold=threshold,
        export_permission="allowed",
    )
    weights = InterviewDetailWeights.count_admitted(account)
    return proto, raw, "P", account, ep, weights, evidence


def test_shared_event_links_only_supported_detail_in_mixed_response():
    args = fixture(["AA BB", "CC BB"], shared_event=True, predicates=[None, None], reverse=True)
    result = route_interview_repetitions(*args, policy=ScorePolicy(repetition_rule="ignore"))
    a, b, c, repeat = result.decisions
    assert [r.status for r in result.decisions] == ["no-match", "no-match", "no-match", "linked"]
    assert repeat.basis == "shared-situation" and repeat.antecedents == (b.detail,)
    assert repeat.shared_lemmas == repeat.union_lemmas == 2
    sheet = result.routing.hypotheses[0].scores.pooled
    assert sheet.expected["internal-event"].point == pytest.approx(2.55)
    assert sheet.resolution.excluded_mass == 0.9
    assert sheet.resolution.unresolved_mass == pytest.approx(0.55)
    assert route_interview_details(*args[:-1]).hypotheses[0].scores.pooled.expected[
        "internal-event"
    ].point == pytest.approx(3.4)


def test_partial_wording_overlap_only_proposes_and_echo_needs_agreeing_context():
    args = fixture(["AA BB", "AA CC"])
    r = route_interview_repetitions(*args)
    a, _, proposed, _ = r.decisions
    assert (proposed.status, proposed.basis, proposed.antecedents) == (
        "possible",
        "surface-only",
        (a.detail,),
    )
    assert r.routing.hypotheses[0].scores.pooled.expected["repetition"].point == 0
    changed = route_interview_repetitions(*fixture(["AA", "AA"], locations=[("L0",), ("L1",)]))
    assert changed.decisions[-1].status == "possible"


def test_verbatim_echo_resolves_matching_relative_spans_at_nearest_prior_response():
    result = route_interview_repetitions(*fixture(["😀 AA AA"] * 3, reverse=True))
    first, second, third, fourth, fifth, sixth = result.decisions
    for reading, earlier in [(third, first), (fourth, second), (fifth, third), (sixth, fourth)]:
        assert (reading.basis, reading.antecedents) == ("verbatim-response", (earlier.detail,))
    assert first.status == second.status == "no-match"


def test_coded_paraphrase_and_duplicate_antecedents():
    args = fixture(["AA BB", "CC DD"], fact_codes={(0, 0): "X", (0, 1): "X", (1, 1): "X"})
    result = route_interview_repetitions(*args)
    a, b, _, amb = result.decisions
    assert (amb.status, amb.antecedents) == ("ambiguous", (a.detail, b.detail))
    sheet = result.routing.hypotheses[0].scores.pooled
    assert sheet.expected[
        "repetition"
    ].point == 0 and sheet.resolution.unresolved_mass == pytest.approx(1.45)
    explicit = args[-2].model_copy(
        update={
            "details": {
                **args[-2].details,
                amb.detail: DetailWeight(
                    count_mass=None, count_missing_reason="uncounted", repetition_of=b.detail
                ),
            }
        }
    )
    edited = route_interview_repetitions(*args[:-2], explicit, args[-1])
    assert edited.decisions[-1].status == "supplied"
    assert edited.decisions[-1].antecedents == (b.detail,)
    assert edited.routing.hypotheses[0].scores.pooled.coverage.missing_by_reason == {"uncounted": 1}
    single = route_interview_repetitions(
        *fixture(["AA", "CC"], fact_codes={(0, 0): "X", (1, 0): "X"})
    )
    assert single.decisions[-1].basis == "coded-fact" and single.decisions[-1].status == "linked"


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"predicates": ["p", "q"]}, "no-match"),
        ({"predicates": ["p", None]}, "unassessed"),
        ({"functions": ["episodic-assertion", "source-monitoring"]}, "ineligible"),
        ({"kinds": [["event"], ["participant"]]}, "no-match"),
        ({"lemmas": [("a", "b"), ("b", "c")], "threshold": 0.34}, "no-match"),
        ({"lemmas": [(), ()], "threshold": 0.0}, "unassessed"),
        ({"lemmas": [("a",), ("b",)], "threshold": 0.0}, "no-match"),
    ],
)
def test_required_evidence_and_conflicts(kwargs, expected):
    r = route_interview_repetitions(*fixture(["AA", "AA"], **kwargs))
    assert r.decisions[-1].status == expected
    assert not r.decisions[-1].antecedents


def test_firm_placements_in_different_episodes_do_not_create_repetitions():
    r = route_interview_repetitions(
        *fixture(["another time AA", "another year AA"], fact_codes={(0, 0): "X", (1, 0): "X"})
    )
    assert r.decisions[-1].status == "no-match"
    assert len(r.routing.hypotheses) == 2
    assert all(h.scores.pooled.expected["repetition"].point == 0 for h in r.routing.hypotheses)


def test_binding_and_export_are_checked_and_verification_replays_decisions(tmp_path):
    args = fixture(["AA", "AA"])
    proto, raw, _, account, ep, _, evidence = args
    for changes, msg in [
        ({"interview_sha256": "0" * 64}, "another interview"),
        ({"detail_account_sha256": "1" * 64}, "another interview"),
        ({"fact_keys": {"bad": "key"}}, "foreign detail"),
        ({"predicates": {"bad": "p"}}, "foreign unit"),
    ]:
        with pytest.raises(ValueError, match=msg):
            route_interview_repetitions(*args[:-1], evidence.model_copy(update=changes))
    for name, model in [
        ("protocol", proto),
        ("account", account),
        ("episodes", ep),
        ("evidence", evidence),
    ]:
        (tmp_path / name).write_text(model.model_dump_json())
    (tmp_path / "raw").write_bytes(raw)
    common = [
        str(tmp_path / "protocol"),
        str(tmp_path / "raw"),
        "P",
        str(tmp_path / "account"),
        str(tmp_path / "episodes"),
        "--count-admitted",
        "--repetition-readings",
        str(tmp_path / "evidence"),
    ]
    path = tmp_path / "result"
    assert main(["route-interview-details", *common, "--output", str(path)]) == 0
    assert main(["verify-interview-routing", *common, str(path)]) == 0
    obj = json.loads(path.read_bytes())
    obj["decisions"][1]["antecedents"] = []
    path.write_text(json.dumps(obj))
    assert main(["verify-interview-routing", *common, str(path)]) != 0
    (tmp_path / "evidence").write_text(
        evidence.model_copy(update={"export_permission": "denied"}).model_dump_json()
    )
    assert main(["route-interview-details", *common, "--output", str(tmp_path / "blocked")]) != 0
    assert not (tmp_path / "blocked").exists()


def test_shared_state_is_a_valid_rich_account_situation():
    proto, raw, participant, base, ep, _, _ = fixture(["AA BB", "AA CC"])
    prep = prepare_interview(proto, raw, participant)
    state = State(
        side="recall",
        context=base.contexts[0].id,
        predicate="state",
        evidence=tuple(u.support for u in base.units),
        polarity="positive",
    )
    rich = RichAccount.model_validate(
        upgrade_account(base).model_copy(
            update={
                "states": (state,),
                "details": tuple(d.model_copy(update={"event": state.id}) for d in base.details),
            }
        )
    )
    evidence = RepetitionReadings.bind(prep, rich, origin="synthetic state")
    result = route_interview_repetitions(
        proto, raw, participant, rich, ep, InterviewDetailWeights.count_admitted(rich), evidence
    )
    assert result.decisions[2].basis == "shared-situation"
    assert result.decisions[2].antecedents == (result.decisions[0].detail,)


def test_jvm_mixed_response_keeps_the_new_place_and_links_the_shared_fact():
    witness = json.loads(
        (Path(__file__).parents[1] / "evidence/interview-repetition/results.json").read_bytes()
    )
    assert {c["name"] for c in witness["cases"]} == {
        "comparable-positive",
        "changed-predicate-control",
        "below-threshold-control",
    }
    for case in witness["cases"]:
        units = case["input"]
        assert all(u["function"] == "EpisodicAssertion" for u in units)
        output = case["output"]
        spatial = [r for r in output if r["detailKind"] == "SpatialFact"]
        events = [r for r in output if r["detailKind"] == "EventOccurrence"]
        assert len(spatial) == len(events) == 2
        assert spatial[0]["semanticValue"] != spatial[1]["semanticValue"]
        pattern = "|".join(
            re.escape(token)
            for token in [u["lexicalMarker"] for u in units] + [r["semanticValue"] for r in spatial]
        )
        # Event markers and location tokens occur in that order in the transcript.
        # The supplied Python event fact codes are explicit, as are the JVM atom readings.
        args = fixture(
            [u["text"] for u in units],
            predicates=[u["predicate"] for u in units],
            lemmas=[tuple(u["lemmas"]) for u in units],
            threshold=witness["repetitionThreshold"],
            kinds=[["event", "spatial"]] * 2,
            token_pattern=pattern,
            fact_codes={(i, 0): e["semanticValue"] for i, e in enumerate(events)},
        )
        r = route_interview_repetitions(*args, policy=ScorePolicy(repetition_rule="ignore"))
        event0, _, event1, place1 = r.decisions
        if case["name"] == "comparable-positive":
            assert all(
                x["repetitionTarget"]["detailId"] == spatial[0]["detailId"]
                for x in [events[1], spatial[1]]
            )
            assert (
                events[1]["observedRepetitionMass"] == spatial[1]["observedRepetitionMass"] == 0.9
            )
            assert (event1.status, event1.antecedents) == ("linked", (event0.detail,))
            assert place1.status == "no-match"
            assert r.routing.hypotheses[0].scores.pooled.expected[
                "internal-place"
            ].point == pytest.approx(1.7)
        else:
            assert all(x["repetitionTarget"] is None for x in output)
            assert (event1.status, place1.status) == ("no-match", "no-match")


def test_supported_earlier_echo_survives_a_more_recent_surface_only_match():
    result = route_interview_repetitions(*fixture(["AA BB", "AA CC", "AA BB"]))
    first, second, near, _, target, other = result.decisions
    assert near.status == "possible"
    assert (target.basis, target.antecedents) == ("verbatim-response", (first.detail,))
    assert (other.basis, other.antecedents) == ("verbatim-response", (second.detail,))


def test_threshold_includes_exact_overlap_and_excludes_next_higher_decimal():
    for threshold, outcome in [(0.5, "linked"), (0.5000000000000001, "no-match")]:
        r = route_interview_repetitions(
            *fixture(["AA", "AA"], lemmas=[("alpha",), ("alpha", "beta")], threshold=threshold)
        )
        assert r.decisions[-1].status == outcome
        if outcome == "linked":
            assert (r.decisions[-1].shared_lemmas, r.decisions[-1].union_lemmas) == (1, 2)
