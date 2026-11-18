import hashlib
import json
from pathlib import Path

import pytest

from storymodel.interview import prepare_interview
from storymodel.interview_induction import EpisodeReadings, UnitReading
from storymodel.interview_projection import project_interview_details
from storymodel.interview_protocol import InterviewProtocol, InterviewTurn
from storymodel.interview_routing import route_interview_details
from storymodel.interview_structure import profile_interview_structure
from storymodel.model import (
    Entity,
    Event,
    Inventory,
    Participation,
    Relation,
    Span,
    State,
    Support,
    text_support,
)
from storymodel.rich_account import Circumstance, RichAccount, upgrade_account


def setup(lines=("AA",), *, grant="allowed"):
    raw = "\n".join(lines).encode()
    offset = 0
    turns = []
    for i, line in enumerate(lines):
        end = offset + len(line.encode("utf-16-le")) // 2
        turns.append(InterviewTurn(id=str(i), speaker="P", spans=(Span(start=offset, end=end),)))
        offset = end + 1
    p = InterviewProtocol(
        key="abstract",
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        turns=tuple(turns),
        speakers={"P": "participant", "Q": "participant"},
        export_permission=grant,
    )
    prepared = prepare_interview(p, raw, "P")
    return (p, raw, "P"), prepared, upgrade_account(prepared.account)


def enriched(graph, **kwargs):
    return RichAccount.model_validate(graph.model_copy(update=kwargs))


def event(g, label, *evidence, roles=()):
    return Event(
        side="recall",
        context=g.contexts[0].id,
        predicate=label,
        evidence=evidence,
        participants=roles,
    )


def test_jvm_graph_fact_counts_and_empty_sketch_correction():
    cases = json.loads(
        (Path(__file__).parents[1] / "evidence/interview-projection/results.json").read_bytes()
    )["cases"]
    populated, empty, anchors = cases
    args, _, g = setup((populated["input"]["token"],))
    s = g.units[0].support
    people = [Entity.create(g.documents[0].id, label, (s,)) for label in ["P0", "L0"]]
    roles = tuple(
        Participation(entity=e.id, role=role, evidence=(s,))
        for e, role in zip(people, ["agent", "location"], strict=True)
    )
    e = event(g, populated["input"]["predicate"], s, roles=roles)
    time = Circumstance(situation=e.id, kind="time", label="K0", evidence=(s,))
    projected = project_interview_details(
        *args, enriched(g, events=(e,), entities=tuple(people), circumstances=(time,))
    )
    kinds = {
        "event-occurrence": "event",
        "participant-Agent": "participant",
        "spatial": "spatial",
        "temporal": "temporal",
    }
    oracle = populated["output"]["details"]
    assert sorted(d.kind for d in projected.account.details) == sorted(
        kinds[row["kind"]] for row in oracle
    )
    for row in oracle:
        detail = next(d for d in projected.account.details if d.kind == kinds[row["kind"]])
        assert [(x.start, x.end) for x in detail.support.spans] == [
            (v["start"], v["endExclusive"]) for v in row["evidenceSpans"]
        ]
        assert projected.weights.details[detail.id].count_mass == row["countMass"] == 1
    args, prep, _ = setup((empty["input"]["token"],))
    result = project_interview_details(*args, prep.account)
    assert empty["output"]["detailCount"] == 1
    assert empty["output"]["details"][0]["kind"] == "attribute-Statement"
    assert result.account.details == () and result.account.inventories[0].status == "search-limited"
    # The third JVM input supplies place/time labels outside a checked situation graph.
    assert anchors["input"]["predicate"] is None and anchors["output"]["detailCount"] == 2
    args, prep, g = setup((anchors["input"]["token"],))
    (unit,) = prep.units
    ep = EpisodeReadings.bind(
        prep,
        origin="JVM supplied sketch",
        cue="",
        units={
            unit.unit: UnitReading(
                function="episodic-assertion",
                locations=tuple(anchors["input"]["locations"]),
                times=tuple(anchors["input"]["times"]),
            )
        },
    )
    exact = project_interview_details(*args, g, unit_readings=ep)
    assert exact.account.details == ()
    assert [(r.source[-1], r.outcome) for r in exact.facts] == [
        ("L1", "no-unique-quote"),
        ("K1", "no-unique-quote"),
    ]


