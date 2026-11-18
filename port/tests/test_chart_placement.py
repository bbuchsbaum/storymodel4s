import json

import pytest
from test_interview_chart_projection import inputs

from storymodel.accounts import make_account
from storymodel.chart_evidence import AccountCharts, ChartAlignment, ChartObservation
from storymodel.chart_placement import place_chart_concept
from storymodel.cli import main
from storymodel.model import Document, Span, Support, Unit
from storymodel.proposition import (
    Concept,
    ConceptKind,
    EmbeddedProposition,
    EmbeddingKind,
    NodeTarget,
    ParticipantRole,
    PropositionChart,
    PropositionRelation,
    RoleAssignment,
    SourceRole,
    UnknownTarget,
)
from storymodel.serialization import digest


def specimen(text, edges, *, extra=(), omit=(), roles=()):
    doc = Document.create("D", "recall", text)

    def support(start, end):
        return Support(document=doc.id, spans=(Span(start=start, end=end),))

    whole = support(0, len(text.encode("utf-16-le")) // 2)
    unit = Unit(kind="recall", support=whole)
    account = make_account((doc,), units=(unit,), export_permission="allowed")
    keys = "ABCXY"
    chart = PropositionChart(
        focus="A",
        concepts={k: Concept(lemma=k, kind=ConceptKind.PREDICATE) for k in keys},
        embedded=tuple(
            EmbeddedProposition(container=a, kind=EmbeddingKind(kind), content=b)
            for a, kind, b in edges
        ),
        relations=roles,
    )
    aligns = []
    for key in keys:
        if key in text and key not in omit:
            lo = len(text[: text.index(key)].encode("utf-16-le")) // 2
            aligns.append(ChartAlignment(target=(key,), support=support(lo, lo + 1)))
    aligns.extend(ChartAlignment(target=nodes, support=support(lo, hi)) for nodes, lo, hi in extra)
    obs = ChartObservation(
        owner=unit.id,
        support=(whole,),
        chart=chart,
        alignments=tuple(aligns),
        producer="synthetic",
        receipt_sha256="0" * 64,
    )
    inv = AccountCharts(account_sha256=digest(account.model_dump(mode="json")), observations=(obs,))
    return account, inv, obs.id


def test_recorded_want_content_has_desire_step_and_cli_replays(tmp_path):
    _, _, graph, _, replay, _ = inputs()
    obs = next(o for o in replay.charts.observations if o.chart.embedded)
    result = place_chart_concept(graph, replay.charts, obs.id, "g")
    assert result.result.status == "placed"
    (step,) = result.result.steps
    assert step.embedding.kind == EmbeddingKind.DESIRE and step.holders.nodes == ("b",)
    assert step.anchors[0].spans == (Span(start=8, end=13),)
    assert result.result.anchors[0].spans == (Span(start=17, end=19),)
    assert place_chart_concept(graph, replay.charts, obs.id, "w").result.steps == ()
    for name, model in (("graph", graph), ("charts", replay.charts)):
        (tmp_path / name).write_text(model.model_dump_json())
    args = [str(tmp_path / "graph"), str(tmp_path / "charts"), obs.id, "g"]
    saved = tmp_path / "saved"
    assert main(["place-chart-concept", *args, "--output", str(saved)]) == 0
    assert json.loads(saved.read_bytes()) == result.model_dump(mode="json")
    assert main(["verify-chart-placement", *args, str(saved)]) == 0
    assert main(["verify-chart-placement", *args[:-1], "w", str(saved)]) == 2
    denied = graph.model_copy(update={"export_permission": "denied"})
    (tmp_path / "graph").write_text(denied.model_dump_json())
    assert (
        main(
            [
                "place-chart-concept",
                args[0],
                str(tmp_path / "missing"),
                obs.id,
                "g",
                "--output",
                str(tmp_path / "denied"),
            ]
        )
        == 2
    )
    assert not (tmp_path / "denied").exists()


@pytest.mark.parametrize(
    ("edges", "reason", "at"),
    [
        ([("A", "speech", "B"), ("C", "belief", "B")], "ambiguous-embedding", "B"),
        ([("A", "speech", "B"), ("B", "belief", "A")], "cyclic-embedding", "A"),
        ([("A", "unknown", "B")], "unknown-embedding-kind", "A"),
    ],
)
def test_graph_refusals_keep_the_offending_node(edges, reason, at):
    args = specimen("A B C", edges)
    result = place_chart_concept(*args, "B").result
    assert (result.status, result.reason, result.at) == ("refused", reason, at)
    assert result.alternatives


def test_quotation_matching_and_nesting_preserve_evidence_order():
    edges = [("A", "speech", "B"), ("B", "belief", "C")]
    args = specimen("😀 A “B C”", edges)
    steps = place_chart_concept(*args, "C").result.steps
    assert [s.embedding.kind for s in steps] == [EmbeddingKind.SPEECH, EmbeddingKind.BELIEF]
    assert [s.quotation for s in steps] == [Span(start=5, end=10), None]
    args = specimen("A “B C”", [("A", "belief", "B"), ("B", "hypothetical", "C")])
    steps = place_chart_concept(*args, "C").result.steps
    assert [s.basis for s in steps] == ["embedding", "quotation", "embedding"]
    assert steps[1].holder_status == "unassessed" and steps[2].holders is None


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("“A” “B”", "incompatible-quotations"),
        ("A ““B””", "ambiguous-quoted-speech"),
        ("A “B", "unreadable-quotations"),
    ],
)
def test_incompatible_or_undecidable_quotes_never_default_to_narration(text, reason):
    result = place_chart_concept(*specimen(text, [("A", "speech", "B")]), "B").result
    assert result.status == "refused" and result.reason == reason


