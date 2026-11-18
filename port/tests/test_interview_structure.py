import hashlib
import json
from collections import defaultdict
from pathlib import Path

import pytest

from storymodel.chronology import TemporalClaim
from storymodel.cli import main
from storymodel.interview import prepare_interview
from storymodel.interview_protocol import InterviewProtocol, InterviewTurn
from storymodel.interview_scores import AddressWeight, Assessment
from storymodel.interview_scoring import InterviewAssessments
from storymodel.interview_structure import (
    ElaborationFact,
    MentalFact,
    NoSituation,
    PerceptualFact,
    RelationFact,
    SituationFact,
    StructuralReadings,
    Unassessed,
    profile_interview_structure,
    verify_interview_structure,
)
from storymodel.model import Detail, Event, Relation, Span, Support
from storymodel.rich_account import upgrade_account

JVM = json.loads(
    (Path(__file__).parents[1] / "evidence/interview-structure/results.json").read_bytes()
)


def scenario(rows):
    # One admitted occurrence per row, with the witness's original within-unit grouping.
    units = defaultdict(list)
    for row in rows:
        units[row["unit"]].append(row)
    text, turns, offsets = "", [], {}
    for unit, entries in units.items():
        start = len(text)
        for entry in entries:
            offsets[entry["id"]] = Span(start=len(text), end=len(text) + 2)
            text += "AA "
        turns.append(
            InterviewTurn(id=unit, speaker="P", spans=(Span(start=start, end=len(text) - 1),))
        )
        text = text[:-1] + "\n"
    raw = text.encode()
    protocol = InterviewProtocol(
        key="structure",
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        speakers={"P": "participant"},
        turns=tuple(turns),
        export_permission="allowed",
    )
    prepared = prepare_interview(protocol, raw, "P")
    account = upgrade_account(prepared.account)
    doc = account.documents[0].id
    context = next(c.id for c in account.contexts if c.side == "recall")
    supports = {k: Support(document=doc, spans=(v,)) for k, v in offsets.items()}
    evidence = defaultdict(list)
    for row in rows:
        for node in row["situations"]:
            evidence[node].append(supports[row["id"]])
    events = {
        k: Event(side="recall", context=context, predicate=k, evidence=tuple(v))
        for k, v in evidence.items()
    }
    details, placements, claims, links, readings = [], [], [], [], {}
    owners = {u.turn: u.unit for u in prepared.units}
    for row in rows:
        kind = "perceptual" if row["kind"] == "perceptual-no-situation" else row["kind"]
        group = {
            "situation": "event",
            "time-anchor": "temporal",
            "place-anchor": "spatial",
            "movement": "spatial",
            "temporal": "temporal",
            "causal": "relation",
            "elaboration": "relation",
        }
        detail = Detail(
            unit=owners[row["unit"]],
            kind=group.get(kind, kind),
            support=supports[row["id"]],
            content="AA",
            address="unresolved",
        )
        subjects = [events[k].id for k in row["situations"]]
        if kind == "mental":
            reading = MentalFact(state=row["mentalKind"].lower())
        elif kind == "perceptual":
            reading = PerceptualFact(
                modality=row["modality"].lower(), situation=next(iter(subjects), None)
            )
        elif kind == "causal":
            link = Relation(
                kind="causes",
                source=subjects[0],
                target=subjects[1],
                context=context,
                evidence=(detail.support,),
            )
            links.append(link)
            reading = RelationFact(claim=link.id)
        elif kind == "temporal":
            claim = TemporalClaim.create(
                source=subjects[0],
                target=subjects[1],
                relation="before",
                context=context,
                evidence=(detail.support,),
                status="surface-explicit",
                origin="witness",
                procedure="annotation",
            )
            claims.append(claim)
            reading = RelationFact(claim=claim.id)
        elif kind == "elaboration":
            reading = ElaborationFact(parent=subjects[0], child=subjects[1])
        else:
            reading = SituationFact(kind=kind, situation=subjects[0])
        readings[detail.id] = reading
        w = row["targetAddressWeight"]
        placements.append(
            Assessment(
                detail=detail.id,
                count_mass=1,
                facets={"event": 1},
                addresses=(
                    AddressWeight(kind="episode", ref="focus", weight=w),
                    AddressWeight(kind="unresolved", weight=1 - w),
                ),
            )
        )
        details.append(detail)
    account = account.model_copy(
        update={
            "schema_version": "storymodel.account/v7",
            "events": tuple(events.values()),
            "relations": tuple(links),
            "temporal_relations": tuple(claims),
            "details": tuple(details),
        }
    )
    assessments = InterviewAssessments.bind(
        prepared,
        account,
        origin="synthetic",
        episodes={"focus": "target-specific"},
        assessments=tuple(placements),
    )
    coded = StructuralReadings.bind(account, origin="witness", readings=readings)
    return protocol, raw, "P", account, assessments, coded