def test_claim_specific_utf16_quotes_and_directed_relation_flow_through_scores():
    args, prep, g = setup(("😀 AA BB", "CC"))
    original = text_support(g.units[0].support)

    def cut(a, b):
        return Support(document=original.document, spans=(Span(start=a, end=b),))

    actor = Entity.create(g.documents[0].id, "AA", (cut(3, 5),))
    role = Participation(entity=actor.id, role="agent", evidence=(cut(3, 5),))
    e = event(g, "act", original, roles=(role,))
    other = event(g, "finish", g.units[1].support)
    time = Circumstance(situation=e.id, kind="time", label="B", evidence=(cut(6, 8),))
    relation = Relation(
        kind="causes",
        source=e.id,
        target=other.id,
        context=e.context,
        evidence=(g.units[1].support,),
    )
    projected = project_interview_details(
        *args,
        enriched(
            g, entities=(actor,), events=(other, e), circumstances=(time,), relations=(relation,)
        ),
    )
    by_kind = {d.kind: d for d in projected.account.details}
    assert by_kind["participant"].support == cut(3, 5) and by_kind["participant"].content == "AA"
    assert by_kind["temporal"].support == cut(6, 8) and by_kind["temporal"].event == e.id
    ep = EpisodeReadings.bind(
        prep,
        origin="fixture",
        cue="",
        units={u.unit: UnitReading(function="episodic-assertion") for u in prep.units},
    )
    (branch,) = route_interview_details(*args, projected.account, ep, projected.weights).hypotheses
    assert branch.scores.pooled.resolution.total_mass == 5
    assert branch.scores.pooled.expected["internal-time"].point == pytest.approx(0.85)
    profile = profile_interview_structure(
        *args, projected.account, branch.assessments, projected.structure
    )
    (edge,) = profile.edges
    assert (edge.source, edge.target, edge.claim) == (e.id, other.id, relation.id)
    assert all(inv.status == "search-limited" for inv in projected.account.inventories)


def test_collision_withholds_both_facts_and_keeps_independently_owned_child():
    args, _, g = setup(("AA BB", "CC"))
    s, t = (u.support for u in g.units)
    a = event(g, "one", s)
    b = event(g, "two", s)
    wide = event(g, "wide", s, t)
    anchor = Circumstance(situation=wide.id, kind="time", label="C", evidence=(t,))
    projected = project_interview_details(
        *args, enriched(g, events=(a, b, wide), circumstances=(anchor,))
    )
    receipts = {r.source: r for r in projected.facts}
    assert all(receipts["event", k.id].outcome == "indistinguishable" for k in [a, b])
    assert receipts["event", wide.id].outcome == "outside-response"
    (detail,) = projected.account.details
    assert detail.kind == "temporal" and detail.unit == g.units[1].id and detail.event == wide.id
    assert receipts["circumstance", anchor.id].detail == detail.id


def test_state_and_manner_have_known_attribute_facets_and_preserve_missing_search():
    args, _, g = setup(("AA BB",))
    s = text_support(g.units[0].support)
    st = State(
        side="recall", context=g.contexts[0].id, predicate="p", polarity="negative", evidence=(s,)
    )
    manner = Circumstance(
        situation=st.id,
        kind="manner",
        label="m",
        evidence=(Support(document=s.document, spans=(Span(start=3, end=5),)),),
    )
    result = project_interview_details(*args, enriched(g, states=(st,), circumstances=(manner,)))
    assert len(result.account.details) == 2 and all(
        d.kind == "attribute" and d.event == st.id for d in result.account.details
    )
    assert all(w.facets == {"other": 1} for w in result.weights.details.values())
    assert result.account.states[0].polarity == "negative"


def test_completed_empty_inventory_and_existing_details_are_preserved_or_refused():
    args, _, g = setup()
    s = g.units[0].support
    e = event(g, "p", s)
    graph = enriched(g, events=(e,))
    original = project_interview_details(*args, graph)
    with pytest.raises(ValueError, match="before detail admission"):
        project_interview_details(*args, original.account)
    inv = Inventory(unit=g.units[0].id, status="completed", reason="supplied exhaustive coding")
    result = project_interview_details(*args, enriched(graph, inventories=(inv,)))
    assert result.account.inventories == (inv,) and result.account.details == ()
    assert result.facts[0].outcome == "prior-inventory"
    with pytest.raises(ValueError, match="selected units"):
        project_interview_details(args[0], args[1], "Q", graph)


def test_account_and_weight_grants_follow_both_inputs():
    args, _, g = setup(grant="denied")
    r = project_interview_details(*args, enriched(g, export_permission="allowed"))
    assert r.account.export_permission == r.weights.export_permission == "denied"


