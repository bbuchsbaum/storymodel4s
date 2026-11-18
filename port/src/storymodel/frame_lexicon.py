"""Versioned PropBank frame definitions used to interpret numbered AMR arguments."""

from bisect import bisect_left
from collections import Counter, defaultdict
from functools import cache
from importlib.resources import files
from operator import attrgetter
from typing import Annotated, Literal, Self

from pydantic import Field, field_validator, model_validator

from ._base import Model, Name
from .proposition import CustomParticipantRole, ParticipantRole, PropositionChart
from .serialization import digest

FRAME_PATTERN = r"^[a-z]{2,}(?:-[a-z]+)*-[0-9]{2}$"
FrameId = Annotated[str, Field(pattern=FRAME_PATTERN)]
ArgumentIndex = Annotated[int, Field(ge=0, le=9)]
_FUNCTIONAL_ROLES = {
    "PAG": ParticipantRole.AGENT,
    "PPT": ParticipantRole.PATIENT,
    "GOL": ParticipantRole.BENEFICIARY,
    "LOC": ParticipantRole.LOCATION,
    "MNR": ParticipantRole.MANNER,
    "TMP": ParticipantRole.TIME,
    "CAU": ParticipantRole.CAUSE,
    "PRD": ParticipantRole.RESULT,
    "DIR": ParticipantRole.DESTINATION,
}
# Java String.trim removes code units through U+0020, preserving other Unicode spelling.
_TAG_PADDING = "".join(map(chr, range(33)))
_ASCII_UPPER = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")


class FrameArgument(Model):
    """One licensed argument, including arguments with no participant-role interpretation."""

    index: ArgumentIndex
    description: str
    functional_tag: str | None = None
    required: bool = False

    @field_validator("functional_tag")
    @classmethod
    def normalize_tag(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip(_TAG_PADDING).translate(_ASCII_UPPER) or None

    @property
    def role(self) -> ParticipantRole | CustomParticipantRole | None:
        if self.functional_tag is None:
            return None
        if self.functional_tag in _FUNCTIONAL_ROLES:
            return _FUNCTIONAL_ROLES[self.functional_tag]
        return CustomParticipantRole(namespace="propbank", label=self.functional_tag)


class FrameSpec(Model):
    """The sense, lexical aliases and argument licenses supplied by one frame entry."""

    id: FrameId
    gloss: str
    aliases: tuple[Name, ...] = ()
    arguments: tuple[FrameArgument, ...] = ()

    @field_validator("aliases")
    @classmethod
    def checked_aliases(cls, aliases: tuple[str, ...]) -> tuple[str, ...]:
        if any(c.isspace() or c in '()/:~"' for alias in aliases for c in alias):
            raise ValueError("frame alias contains a PENMAN delimiter")
        return tuple(sorted(set(aliases)))

    @field_validator("arguments")
    @classmethod
    def checked_arguments(cls, args: tuple[FrameArgument, ...]) -> tuple[FrameArgument, ...]:
        if len({a.index for a in args}) != len(args):
            raise ValueError("duplicate argument index within frame")
        return tuple(sorted(args, key=lambda a: a.index))

    def argument(self, index: int) -> FrameArgument | None:
        return next((a for a in self.arguments if a.index == index), None)


class FrameFinding(Model):
    """An advisory frame-schema observation on a particular chart node and argument."""

    kind: Literal["unknown-frame", "unlicensed-argument", "missing-required", "duplicate-argument"]
    node: Name
    frame: Name
    index: ArgumentIndex | None

    @model_validator(mode="after")
    def checked_index(self) -> Self:
        if (self.kind == "unknown-frame") != (self.index is None):
            raise ValueError("only unknown-frame findings omit the argument index")
        return self

    @property
    def severity(self) -> Literal["warning", "error"]:
        return "warning" if self.kind in ("unknown-frame", "missing-required") else "error"


class FrameLexicon(Model):
    """A complete, content-addressable set of frame senses for a replay."""

    version: Name
    frames: tuple[FrameSpec, ...]

    @field_validator("frames")
    @classmethod
    def checked_frames(cls, frames: tuple[FrameSpec, ...]) -> tuple[FrameSpec, ...]:
        if len({f.id for f in frames}) != len(frames):
            raise ValueError("duplicate frame ID in lexicon")
        return tuple(sorted(frames, key=lambda f: f.id))

    @property
    def sha256(self) -> str:
        return digest(self.model_dump(mode="json"))

    def lookup(self, frame: str) -> FrameSpec | None:
        index = bisect_left(self.frames, frame, key=attrgetter("id"))
        return (
            self.frames[index]
            if index < len(self.frames) and self.frames[index].id == frame
            else None
        )

    def by_lemma(self, lemma: str) -> tuple[FrameSpec, ...]:
        """Find all senses of a lemma or alias in stable frame order."""
        return tuple(
            f for f in self.frames if lemma == f.id.rsplit("-", 1)[0] or lemma in f.aliases
        )

    def check(self, chart: PropositionChart) -> tuple[FrameFinding, ...]:
        """Check expressed numbered roles. An omitted required role is advisory."""
        checked = FrameLexicon.model_validate(self)
        return checked._findings(PropositionChart.model_validate(chart))

    def _findings(self, chart: PropositionChart) -> tuple[FrameFinding, ...]:
        counts: defaultdict[str, Counter[int]] = defaultdict(Counter)
        for rel in chart.relations:
            source_role = rel.role.source
            if source_role.tag == "numbered":
                assert isinstance(source_role.value, int)
                counts[rel.from_id][source_role.value] += 1
        findings = []
        for node, concept in sorted(chart.concepts.items()):
            frame = concept.frame
            if frame is None or frame.namespace != "propbank":
                continue
            spec = self.lookup(frame.id)
            if spec is None:
                findings.append(
                    FrameFinding(kind="unknown-frame", node=node, frame=frame.id, index=None)
                )
                continue
            indices = sorted(counts[node])
            for index in indices:
                if counts[node][index] > 1:
                    findings.append(
                        FrameFinding(
                            kind="duplicate-argument", node=node, frame=frame.id, index=index
                        )
                    )
            for index in indices:
                if spec.argument(index) is None:
                    findings.append(
                        FrameFinding(
                            kind="unlicensed-argument", node=node, frame=frame.id, index=index
                        )
                    )
            for arg in spec.arguments:
                if arg.required and not counts[node][arg.index]:
                    findings.append(
                        FrameFinding(
                            kind="missing-required", node=node, frame=frame.id, index=arg.index
                        )
                    )
        return tuple(findings)


@cache
def starter_lexicon() -> FrameLexicon:
    """Load the bundled Scala starter definitions on first use."""
    lexicon = FrameLexicon.model_validate_json(
        files(__package__).joinpath("starter-lexicon.json").read_bytes()
    )
    # A v1 binding has no lexicon digest of its own. Pin its historical default here.
    if lexicon.sha256 != "9d95922d1312cde1c30173e07a6066eb2562f4f0cd65ba92136fcfde4672ff35":
        raise ValueError("bundled starter lexicon differs from the v1 parser recipe")
    return lexicon
