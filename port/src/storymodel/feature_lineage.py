"""Trace scalar measurements to their declared inputs and exact saved feature artifacts."""

from collections.abc import Collection, Mapping
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from ._base import Digest, Model, Name, _validate_instance
from .artifacts import artifact_bytes
from .evidence_features import EvidenceFeatureSpec, evidence_features
from .feature_windows import Lexicon
from .narrative_windows import NarrativeWindowSpec, narrative_windows
from .rich_account import SupportedAccount, validate_supported_account
from .serialization import digest
from .surface_windows import (
    MeasuredWindowSpec,
    MeasuredWindowTrack,
    SurfaceWindow,
    SurfaceWindowSpec,
    SurfaceWindowTrack,
    TokenFeatureTrack,
    surface_windows,
)


class DependencyIndex:
    """An immutable snapshot of immediate inputs and reverse edges in a declared feature DAG."""

    def __init__(self, inputs: Mapping[str, Collection[str]]) -> None:
        parents: dict[str, frozenset[str]] = {}
        children: dict[str, set[str]] = {key: set() for key in inputs}
        for key, sources in inputs.items():
            if not isinstance(key, str) or not key or isinstance(sources, str):
                raise ValueError("declare a nonempty feature key and a collection of input keys")
            parents[key] = frozenset(sources)
            for source in parents[key]:
                if source not in children:
                    raise ValueError(f"undeclared feature input: {source}")
                children[source].add(key)
        try:
            TopologicalSorter(parents).prepare()
        except CycleError as error:
            raise ValueError(f"cycle in feature dependencies: {error.args[1]}") from error
        self._parents = parents
        self._children = {key: frozenset(values) for key, values in children.items()}

    def inputs_of(self, key: str) -> frozenset[str]:
        """Return direct inputs. A declared raw node has an empty set."""
        if key not in self._parents:
            raise ValueError(f"unknown feature key: {key}")
        return self._parents[key]

    def is_raw(self, key: str) -> bool:
        """Whether the declared node has no recorded inputs in this graph."""
        return not self.inputs_of(key)

    def _reachable(self, key: str, edges: dict[str, frozenset[str]]) -> frozenset[str]:
        if key not in edges:
            raise ValueError(f"unknown feature key: {key}")
        seen: set[str] = set()
        stack = [key]
        while stack:
            for neighbor in edges[stack.pop()]:
                if neighbor not in seen:
                    seen.add(neighbor)
                    stack.append(neighbor)
        return frozenset(seen)

    def ancestors(self, key: str) -> frozenset[str]:
        """All direct and transitive inputs of a node."""
        return self._reachable(key, self._parents)

    def stale_descendants(self, key: str) -> frozenset[str]:
        """All downstream nodes to reconsider if this input changes."""
        return self._reachable(key, self._children)


type _Spec = Annotated[
    SurfaceWindowSpec | MeasuredWindowSpec | EvidenceFeatureSpec | NarrativeWindowSpec,
    Field(discriminator="schema_version"),
]


class FeatureLineageRequest(Model):
    """The existing feature recipes to run against one account, in requested output order."""

    schema_version: Literal["storymodel.feature-lineage-request/v1"] = (
        "storymodel.feature-lineage-request/v1"
    )
    specs: tuple[_Spec, ...]


type _Kind = Literal[
    "document",
    "measure",
    "producer-receipt",
    "implementation",
    "supplied-track",
    "target",
    "recipe",
    "token-readings",
    "measurement",
]


class FeatureNode(Model):
    """A feature input or output and its direct dependencies."""

    key: Name
    kind: _Kind
    inputs: tuple[Name, ...]


class FeatureOutput(Model):
    """Join one requested recipe and computed measurement to its canonical result artifact."""

    recipe: Name
    measurement: Name
    artifact_sha256: Digest


class FeatureLineage(Model):
    """The measurement dependency graph for a particular account snapshot."""

    schema_version: Literal["storymodel.feature-lineage/v1"] = "storymodel.feature-lineage/v1"
    account_sha256: Digest
    nodes: tuple[FeatureNode, ...]
    outputs: tuple[FeatureOutput, ...]

    def dependencies(self) -> DependencyIndex:
        """Build the query index once for any number of ancestry and impact queries."""
        parents = {n.key: n.inputs for n in self.nodes}
        if len(parents) != len(self.nodes):
            raise ValueError("duplicate feature node")
        return DependencyIndex(parents)

    @model_validator(mode="after")
    def check_graph(self) -> Self:
        graph = self.dependencies()
        kinds = {n.key: n.kind for n in self.nodes}
        for output in self.outputs:
            if (
                kinds.get(output.measurement) != "measurement"
                or kinds.get(output.recipe) != "recipe"
                or output.recipe not in graph.inputs_of(output.measurement)
            ):
                raise ValueError("output must reference its measurement and producing recipe")
        return self