@pytest.mark.parametrize("empty", [True, False])
def test_profile_matches_pinned_jvm_graph_and_grain_coverage(empty):
    inputs = scenario([] if empty else JVM["input"])
    ref = JVM["empty" if empty else "output"]
    profile = profile_interview_structure(*inputs)
    if empty:
        assert profile.target_mass is None and ref["targetMass"] == 0
        assert profile.mass_coverage.observed == 0
    else:
        assert profile.target_mass == ref["targetMass"] == 12.49
        assert profile.mass_coverage.observed == profile.mass_coverage.eligible == 13
    nodes = set(profile.situation_details)
    incident = {x for e in profile.edges for x in (e.source, e.target)}
    for key, actual, observed in (
        ("anchoring", profile.spatiotemporal_anchoring, len(profile.anchor_details)),
        ("integration", profile.relational_integration, len(incident)),
        ("fragmentation", profile.fragmentation, sum(map(len, profile.components))),
    ):
        expectation = ref[key]["estimate"].get("value")
        if expectation is None:
            assert actual is None
        else:
            assert actual == pytest.approx(expectation, abs=0, rel=1e-14)
        assert ref[key]["coverage"] == {"eligible": len(nodes), "observed": observed}
    assert set(profile.perceptual) == {k.lower() for k in ref["byModality"]}
    assert set(profile.mental) == {k.lower() for k in ref["byMentalKind"]}
    for family, actual, eligible in (
        ("byModality", profile.perceptual, profile.perceptual_eligible_grains),
        ("byMentalKind", profile.mental, profile.mental_eligible_units),
    ):
        for k, record in ref[family].items():
            assert actual[k.lower()].count == record["estimate"]["value"]
            assert record["coverage"] == {"eligible": eligible, "observed": actual[k.lower()].count}
    if not empty:
        assert sorted(map(len, profile.components)) == [1, 4]
        labels = {event.id: event.predicate for event in inputs[3].events}
        assert [(e.kind, labels[e.source], labels[e.target]) for e in profile.edges] == [
            ("temporal", "s:a", "s:b"),
            ("causal", "s:b", "s:c"),
            ("elaboration", "s:c", "s:d"),
        ]
        assert [len(ids) for ids in profile.anchor_details.values()] == [3]
        assert (
            len(profile.perceptual["visual"].units)
            == len(profile.perceptual["visual"].situations)
            == 1
        )
        assert len(profile.mental["thought"].units) == 2
        assert len(profile.target_details) == 12 and not profile.unassessed
        assert all(k in nodes for component in profile.components for k in component)
    assert verify_interview_structure(*inputs, profile.model_dump_json()) == profile


def test_unavailable_reading_and_no_situation_have_different_coverage():
    inputs = scenario(JVM["input"])
    readings = dict(inputs[-1].readings)
    readings = {k: Unassessed(reason="unavailable") for k in readings}

    def run():
        return profile_interview_structure(
            *inputs[:-1], inputs[-1].model_copy(update={"readings": readings})
        )

    missing = run()
    assert len(missing.unassessed) == len(missing.target_details) == 12
    assert missing.fragmentation is None
    mental = next(d for d in inputs[3].details if d.kind == "mental")
    readings[mental.id] = NoSituation()
    checked = run()
    assert len(checked.unassessed) == 11 and checked.relational_integration is None
    assert checked.mental_eligible_units == 9


def test_contextual_readings_refuse_wrong_claim_support_even_on_nontarget():
    inputs = scenario(JVM["input"])
    account, coded = inputs[3], inputs[-1]

    def swapped(key, value):
        return coded.model_copy(update={"readings": {**coded.readings, key: value}})

    causal = next(r for r in account.relations if r.kind == "causes")
    with pytest.raises(ValueError, match="claim covering"):
        profile_interview_structure(
            *inputs[:-1], swapped(account.details[-1].id, RelationFact(claim=causal.id))
        )
    isolated = next(e for e in account.events if e.predicate == "s:i")
    with pytest.raises(ValueError, match="outside the cited"):
        profile_interview_structure(
            *inputs[:-1],
            swapped(
                account.details[0].id, SituationFact(kind="time-anchor", situation=isolated.id)
            ),
        )
    with pytest.raises(ValueError, match="different detail account"):
        profile_interview_structure(
            *inputs[:-1], coded.model_copy(update={"detail_account_sha256": "0" * 64})
        )
    with pytest.raises(ValueError, match="per admitted detail"):
        profile_interview_structure(*inputs[:-1], coded.model_copy(update={"readings": {}}))