def test_predicate_free_unit_reading_requires_a_unique_literal_anchor():
    args, prep, g = setup(("😀 L1 K1", "AA AA AA", "BB"))
    labels = [(("L1",), ("K1",)), (("AA AA",), ("ABSENT",)), (("B",), ("BB",))]
    units = {
        u.unit: UnitReading(function="episodic-assertion", locations=places, times=times)
        for u, (places, times) in zip(prep.units, labels, strict=True)
    }
    ep = EpisodeReadings.bind(prep, origin="supplied place/time readings", cue="", units=units)
    projected = project_interview_details(*args, g, unit_readings=ep)
    by_content = {d.content: d for d in projected.account.details}
    assert set(by_content) == {"L1", "K1", "BB"} and all(
        d.event is None for d in by_content.values()
    )
    assert by_content["L1"].support.spans == (Span(start=3, end=5),)
    result = {r.source[-1]: r.outcome for r in projected.facts}
    assert result == {
        "L1": "projected",
        "K1": "projected",
        "AA AA": "no-unique-quote",
        "ABSENT": "no-unique-quote",
        "B": "no-unique-quote",
        "BB": "projected",
    }
    assert projected.account.export_permission == projected.weights.export_permission == "denied"
    assert projected.unit_readings_sha256 in projected.account.recipe.input_sha256
    witness = json.loads(
        (Path(__file__).parents[1] / "evidence/interview-projection/results.json").read_bytes()
    )["cases"][2]
    assert set(witness["input"]["locations"] + witness["input"]["times"]) == {"L1", "K1"}
    assert sorted(d.kind for d in by_content.values() if d.unit == prep.units[0].unit) == sorted(
        r["kind"] for r in witness["output"]["details"]
    )
    (branch,) = route_interview_details(*args, projected.account, ep, projected.weights).hypotheses
    assert branch.scores.pooled.coverage.observed == 3


def test_unit_anchor_already_represented_by_graph_is_counted_once():
    args, prep, g = setup(("AA BB",))
    u = g.units[0]
    e = event(g, "act", u.support)
    c = Circumstance(situation=e.id, kind="time", label="BB", evidence=(u.support,))
    ep = EpisodeReadings.bind(
        prep,
        origin="unit coding",
        cue="",
        units={u.id: UnitReading(function="summary", times=("BB",))},
    )
    projected = project_interview_details(
        *args, enriched(g, events=(e,), circumstances=(c,)), unit_readings=ep
    )
    assert [r.outcome for r in projected.facts if r.source[0] == "unit-time"] == [
        "already-in-graph"
    ]
    assert sum(d.kind == "temporal" for d in projected.account.details) == 1
    with pytest.raises(ValueError, match="another prepared interview"):
        project_interview_details(
            *args, g, unit_readings=ep.model_copy(update={"interview_sha256": "0" * 64})
        )


def test_replay_and_export_grants_on_installed_entry_point(tmp_path):
    from storymodel.cli import main

    args, prep, g = setup(("AA",))
    p, raw, _ = args
    ep = EpisodeReadings.bind(
        prep,
        origin="unit coding",
        cue="",
        units={g.units[0].id: UnitReading(function="summary", times=("AA",))},
        export_permission="allowed",
    )
    for name, item in (("protocol", p), ("graph", g), ("readings", ep)):
        (tmp_path / name).write_text(item.model_dump_json())
    (tmp_path / "raw").write_bytes(raw)
    cli = [
        str(tmp_path / "protocol"),
        str(tmp_path / "raw"),
        "P",
        str(tmp_path / "graph"),
        "--unit-readings",
        str(tmp_path / "readings"),
    ]
    saved = tmp_path / "saved"
    assert main(["project-interview-details", *cli, "--output", str(saved)]) == 0
    assert main(["verify-interview-projection", *cli, str(saved)]) == 0
    output = json.loads(saved.read_bytes())
    for part in ("weights", "account", "structure"):
        file = tmp_path / part
        assert main(["project-interview-details", *cli, "--part", part, "--output", str(file)]) == 0
        assert json.loads(file.read_bytes()) == output[part]
    output["facts"] = []
    saved.write_text(json.dumps(output))
    assert main(["verify-interview-projection", *cli, str(saved)]) != 0
    (tmp_path / "readings").write_text(
        ep.model_copy(update={"export_permission": "denied"}).model_dump_json()
    )
    assert main(["project-interview-details", *cli, "--output", str(tmp_path / "denied")]) != 0
    assert not (tmp_path / "denied").exists()


def test_optional_literal_alias_cannot_displace_an_admitted_graph_occurrence():
    args, prep, g = setup(("AA BB",))
    u = g.units[0]
    e = event(g, "act", u.support)
    anchor = Support(document=text_support(u.support).document, spans=(Span(start=3, end=5),))
    c = Circumstance(situation=e.id, kind="time", label="time-code", evidence=(anchor,))
    graph = enriched(g, events=(e,), circumstances=(c,))
    ep = EpisodeReadings.bind(
        prep,
        origin="unit coding",
        cue="",
        units={u.id: UnitReading(function="summary", times=("BB",))},
    )
    before = project_interview_details(*args, graph)
    after = project_interview_details(*args, graph, unit_readings=ep)
    assert after.account.details == before.account.details
    assert {r.source[0]: r.outcome for r in after.facts} == {
        "event": "projected",
        "circumstance": "projected",
        "unit-time": "already-in-graph",
    }