def feature_lineage(account: SupportedAccount, request: FeatureLineageRequest) -> FeatureLineage:
    """Execute the feature workflows and bind their inputs, measurements and artifact digests."""
    return _compute_lineage(account, request)


def _compute_lineage(
    account: SupportedAccount,
    request: FeatureLineageRequest,
    *,
    windows: dict[str, tuple[SurfaceWindow, ...]] | None = None,
) -> FeatureLineage:
    """Optionally retain computed window rows for downstream consumers within the same run."""
    account = validate_supported_account(account)
    request = _validate_instance(FeatureLineageRequest, request)
    nodes: dict[str, FeatureNode] = {}
    outputs = []
    by_recipe: dict[str, FeatureOutput] = {}

    def add(key: str, kind: _Kind, *inputs: str) -> str:
        parents = tuple(sorted(set(inputs)))
        existing = nodes.get(key)
        if existing is None:
            nodes[key] = FeatureNode(key=key, kind=kind, inputs=parents)
        elif existing.kind != kind or existing.inputs != parents:
            raise ValueError(f"inconsistent derivations for {key}")
        return key

    for spec in request.specs:
        recipe = "recipe:" + digest(spec.model_dump(mode="json"))
        if recipe in by_recipe:
            outputs.append(by_recipe[recipe])
            continue
        result: Model
        measure: str | Lexicon | TokenFeatureTrack
        targets: tuple[str, ...] = ()
        if isinstance(spec, SurfaceWindowSpec):
            result = surface_windows(account, spec)
            measure = spec.lexicon if spec.lexicon is not None else spec.measure
            document = spec.document
        elif isinstance(spec, MeasuredWindowSpec):
            result = surface_windows(account, spec)
            measure = spec.track
            document = measure.document
        else:
            result = (
                evidence_features(account, spec)
                if isinstance(spec, EvidenceFeatureSpec)
                else narrative_windows(account, spec)
            )
            measure = spec.measure
            document = spec.document
            targets = spec.targets

        if windows is not None and isinstance(result, (SurfaceWindowTrack, MeasuredWindowTrack)):
            windows[recipe] = result.windows
        add(document, "document")
        if isinstance(measure, TokenFeatureTrack):
            receipt = add("receipt:" + measure.receipt_sha256, "producer-receipt")
            source = add(measure.id, "supplied-track", document, receipt)
        elif isinstance(measure, Lexicon):
            source = add(measure.id, "measure")
        else:
            source = add("builtin/v1:" + measure, "measure")

        for target in targets:
            add(target, "target")
        payload = result.model_dump(mode="json")
        add(recipe, "recipe", document, source, *targets)
        # Built-in scalar measures only yield eligible readings for lexical tokens.
        eligibility = (
            spec.eligibility
            if isinstance(measure, TokenFeatureTrack) and not isinstance(spec, SurfaceWindowSpec)
            else "lexical-tokens"
        )
        readings = add(
            "token-readings/v1:" + digest([document, source, eligibility, payload["samples"]]),
            "token-readings",
            document,
            source,
        )
        artifact_sha = sha256(artifact_bytes(payload)).hexdigest()
        # The artifact also binds the whole account. An unrelated account edit can change
        # that binding while every measurement input and output remains identical.
        for field in ("account_sha256", "samples", "spec"):
            del payload[field]
        implementation = add(
            "implementation:" + payload["schema_version"] + "/method-1", "implementation"
        )
        key = "measurement/v1:" + digest([recipe, readings, implementation, payload])
        measured = add(key, "measurement", readings, recipe, implementation)
        output = FeatureOutput(recipe=recipe, measurement=measured, artifact_sha256=artifact_sha)
        by_recipe[recipe] = output
        outputs.append(output)

    return FeatureLineage(
        account_sha256=digest(account.model_dump(mode="json")),
        nodes=tuple(nodes[key] for key in sorted(nodes)),
        outputs=tuple(outputs),
    )


def verify_feature_lineage(
    account: SupportedAccount, request: FeatureLineageRequest, lineage: FeatureLineage
) -> None:
    """Recompute the lineage before relying on a graph supplied by another producer."""
    supplied = _validate_instance(FeatureLineage, lineage)
    if feature_lineage(account, request) != supplied:
        raise ValueError("feature lineage differs from the replayed account and specification")
