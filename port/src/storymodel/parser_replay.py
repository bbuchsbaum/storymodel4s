"""Replay a recorded Scala parser exchange against occurrence-bound original text."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from hashlib import sha256
from typing import Annotated, Literal, Self
from unicodedata import category

from pydantic import AfterValidator, Field, model_validator

from ._base import Digest, Model, Name
from .amr import _decode_penman
from .chart_evidence import AccountCharts, ChartAlignment, ChartObservation
from .frame_lexicon import FrameFinding, FrameLexicon, starter_lexicon
from .model import Span, Support, contained_in, text_evidence
from .rich_account import SupportedAccount, require_text_account
from .serialization import canonical, digest, strict_json


class ParserOccurrence(Model):
    """An explicit crosswalk from the parser's sentence axis to a source or recall occurrence."""

    owner: Name
    document: Name


class ParserBinding(Model):
    """Pin original wire bytes and the independent account revision before replay."""

    schema_version: Literal["storymodel.parser-binding/v1", "storymodel.parser-binding/v2"] = (
        "storymodel.parser-binding/v1"
    )
    account_sha256: Digest
    request_sha256: Digest
    response_sha256: Digest
    origin: Name
    occurrences: dict[Name, ParserOccurrence]
    lexicon: FrameLexicon | None = Field(default=None, exclude_if=lambda v: v is None)
    # An explicit request ID can resolve competing proposals on its own occurrence.
    choices: dict[Name, Name] = Field(default_factory=dict)

    @model_validator(mode="after")
    def lexicon_matches_version(self) -> Self:
        if (self.lexicon is not None) != (self.schema_version == "storymodel.parser-binding/v2"):
            raise ValueError("a v2 parser binding must supply its frame lexicon")
        return self


def _wire_id(value: str) -> str:
    if (
        not value
        or len(value.encode("utf-16-le")) > 512
        or any(c.isspace() or category(c) == "Cc" for c in value)
    ):
        raise ValueError("invalid Scala parser identifier")
    return value


type _WireId = Annotated[str, AfterValidator(_wire_id)]


class _Token(Model):
    id: _WireId
    start: int
    end: int
    text: Name


class _Input(Model):
    id: _WireId
    sentenceId: _WireId
    sentenceStart: int
    sentenceEnd: int
    text: Name
    textChecksum: Digest
    tokens: Annotated[tuple[_Token, ...], Field(min_length=1)]


class _Param(Model):
    name: Name
    value: str


class _Request(Model):
    schema_name: Literal["storymodel4s.parser.request/v1"] = Field(alias="schema")
    runtimeFingerprint: _WireId
    configChecksum: Digest
    params: tuple[_Param, ...]
    seed: Annotated[int, Field(ge=-(2**63), lt=2**63)] | None
    items: Annotated[tuple[_Input, ...], Field(min_length=1)]


class _Marker(Model):
    ordinal: int
    providerNodeId: str
    tokenIndices: tuple[int, ...]


class _Proposed(Model):
    status: Literal["proposed"]
    penman: str
    alignmentSchema: str
    alignmentDialect: str
    alignments: tuple[_Marker, ...]


class _Skipped(Model):
    status: Literal["abstained", "failed"]
    code: Name


class _Item(Model):
    id: _WireId
    modelInput: str
    tokens: tuple[_Token, ...]
    result: _Proposed | _Skipped


class _Diagnostics(Model):
    durationMillis: Annotated[int, Field(ge=0)]
    exitCode: int | None = None
    stderrChecksum: Digest | None = None
    stderrBytes: Annotated[int, Field(ge=0)]


class _Response(Model):
    schema_name: Literal["storymodel4s.parser.result/v2"] = Field(alias="schema")
    runtimeFingerprint: _WireId
    configChecksum: Digest
    items: tuple[_Item, ...]
    diagnostics: _Diagnostics


class ParserAttempt(Model):
    """One expected sentence, including any refusal or occurrence-grounded proposal."""

    request_id: Name
    sentence_id: Name
    owner: Name
    status: Literal["proposed", "abstained", "failed", "rejected"]
    reason: Name | None
    observation: ChartObservation | None
    frame_findings: tuple[FrameFinding, ...] | None = Field(
        default=None, exclude_if=lambda v: v is None
    )

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.status == "proposed") != (self.observation is not None):
            raise ValueError("only a proposed attempt carries a chart")
        if (self.status == "proposed") != (self.reason is None):
            raise ValueError("a non-proposal must retain its reason")
        if self.observation is not None and self.owner != self.observation.owner:
            raise ValueError("proposal belongs to another occurrence")
        return self


