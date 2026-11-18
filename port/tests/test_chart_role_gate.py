"""Make the graph role gate distinguish swaps from shared, repeated and missing labels."""

import pytest

from storymodel.accounts import make_account
from storymodel.chart_evidence import AccountCharts, ChartEvidence, project_situation_charts
from storymodel.local_evidence import LocalEvidenceSpec, RecallSelection, derive_local_evidence
from storymodel.local_reference import LocalReferenceSpec, local_reference
from storymodel.model import Context, Document, Entity, Event, Participation, Span, Support, Unit
from storymodel.structural import StructuralProgram


def accounts(source_roles, recall_roles, *, predicates=("PP", "PP")):
    def graph(side, predicate, roles):
        doc = Document.create("edition" if side == "source" else "session", side, "AA")
        evidence = (Support(document=doc.id, spans=(Span(start=0, end=2),)),)
        root = Context(side=side, kind="narrated")
        entities = {label: Entity.create(doc.id, label, evidence) for _, label in roles}
        event = Event(
            side=side,
            predicate=predicate,
            context=root.id,
            evidence=evidence,
            participants=tuple(
                Participation(role=role, entity=entities[label].id, evidence=evidence)
                for role, label in roles
            ),
        )
        units = (Unit(kind="recall", support=evidence[0]),) if side == "recall" else ()
        return make_account((doc,), events=(event,), entities=entities.values(), units=units)

    return graph("source", predicates[0], source_roles), graph(
        "recall", predicates[1], recall_roles
    )


def recipe(recall, version="v4", **kwargs):
    return LocalEvidenceSpec(
        schema_version=f"storymodel.local-evidence-spec/{version}",
        units=(RecallSelection(unit=recall.units[0].id),),
        **kwargs,
    )


def gate(source, recall, spec):
    evidence = derive_local_evidence(source, recall, spec)
    cell = next(c for c in evidence.cells if c.target == source.events[0].id)
    (member,) = cell.gate_members
    assert member.facets == cell.state.facets
    return member, cell, evidence


A = ("agent", "AA")
B = ("patient", "BB")
SWAP = (("agent", "BB"), ("patient", "AA"))


@pytest.mark.parametrize(
    "roles",
    [
        (("agent", "AA"), ("patient", "AA")),
        (("agent", "Red Smith"), ("patient", "Blue Smith")),
    ],
)
def test_identical_graphs_with_shared_roles_or_words_never_supply_exchange(roles):
    source, recall = accounts(roles, roles)
    member, cell, evidence = gate(source, recall, recipe(recall))
    assert (
        member.role_exchange.status == "no-exchange" and not member.role_exchange.agent_to_patient
    )
    assert cell.state.kind == "source" and evidence.schema_version == "storymodel.local-evidence/v4"
    old, legacy, _ = gate(source, recall, recipe(recall, "v1"))
    assert legacy.state.facets == ("role-reversal",)
    assert "role_exchange" not in old.model_dump(mode="json")


@pytest.mark.parametrize(
    "source_roles, recall_roles,predicates, status,forward,backward",
    [
        ((A, B), SWAP, ("PP", "pp"), "exchanged", ("aa",), ("bb",)),
        ((A, B), (("agent", "CC"), ("patient", "AA")), ("PP", "PP"), "no-exchange", ("aa",), ()),
        ((A, B), (("patient", "AA"),), ("PP", "PP"), "incomplete-roles", ("aa",), ()),
        ((A, B), SWAP, ("turn-on", "turn-off"), "different-predicate", (), ()),
        (
            (A, B, ("agent", "CC"), ("patient", "DD")),
            ((*SWAP, ("agent", "CC"), ("patient", "DD"))),
            ("PP", "PP"),
            "exchanged",
            ("aa",),
            ("bb",),
        ),
        (
            (("agent", "Red Smith"), ("patient", "Blue Gray")),
            (("agent", "Gray"), ("patient", "Smith")),
            ("PP", "PP"),
            "no-exchange",
            (),
            (),
        ),
    ],
)
def test_directional_whole_labels_and_predicate_are_required(
    source_roles, recall_roles, predicates, status, forward, backward
):
    source, recall = accounts(source_roles, recall_roles, predicates=predicates)
    member, cell, _ = gate(source, recall, recipe(recall))
    witness = member.role_exchange
    assert (witness.status, witness.agent_to_patient, witness.patient_to_agent) == (
        status,
        forward,
        backward,
    )
    assert ("role-reversal" in cell.state.facets) == (status == "exchanged")


def test_missing_predicate_and_structural_chart_fallback_have_separate_receipts():
    source, recall = accounts((A, B), SWAP)
    source_charts = project_situation_charts(source)
    recall_charts = project_situation_charts(recall)
    for records, expected in [
        (source_charts, None),
        (AccountCharts(account_sha256=source_charts.account_sha256, observations=()), "exchanged"),
    ]:
        spec = recipe(
            recall,
            charts=ChartEvidence(source=records, recall=recall_charts),
            structural=StructuralProgram(rounds=1),
        )
        member, cell, _ = gate(source, recall, spec)
        assert (member.role_exchange.status if member.role_exchange else None) == expected
        assert cell.state.facets == ("role-reversal",)
        assert bool(cell.chart.compared) == (expected is None)
    text_only = LocalEvidenceSpec(
        schema_version="storymodel.local-evidence-spec/v4",
        units=(
            RecallSelection(
                unit=recall.units[0].id, content="text-only", targets=(source.events[0].id,)
            ),
        ),
    )
    assert gate(source, recall, text_only)[0].role_exchange.status == "missing-predicate"
    with pytest.raises(ValueError, match="requires chart evidence"):
        recipe(recall, structural=StructuralProgram(rounds=1))


def test_local_reference_uses_the_same_graph_witness():
    source, recall = accounts((A, B), SWAP)
    spec = recipe(recall)
    reference = local_reference(source, recall, LocalReferenceSpec(evidence=spec, level=0))
    # The local-only comparison runs without transition costs.
    cell = next(c for c in reference.cells if c.target == source.events[0].id)
    assert cell.gate_members[0].role_exchange.agent_to_patient == ("aa",)
    assert cell.state.kind == "distorted" and cell.state.facets == ("role-reversal",)


def test_full_predicate_also_controls_graph_polarity_and_scene_engagement():
    from test_local_evidence import rich

    source = rich("source", "AA", (), (("turn-on", 0, 2, "positive", "asserted", (A, B)),))
    recall = rich(
        "recall",
        "AA",
        (("recall", 0, 2, None),),
        (("turn-off", 0, 2, "negative", "asserted", (A, B)),),
    )
    for version, expected in (("v1", ("polarity",)), ("v4", ())):
        result = derive_local_evidence(source, recall, recipe(recall, version))
        (cell,) = result.cells
        (member,) = cell.gate_members
        assert member.facets == expected and member.engaged == bool(expected)