def test_experience_projection_preserves_holder_and_changes_facets_once(tmp_path):
    from storymodel.cli import main

    args, prep, g = setup(("😀 AA BB CC",))
    doc = g.documents[0].id

    def quote(a, b):
        return Support(document=doc, spans=(Span(start=a, end=b),))

    # Both claims are narrated by P. Their experiencer is a different named mention.
    who = Entity.create(doc, "other", (quote(3, 5),))
    role = Participation(entity=who.id, role="experiencer", evidence=who.evidence)
    perception = event(g, "hear", quote(3, 8), roles=(role,))
    belief = State(
        side="recall",
        context=perception.context,
        predicate="believe",
        participants=(role,),
        evidence=(quote(3, 5), quote(9, 11)),
        polarity="positive",
        modality="asserted",
    )
    graph = enriched(g, events=(perception,), states=(belief,), entities=(who,))
    old = project_interview_details(*args, graph)
    out = project_interview_details(*args, graph, experience_predicates=True)
    # The indistinguishable role citations are withheld in both methods.
    assert sorted(d.kind for d in old.account.details) == ["attribute", "event"]
    assert sorted(d.kind for d in out.account.details) == ["mental", "perceptual"]
    assert sum(w.count_mass for w in out.weights.details.values()) == 2
    receipts = {r.detail: r.source for r in out.facts if r.detail}
    for d in out.account.details:
        assert receipts[d.id] == ("experience", d.event, who.id)
    assert {d.kind: d.content for d in out.account.details} == {
        "mental": "AA … CC",
        "perceptual": "AA BB",
    }
    ep = EpisodeReadings.bind(
        prep,
        origin="fixture",
        cue="",
        units={prep.units[0].unit: UnitReading(function="episodic-assertion")},
    )
    (branch,) = route_interview_details(*args, out.account, ep, out.weights).hypotheses
    scores = branch.scores.pooled
    assert scores.expected["internal-perceptual"].point == pytest.approx(0.85)
    assert scores.expected["internal-thought-emotion"].point == pytest.approx(0.85)
    profile = profile_interview_structure(*args, out.account, branch.assessments, out.structure)
    assert profile.perceptual["auditory"].situations == (perception.id,)
    assert profile.mental["belief"].units == (prep.units[0].unit,)

    p, raw, participant = args
    for name, obj in (("protocol", p), ("graph", graph)):
        (tmp_path / name).write_text(obj.model_dump_json())
    (tmp_path / "raw").write_bytes(raw)
    cli = [str(tmp_path / "protocol"), str(tmp_path / "raw"), participant, str(tmp_path / "graph")]
    saved = str(tmp_path / "saved")
    assert (
        main(["project-interview-details", *cli, "--experience-predicates", "--output", saved]) == 0
    )
    assert json.loads(Path(saved).read_bytes()) == out.model_dump(mode="json")
    assert main(["verify-interview-projection", *cli, "--experience-predicates", saved]) == 0
    assert main(["verify-interview-projection", *cli, saved]) != 0


@pytest.mark.parametrize(
    "case",
    [
        "no-holder",
        "agent",
        "two-holders",
        "unlisted",
        "reported",
        "negative",
        "unknown",
        "possible",
        "cross-response",
    ],
)
def test_experience_requires_supported_predicate_and_single_narrated_holder(case):
    from storymodel.model import Context

    args, _, g = setup(("hear", "BB"))
    a, b = (u.support for u in g.units)
    other = Entity.create(g.documents[0].id, "Q", (a,))
    also = Entity.create(g.documents[0].id, "R", (a,))
    role = Participation(
        entity=other.id, role="agent" if case == "agent" else "experiencer", evidence=(a,)
    )
    roles = () if case == "no-holder" else (role,)
    if case == "two-holders":
        roles += (Participation(entity=also.id, role="experiencer", evidence=(a,)),)
    contexts = g.contexts
    if case == "reported":
        contexts += (Context(side="recall", kind="reported", parent=contexts[0].id, evidence=(a,)),)
    state = State(
        side="recall",
        context=contexts[-1].id,
        predicate="overhearer" if case == "unlisted" else "hear",
        evidence=(a, b) if case == "cross-response" else (a,),
        participants=roles,
        polarity=case if case in {"negative", "unknown"} else "positive",
        modality="possible" if case == "possible" else "asserted",
    )
    graph = enriched(g, states=(state,), contexts=contexts, entities=(other, also))
    out = project_interview_details(*args, graph, experience_predicates=True)
    assert not {d.kind for d in out.account.details} & {"mental", "perceptual"}
    if case == "cross-response":
        (receipt,) = (r for r in out.facts if r.source[0] == "experience")
        assert receipt.outcome == "outside-response"
    else:
        (ordinary,) = (d for d in out.account.details if d.kind == "attribute")
        assert ordinary.event == state.id