class ParserReplay(Model):
    """A reproducible decision for every request, with competing proposals preserved."""

    schema_version: Literal["storymodel.parser-replay/v1", "storymodel.parser-replay/v2"] = (
        "storymodel.parser-replay/v1"
    )
    lexicon_sha256: Digest | None = Field(default=None, exclude_if=lambda v: v is None)
    binding_sha256: Digest
    account_sha256: Digest
    request_sha256: Digest
    response_sha256: Digest
    origin: Name
    runtime_fingerprint: Name
    config_checksum: Digest
    attempts: tuple[ParserAttempt, ...]
    response_order: tuple[Name, ...]
    unexpected_ids: tuple[Name, ...]
    duplicate_ids: tuple[Name, ...]
    selected: dict[Name, Name]
    unresolved: dict[Name, tuple[Name, ...]]

    @model_validator(mode="after")
    def checked_lexicon_audit(self) -> Self:
        explicit = self.schema_version == "storymodel.parser-replay/v2"
        if explicit != (self.lexicon_sha256 is not None) or any(
            (a.frame_findings is not None) != (explicit and a.observation is not None)
            for a in self.attempts
        ):
            raise ValueError("parser replay version, frame lexicon and findings must agree")
        return self

    @property
    def charts(self) -> AccountCharts:
        """The resolved inventory plugs directly into ChartEvidence on this account's side."""
        return AccountCharts(
            account_sha256=self.account_sha256,
            observations=tuple(
                a.observation
                for a in self.attempts
                if a.observation is not None and self.selected.get(a.owner) == a.request_id
            ),
        )


def _wire[T: Model](cls: type[T], raw: bytes, expected: str) -> T:
    if sha256(raw).hexdigest() != expected:
        raise ValueError("parser wire bytes differ from binding checksum")
    return cls.model_validate_json(canonical(strict_json(raw.decode("utf-8"))))


def _opaque(value: str) -> bool:
    return (
        bool(value)
        and len(value.encode("utf-16-le")) <= 256
        and not any(c.isspace() for c in value)
    )


def _sentence(
    item: _Input, occurrence: ParserOccurrence, axis: bytes, owner_support: tuple[Support, ...]
) -> Support:
    span = Span(start=item.sentenceStart, end=item.sentenceEnd)
    support = Support(document=occurrence.document, spans=(span,))
    if not contained_in(support, owner_support):
        raise ValueError("parser sentence escapes bound occurrence")

    def original(start: int, end: int) -> str:
        # The checked owner bounds this slice. Strict decoding rejects half a surrogate pair.
        return axis[start * 2 : end * 2].decode("utf-16-le")

    if (
        original(span.start, span.end) != item.text
        or sha256(item.text.encode()).hexdigest() != item.textChecksum
    ):
        raise ValueError("parser sentence text or checksum differs from original document")
    end = span.start
    seen = set()
    for token in item.tokens:
        piece = Span(start=token.start, end=token.end)
        if token.id in seen or piece.start < end or piece.end > span.end:
            raise ValueError("duplicate, overlapping, unordered or escaping parser token")
        if original(end, piece.start).strip():
            raise ValueError("parser token axis omits non-whitespace sentence text")
        if any(c.isspace() for c in token.text) or original(piece.start, piece.end) != token.text:
            raise ValueError("parser token differs from original UTF-16 document slice")
        end = piece.end
        seen.add(token.id)
    if original(end, span.end).strip():
        raise ValueError("parser token axis omits non-whitespace sentence text")
    return support


