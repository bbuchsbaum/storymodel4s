"""Adverse chart readings use abstract concept labels and exact participant spans."""

from hashlib import sha256

import pytest

from storymodel.chart_evidence import AccountCharts, ChartAlignment, ChartObservation
from storymodel.interview import prepare_interview
from storymodel.interview_projection import project_interview_details
from storymodel.interview_protocol import InterviewProtocol, InterviewTurn
from storymodel.interview_structure import StructuralReadings
from storymodel.model import Span, Support
from storymodel.proposition import (
    Concept,
    ConceptKind,
    EmbeddedProposition,
    EmbeddingKind,
    FrameRef,
    NodeTarget,
    ParticipantRole,
    Polarity,
    PropositionChart,
    PropositionRelation,
    RoleAssignment,
    SourceRole,
    UnknownTarget,
)
from storymodel.serialization import digest


def project(case, kind=EmbeddingKind.BELIEF):
    raw = b"A B C D"
    protocol = InterviewProtocol(
        key="chart",
        raw_sha256=sha256(raw).hexdigest(),
        speakers={"P": "participant"},
        turns=(InterviewTurn(id="u", speaker="P", spans=(Span(start=0, end=7),)),),
    )
    account = prepare_interview(protocol, raw, "P").account
    unit = account.units[0]
    nodes = {
        k: Concept(lemma=k, kind=ConceptKind.ENTITY if k in ("b", "d") else ConceptKind.PREDICATE)
        for k in "abcdx"
    }
    role = RoleAssignment(
        source=SourceRole.named("experiencer"), normalized=ParticipantRole.EXPERIENCER
    )
    if case == "unlicensed-agent":
        nodes["a"] = Concept(
            lemma="other",
            kind=ConceptKind.PREDICATE,
            frame=FrameRef(namespace="propbank", id="other-01"),
        )
        role = RoleAssignment(source=SourceRole.numbered(0), normalized=ParticipantRole.AGENT)
    rel = PropositionRelation(from_id="a", role=role, to=NodeTarget(id="b"))
    relations = [rel]
    if case in ("two-holders", "unknown-candidate"):
        relations.append(
            PropositionRelation(
                from_id="a",
                role=role,
                to=NodeTarget(id="d") if case == "two-holders" else UnknownTarget(),
            )
        )
    embedded = [EmbeddedProposition(container="a", kind=kind, content="c")]
    if case == "nested":
        embedded.append(EmbeddedProposition(container="x", kind=EmbeddingKind.SPEECH, content="a"))
    if case == "conditional":
        embedded.append(
            EmbeddedProposition(container="a", kind=EmbeddingKind.HYPOTHETICAL, content="x")
        )
    if case in ("collision", "two-contents"):
        embedded.append(EmbeddedProposition(container="a", kind=kind, content="x"))
    polarity = (
        {}
        if case == "unmarked"
        else {"a": Polarity.NEGATIVE if case == "negative" else Polarity.POSITIVE}
    )
    polarity["c"] = Polarity.NEGATIVE
    chart = PropositionChart(
        focus="x" if case == "nested" else "a",
        concepts=nodes,
        relations=tuple(relations),
        polarity=polarity,
        embedded=tuple(embedded),
    )

    def at(offset):
        return Support(
            document=account.documents[0].id, spans=(Span(start=offset, end=offset + 1),)
        )

    aligns = [
        ChartAlignment(target=(k,), support=at(i))
        for k, i in (("a", 0), ("b", 2), ("c", 4), ("x", 4 if case == "collision" else 6))
        if case != "missing-" + k
    ]
    if case == "role-marker":
        aligns.append(ChartAlignment(target=rel, support=at(6)))
    obs = ChartObservation(
        owner=unit.id,
        support=(unit.support,),
        producer="synthetic",
        receipt_sha256="0" * 64,
        chart=chart,
        alignments=tuple(aligns),
    )
    inv = AccountCharts(
        account_sha256=digest(account.model_dump(mode="json")),
        observations=() if case == "absent" else (obs,),
    )
    return project_interview_details(protocol, raw, "P", account, mental_charts=inv)


@pytest.mark.parametrize(
    ("kind", "state"),
    [
        (EmbeddingKind.BELIEF, "belief"),
        (EmbeddingKind.DESIRE, "desire"),
        (EmbeddingKind.INTENTION, "intention"),
        (EmbeddingKind.MEMORY, "thought"),
    ],
)
def test_attributed_positive_attitude_can_have_negative_content(kind, state):
    out = project("role-marker", kind)
    (detail,) = out.account.details
    (receipt,) = out.facts
    assert receipt.chart_holder == "b" and receipt.source[2:] == ("a", kind, "c")
    assert detail.content == "A … B … C … D"
    assert out.structure.readings[detail.id].state == state
    assert out.weights.details[detail.id].facets == {"thought-emotion": 1}
    if state == "desire":
        with pytest.raises(ValueError, match="requires structural readings v2"):
            StructuralReadings.model_validate(
                out.structure.model_copy(
                    update={"schema_version": "storymodel.interview-structural-readings/v1"}
                )
            )


@pytest.mark.parametrize(
    ("case", "outcome"),
    [
        ("unmarked", "out-of-scope"),
        ("negative", "out-of-scope"),
        ("nested", "out-of-scope"),
        ("conditional", "out-of-scope"),
        ("two-holders", "unresolved-holder"),
        ("unknown-candidate", "unresolved-holder"),
        ("unlicensed-agent", "unresolved-holder"),
        ("missing-a", "missing-alignment"),
        ("missing-b", "missing-alignment"),
        ("missing-c", "missing-alignment"),
        ("collision", "indistinguishable"),
    ],
)
def test_partial_or_conflicting_claim_is_explained(case, outcome):
    out = project(case)
    assert out.facts and {f.outcome for f in out.facts} == {outcome}
    assert not out.account.details and not out.weights.details
    assert out.account.inventories[0].status == "search-limited"


def test_absent_chart_and_two_distinct_grounded_complements():
    absent = project("absent")
    assert not absent.facts and absent.account.inventories[0].status == "not-attempted"
    two = project("two-contents")
    assert {r.source[-1] for r in two.facts if r.outcome == "projected"} == {"c", "x"}
    assert {d.content for d in two.account.details} == {"A … B … C", "A … B … D"}
