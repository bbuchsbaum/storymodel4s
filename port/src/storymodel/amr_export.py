"""Export PENMAN with a checked round trip and an account-bound evidence sidecar."""

from typing import Literal

from pydantic import JsonValue

from ._base import Digest, Model, Name
from ._penman_writer import format_chart
from .amr import _decode_penman
from .chart_evidence import AccountCharts, ChartObservation
from .frame_lexicon import FrameLexicon, starter_lexicon
from .proposition import EmbeddedProposition, NodeTarget, PropositionChart, PropositionRelation
from .rich_account import SupportedAccount
from .serialization import canonical, digest

type ExportPolicy = Literal["strict", "lossy"]


class ChartDifference(Model):
    """A semantic difference in original chart coordinates, with both readings inspectable."""

    field: Literal["focus", "concept", "polarity", "relation", "embedding"]
    node: Name | None
    before: JsonValue
    after: JsonValue


class InexpressibleChart(ValueError):
    """Strict export found these semantic changes when reading the emitted graph."""

    def __init__(self, differences: tuple[ChartDifference, ...]) -> None:
        self.differences = differences
        fields = ", ".join(sorted({d.field for d in differences}))
        super().__init__(f"strict PENMAN export would change {fields}")


class PenmanExport(Model):
    """The graph text, reversible variable map and semantic round-trip comparison."""

    schema_version: Literal["storymodel.penman-export/v1"] = "storymodel.penman-export/v1"
    policy: ExportPolicy
    chart_sha256: Digest
    lexicon_sha256: Digest
    penman: str
    variables: dict[Name, Name]
    differences: tuple[ChartDifference, ...]


def _compare(
    original: PropositionChart, restored: PropositionChart, variables: dict[str, str]
) -> tuple[ChartDifference, ...]:
    names = {variable: node for node, variable in variables.items()}
    if (
        variables.keys() != original.concepts.keys()
        or len(names) != len(variables)
        or names.keys() != restored.concepts.keys()
    ):
        raise ValueError("emitted PENMAN does not represent exactly the chart nodes")
    changes = []
    focus = names[restored.focus] if restored.focus is not None else None
    if original.focus != focus:
        changes.append(
            ChartDifference(field="focus", node=None, before=original.focus, after=focus)
        )
    for node, variable in sorted(variables.items()):
        before, after = original.concepts[node], restored.concepts[variable]
        if before != after:
            changes.append(
                ChartDifference(
                    field="concept",
                    node=node,
                    before=before.model_dump(mode="json"),
                    after=after.model_dump(mode="json"),
                )
            )
        polarity, observed = original.polarity_of(node), restored.polarity_of(variable)
        if polarity != observed:
            changes.append(
                ChartDifference(
                    field="polarity", node=node, before=polarity.value, after=observed.value
                )
            )

    # Remap endpoints once. Sets preserve graph membership independently of traversal order.
    relations = {
        PropositionRelation(
            from_id=names[r.from_id],
            role=r.role,
            to=NodeTarget(id=names[r.to.id]) if isinstance(r.to, NodeTarget) else r.to,
        )
        for r in restored.relations
    }
    embeddings = {
        EmbeddedProposition(container=names[e.container], content=names[e.content], kind=e.kind)
        for e in restored.embedded
    }

    def membership[T: Model](
        field: Literal["relation", "embedding"], supplied: set[T], decoded: set[T]
    ) -> None:
        for added, delta in ((False, supplied - decoded), (True, decoded - supplied)):
            records = sorted((item.model_dump(mode="json") for item in delta), key=canonical)
            changes.extend(
                ChartDifference(
                    field=field,
                    node=None,
                    before=None if added else record,
                    after=record if added else None,
                )
                for record in records
            )

    membership("relation", set(original.relations), relations)
    membership("embedding", set(original.embedded), embeddings)
    return tuple(changes)


def encode_penman(
    chart: PropositionChart, *, lexicon: FrameLexicon | None = None, policy: ExportPolicy = "strict"
) -> PenmanExport:
    """Emit a readable graph only after checking its meaning under the requested lexicon."""
    if policy not in ("strict", "lossy"):
        raise ValueError("unknown PENMAN export policy")
    checked = PropositionChart.model_validate(chart)
    frames = starter_lexicon() if lexicon is None else FrameLexicon.model_validate(lexicon)
    penman, variables = format_chart(checked)
    restored, _ = _decode_penman(penman, frames)
    differences = _compare(checked, restored, variables)
    if differences and policy == "strict":
        raise InexpressibleChart(differences)
    return PenmanExport(
        policy=policy,
        chart_sha256=digest(checked.model_dump(mode="json")),
        lexicon_sha256=frames.sha256,
        penman=penman,
        variables=variables,
        differences=differences,
    )


class ObservationExport(Model):
    """Keep evidence and occurrence provenance alongside the interchangeable graph."""

    schema_version: Literal["storymodel.observation-penman/v1"] = "storymodel.observation-penman/v1"
    account_sha256: Digest
    observation: ChartObservation
    graph: PenmanExport


def export_observation(
    account: SupportedAccount,
    inventory: AccountCharts,
    observation_id: str,
    *,
    lexicon: FrameLexicon | None = None,
    policy: ExportPolicy = "strict",
) -> ObservationExport:
    """Export a granted occurrence after resolving its chart and spans on its own account."""
    if account.export_permission != "allowed":
        raise PermissionError("producer denies evidence export")
    obs = inventory.lookup(account, observation_id)
    return ObservationExport(
        account_sha256=inventory.account_sha256,
        observation=obs,
        graph=encode_penman(obs.chart, lexicon=lexicon, policy=policy),
    )