def _proposal(
    item: _Input,
    result: _Proposed,
    occurrence: ParserOccurrence,
    support: Support,
    binding: ParserBinding,
    lexicon: FrameLexicon,
    lexicon_sha256: str | None,
) -> ChartObservation:
    if result.alignmentSchema != "storymodel4s.parser.marker-sidecar/v1":
        raise ValueError("unsupported alignment sidecar schema")
    if result.alignmentDialect != "explicit-index-list/v1":
        raise ValueError("unsupported alignment dialect")
    chart, markers = _decode_penman(result.penman, lexicon)
    if not markers or len(markers) != len(result.alignments):
        raise ValueError("missing alignment or marker count mismatch")
    alignments = []
    for ordinal, (marker, row) in enumerate(zip(markers, result.alignments, strict=True)):
        indices = row.tokenIndices
        if row.ordinal != ordinal or not _opaque(row.providerNodeId):
            raise ValueError("invalid marker ordinal or provider node ID")
        if not indices or indices != tuple(sorted(set(indices))):
            raise ValueError("marker token indices must be nonempty, unique and sorted")
        if indices[0] < 0 or indices[-1] >= len(item.tokens):
            raise ValueError("marker index outside sentence token axis")
        if marker.prefix != "e" or marker.indices != indices:
            raise ValueError("structured alignment disagrees with PENMAN marker")
        spans = tuple(Span(start=item.tokens[i].start, end=item.tokens[i].end) for i in indices)
        alignments.append(
            ChartAlignment(
                target=marker.target, support=Support(document=occurrence.document, spans=spans)
            )
        )
    producer = (
        "storymodel.recorded-penman/v1"
        if lexicon_sha256 is None
        else "storymodel.recorded-penman/v2"
    )
    return ChartObservation(
        owner=occurrence.owner,
        support=(support,),
        chart=chart,
        alignments=tuple(dict.fromkeys(alignments)),
        producer=producer,
        receipt_sha256=digest(
            {
                "recipe": producer,
                **({"lexicon": lexicon_sha256} if lexicon_sha256 is not None else {}),
                "account": binding.account_sha256,
                "request": binding.request_sha256,
                "response": binding.response_sha256,
                "request_id": item.id,
                "occurrence": occurrence.model_dump(mode="json"),
                "origin": binding.origin,
            }
        ),
    )


def _resolve(
    candidates: dict[str, list[str]], choices: Mapping[str, str]
) -> tuple[dict[str, str], dict[str, tuple[str, ...]]]:
    selected = dict(choices)
    if any(choice not in candidates.get(owner, []) for owner, choice in selected.items()):
        raise ValueError("parser choice must name an admitted proposal on its own occurrence")
    unresolved = {}
    for owner, alternatives in candidates.items():
        if len(alternatives) == 1:
            selected[owner] = alternatives[0]
        elif owner not in selected:
            unresolved[owner] = tuple(alternatives)
    return selected, unresolved


def replay_parser(
    account: SupportedAccount, binding: ParserBinding, request: bytes, response: bytes
) -> ParserReplay:
    """Verify exact recorded bytes, ground each proposal, then resolve declared choices."""

    account = require_text_account(account)
    binding = ParserBinding.model_validate(binding)
    if digest(account.model_dump(mode="json")) != binding.account_sha256:
        raise ValueError("parser binding belongs to another account revision")
    if not account.documents or len({d.side for d in account.documents}) != 1:
        raise ValueError("parser replay requires one independent text account")
    lexicon = binding.lexicon if binding.lexicon is not None else starter_lexicon()
    lexicon_sha256 = lexicon.sha256 if binding.lexicon is not None else None
    incoming = _wire(_Request, request, binding.request_sha256)
    outgoing = _wire(_Response, response, binding.response_sha256)
    if (incoming.runtimeFingerprint, incoming.configChecksum) != (
        outgoing.runtimeFingerprint,
        outgoing.configChecksum,
    ):
        raise ValueError("parser response runtime or configuration differs from request")
    if len({p.name for p in incoming.params}) != len(incoming.params) or any(
        not p.name.strip() for p in incoming.params
    ):
        raise ValueError("invalid parser parameter names")
    ids = [item.id for item in incoming.items]
    if len(set(ids)) != len(ids) or set(ids) != binding.occurrences.keys():
        raise ValueError("parser binding must cover every unique request ID")
    owners = {s.id: s.evidence for s in account._situations()}
    owners.update({u.id: (u.support,) for u in account.units if u.kind == "recall"})
    needed = {o.document for o in binding.occurrences.values()}
    axes = {d.id: d.text.encode("utf-16-le") for d in account.documents if d.id in needed}
    atlas: dict[tuple[str, str], tuple[str, int, int]] = {}
    response_order = tuple(row.id for row in outgoing.items)
    counts = Counter(response_order)
    rows = {row.id: row for row in outgoing.items}
    attempts = []
    candidates: dict[str, list[str]] = defaultdict(list)

    for item in incoming.items:
        occurrence = binding.occurrences[item.id]
        if occurrence.owner not in owners or occurrence.document not in axes:
            raise ValueError("unknown parser occurrence owner or document")
        support = _sentence(
            item,
            occurrence,
            axes[occurrence.document],
            text_evidence(owners[occurrence.owner]),
        )
        locations = [(item.sentenceId, ("sentence", item.sentenceStart, item.sentenceEnd))]
        locations.extend((t.id, ("token", t.start, t.end)) for t in item.tokens)
        for identifier, location in locations:
            if atlas.setdefault((occurrence.document, identifier), location) != location:
                raise ValueError(
                    "parser surface ID denotes conflicting coordinates in one document"
                )
        status: Literal["rejected", "abstained", "failed", "proposed"] = "rejected"
        reason: str | None = None
        obs = None
        row = rows.get(item.id)
        if row is None:
            reason = "missing output"
        elif counts[item.id] != 1:
            reason = "duplicate output"
        elif row.tokens != item.tokens:
            reason = "token echo mismatch"
        elif row.modelInput != " ".join(t.text for t in item.tokens):
            reason = "model input mismatch"
        elif isinstance(row.result, _Skipped):
            if _opaque(row.result.code):
                status, reason = row.result.status, row.result.code
            else:
                reason = "invalid provider failure code"
        else:
            try:
                obs = _proposal(
                    item, row.result, occurrence, support, binding, lexicon, lexicon_sha256
                )
            except ValueError as exc:
                reason = str(exc) or "invalid parser proposal"
            else:
                status = "proposed"
                candidates[occurrence.owner].append(item.id)
        attempts.append(
            ParserAttempt(
                request_id=item.id,
                sentence_id=item.sentenceId,
                owner=occurrence.owner,
                status=status,
                reason=reason,
                observation=obs,
                frame_findings=lexicon._findings(obs.chart)
                if obs is not None and lexicon_sha256 is not None
                else None,
            )
        )
    selected, unresolved = _resolve(candidates, binding.choices)
    return ParserReplay(
        schema_version="storymodel.parser-replay/v1"
        if lexicon_sha256 is None
        else "storymodel.parser-replay/v2",
        lexicon_sha256=lexicon_sha256,
        binding_sha256=digest(binding.model_dump(mode="json")),
        account_sha256=binding.account_sha256,
        request_sha256=binding.request_sha256,
        response_sha256=binding.response_sha256,
        origin=binding.origin,
        runtime_fingerprint=incoming.runtimeFingerprint,
        config_checksum=incoming.configChecksum,
        attempts=tuple(attempts),
        response_order=response_order,
        selected=selected,
        unresolved=unresolved,
        unexpected_ids=tuple(sorted(set(counts) - set(ids))),
        duplicate_ids=tuple(sorted(k for k, n in counts.items() if n > 1)),
    )