def test_missing_and_discontinuous_anchors_and_specific_over_joint_markers():
    empty = place_chart_concept(*specimen("“B”", [], omit=("B",)), "B").result
    assert empty.reason == "missing-alignment"
    args = specimen("“A” B", [], extra=((("A", "B"), 4, 5),))
    assert place_chart_concept(*args, "A").result.steps[0].quotation == Span(start=0, end=3)
    args = specimen("A “X” B", [], extra=((("A",), 6, 7),))
    path = place_chart_concept(*args, "A").result
    assert path.steps == () and len(path.anchors) == 2
    args = specimen("“A” B", [], extra=((("A",), 4, 5),))
    assert place_chart_concept(*args, "A").result.reason == "straddling-quotation"


def test_one_unresolved_holder_filler_survives_beside_a_candidate():
    def role(target):
        return PropositionRelation(
            from_id="A",
            to=target,
            role=RoleAssignment(source=SourceRole.named("agent"), normalized=ParticipantRole.AGENT),
        )

    args = specimen(
        "A B X", [("A", "speech", "B")], roles=(role(NodeTarget(id="X")), role(UnknownTarget()))
    )
    (step,) = place_chart_concept(*args, "B").result.steps
    assert step.holders.nodes == ("X",) and step.holders.unresolved_fillers == 1
    account, inv, obs = args
    with pytest.raises(ValueError, match="different account"):
        place_chart_concept(account, inv.model_copy(update={"account_sha256": "0" * 64}), obs, "B")
    with pytest.raises(ValueError, match="unknown concept"):
        place_chart_concept(*args, "absent")


def test_deeply_nested_content_is_iterative_and_an_unrelated_cycle_is_local():
    account, _, _ = specimen("A B", [])
    unit = account.units[0]
    support = unit.support
    nodes = tuple(f"p{i}" for i in range(1101))
    edges = tuple(
        EmbeddedProposition(container=a, kind=EmbeddingKind.MEMORY, content=b)
        for a, b in zip(nodes, nodes[1:], strict=False)
    )
    loop = tuple(
        EmbeddedProposition(container=a, kind=EmbeddingKind.BELIEF, content=b)
        for a, b in (("x", "y"), ("y", "x"))
    )
    chart = PropositionChart(
        focus=nodes[0],
        concepts={n: Concept(kind=ConceptKind.PREDICATE, lemma=n) for n in (*nodes, "x", "y")},
        embedded=(*edges, *loop),
    )
    obs = ChartObservation(
        owner=unit.id,
        support=(support,),
        receipt_sha256="0" * 64,
        producer="abstract chain",
        chart=chart,
        alignments=(ChartAlignment(target=nodes, support=support),),
    )
    inv = AccountCharts(account_sha256=digest(account.model_dump(mode="json")), observations=(obs,))
    path = place_chart_concept(account, inv, obs.id, nodes[-1]).result
    assert tuple(s.embedding for s in path.steps) == edges
    assert all(s.holders.nodes == () and s.holders.unresolved_fillers == 0 for s in path.steps)


def test_pinned_jvm_graph_paths_refusals_and_nested_quote_crossing():
    from pathlib import Path

    from storymodel.quotation import enclosing_quotations, scan_quotations

    ref = json.loads(
        (Path(__file__).parents[1] / "evidence/chart-placement/results.json").read_bytes()
    )
    cases = ref["heldChain"]
    # A/B/C are local labels for say/think/content. Scala heldChain walks toward
    # the root; the returned proposal orders frames from root to content.
    names = {"A": "say", "B": "think", "C": "content"}
    args = specimen("A B C", [("A", "speech", "B"), ("B", "belief", "C")])
    steps = place_chart_concept(*args, "C").result.steps
    assert [
        (names[s.embedding.container], s.embedding.kind.value, names[s.embedding.content])
        for s in reversed(steps)
    ] == [(s["container"], s["kind"].lower(), s["content"]) for s in cases["ordered"]["steps"]]
    ambiguous = place_chart_concept(
        *specimen("A B C", [("A", "speech", "C"), ("B", "belief", "C")]), "C"
    ).result
    assert f"{ambiguous.reason}:{names[ambiguous.at]}" == cases["ambiguous"]["refusal"]
    cyclic = place_chart_concept(
        *specimen("A B", [("A", "speech", "B"), ("B", "belief", "A")]), "B"
    ).result
    cycle_nodes = {"A": "left", "B": "right"}
    assert f"{cyclic.reason}:{cycle_nodes[cyclic.at]}" == cases["cyclic"]["refusal"]

    def spans(items):
        return tuple(Span(start=s["start"], end=s["endExclusive"]) for s in items)

    nested = ref["quotation"]["nested"]
    scanned = scan_quotations(nested["text"])
    assert scanned == spans(nested["spans"])
    ordinary = nested["ordinaryNested"]
    assert enclosing_quotations(scanned, spans([ordinary["span"]])) == spans(
        ordinary["containment"]["enclosing"]
    )
    crossing = nested["innerBoundaryCrossing"]
    assert spans(crossing["containment"]["enclosing"]) == (scanned[0],)
    assert enclosing_quotations(scanned, spans([crossing["span"]])) == scanned[1]
    split = ref["quotation"]["utf16Split"]
    (invalid,) = spans([split["span"]])
    assert split["startCutsSurrogatePair"] is True
    with pytest.raises(ValueError, match="surrogate pair"):
        place_chart_concept(
            *specimen(split["text"], [], extra=((("B",), invalid.start, invalid.end),)), "B"
        )