def test_cli_saved_structure_replay_and_grants(tmp_path):
    protocol, raw, p, account, assessments, readings = scenario(JVM["input"])
    names = ["protocol", "raw", "account", "assessment", "structure", "profile"]
    paths = {n: tmp_path / n for n in names}
    paths["raw"].write_bytes(raw)
    for name, obj in (
        ("protocol", protocol),
        ("account", account),
        ("assessment", assessments),
        ("structure", readings),
    ):
        paths[name].write_text(obj.model_dump_json())
    args = [
        str(paths["protocol"]),
        str(paths["raw"]),
        p,
        str(paths["account"]),
        str(paths["assessment"]),
        "--structure",
        str(paths["structure"]),
    ]
    assert main(["profile-interview", *args, "--output", str(paths["profile"])]) == 0
    assert main(["verify-interview-profile", *args, str(paths["profile"])]) == 0
    profile = json.loads(paths["profile"].read_bytes())
    profile["components"] = []
    paths["profile"].write_text(json.dumps(profile))
    assert main(["verify-interview-profile", *args, str(paths["profile"])]) == 2
    for name in ("protocol", "account"):
        original = paths[name].read_bytes()
        paths[name].write_text(json.dumps({**json.loads(original), "export_permission": "denied"}))
        assert main(["profile-interview", *args]) == 2
        paths[name].write_bytes(original)


def test_target_membership_is_per_detail_even_inside_a_target_response():
    rows = [dict(JVM["input"][0], unit="shared"), dict(JVM["input"][-1], unit="shared")]
    protocol, raw, person, account, assessed, coded = scenario(rows)
    none_counted = tuple(
        row.model_copy(update={"count_mass": None, "count_missing_reason": "withheld"})
        for row in assessed.assessments
    )
    measured = profile_interview_structure(
        protocol,
        raw,
        person,
        account,
        assessed.model_copy(update={"assessments": none_counted}),
        coded,
    )
    assert measured.target_details == (account.details[0].id,)
    assert len(measured.situation_details) == 1 and measured.fragmentation == 0
    assert measured.target_mass is None and measured.mass_coverage.missing_by_reason == {
        "withheld": 2
    }
    known_zero = none_counted[0].model_copy(
        update={"count_mass": 0.0, "count_missing_reason": None}
    )
    again = profile_interview_structure(
        protocol,
        raw,
        person,
        account,
        assessed.model_copy(update={"assessments": (known_zero, none_counted[1])}),
        coded,
    )
    assert again.target_mass == 0 and again.mass_coverage.observed == 1


@pytest.mark.parametrize(
    "status,relation", [("hypothesized", "before"), ("surface-explicit", "unclear")]
)
def test_temporal_graph_requires_direct_determinate_link(status, relation):
    protocol, raw, person, account, assessed, coded = scenario(
        [r for r in JVM["input"] if r["kind"] == "temporal"]
    )
    prev = account.temporal_relations[0]
    claim = TemporalClaim.create(
        source=prev.source,
        target=prev.target,
        relation=relation,
        context=prev.context,
        status=status,
        origin=prev.origin,
        procedure=prev.procedure,
        evidence=prev.evidence,
    )
    changed = account.model_copy(update={"temporal_relations": (claim,)})
    prepared = prepare_interview(protocol, raw, person)
    assessments = InterviewAssessments.bind(
        prepared,
        changed,
        origin=assessed.origin,
        episodes=assessed.episodes,
        assessments=assessed.assessments,
    )
    readings = StructuralReadings.bind(
        changed, origin=coded.origin, readings={changed.details[0].id: RelationFact(claim=claim.id)}
    )
    with pytest.raises(ValueError, match="directly stated"):
        profile_interview_structure(protocol, raw, person, changed, assessments, readings)


def test_two_disconnected_linked_groups_and_one_isolated_node():
    from storymodel.interview_structure import StructuralEdge, _components

    edges = [
        StructuralEdge(detail=str(i), source=x, target=y, kind="causal", claim="r")
        for i, (x, y) in enumerate((("b", "a"), ("d", "c"), ("a", "b")))
    ]
    assert _components(set("abcde"), edges) == (("a", "b"), ("c", "d"), ("e",))


def test_nonsituational_perception_is_an_affirmative_content_reading():
    first = next(r for r in JVM["input"] if r["kind"] == "perceptual")
    protocol, raw, person, account, assessed, _ = scenario(
        [first, dict(first, id="second", unit="second-response")]
    )
    event = account.events[0]
    grouped = account.model_copy(
        update={"details": tuple(d.model_copy(update={"event": event.id}) for d in account.details)}
    )
    bound = InterviewAssessments.bind(
        prepare_interview(protocol, raw, person),
        grouped,
        origin=assessed.origin,
        episodes=assessed.episodes,
        assessments=assessed.assessments,
    )

    def observe(reading):
        coded = StructuralReadings.bind(
            grouped, origin="human reading", readings={d.id: reading for d in grouped.details}
        )
        return profile_interview_structure(protocol, raw, person, grouped, bound, coded)

    situational = observe(PerceptualFact(modality="visual", situation=event.id))
    nonsituational = observe(PerceptualFact(modality="visual", situation=None))
    unavailable = observe(Unassessed(reason="content unknown"))
    assert situational.perceptual["visual"].situations == (event.id,)
    assert nonsituational.perceptual["visual"].units == tuple(
        sorted(d.unit for d in grouped.details)
    )
    assert not nonsituational.unassessed
    assert not unavailable.perceptual and len(unavailable.unassessed) == 2