def verify_parser_replay(
    account: SupportedAccount,
    binding: ParserBinding,
    request: bytes,
    response: bytes,
    saved: ParserReplay,
) -> ParserReplay:
    """Recompute against the bound sources, including every exclusion and alternative."""
    checked = replay_parser(account, binding, request, response)
    if checked != ParserReplay.model_validate(saved):
        raise ValueError("saved parser replay differs from original recordings")
    return checked


class ParserPool(Model):
    """Alternative outputs from separately recorded runs, including each run's full audit."""

    schema_version: Literal["storymodel.parser-pool/v1"] = "storymodel.parser-pool/v1"
    replays: tuple[ParserReplay, ...]
    charts: AccountCharts
    unresolved: dict[Name, tuple[Name, ...]]


def replay_parser_pool(
    account: SupportedAccount,
    recordings: Iterable[tuple[ParserBinding, bytes, bytes]],
    *,
    choices: Mapping[str, str] | None = None,
) -> ParserPool:
    """Resolve across recordings by observation ID, since request IDs are local to each batch."""
    batches = []
    for binding, request, response in recordings:
        if binding.choices:
            raise ValueError("supply cross-recording choices on the pool")
        batches.append(replay_parser(account, binding, request, response))
    if not batches:
        raise ValueError("parser pool requires a recording")
    batches.sort(key=lambda batch: batch.binding_sha256)
    if len({b.binding_sha256 for b in batches}) != len(batches):
        raise ValueError("duplicate parser recording in pool")
    observations = {
        a.observation.id: a.observation
        for b in batches
        for a in b.attempts
        if a.observation is not None
    }
    candidates: dict[str, list[str]] = defaultdict(list)
    for id_, observation in sorted(observations.items()):
        candidates[observation.owner].append(id_)
    selected, unresolved = _resolve(candidates, choices or {})
    return ParserPool(
        replays=tuple(batches),
        charts=AccountCharts(
            account_sha256=batches[0].account_sha256,
            observations=tuple(observations[selected[owner]] for owner in sorted(selected)),
        ),
        unresolved=unresolved,
    )
