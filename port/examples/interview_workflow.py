"""Prepare one participant's recall and run ordinary alignment on its original coordinates."""

import hashlib
import sys
from pathlib import Path

from account_inference import control

from storymodel import LocalEvidenceSpec, RecallSelection, infer_accounts
from storymodel.artifacts import publish_json
from storymodel.interview import prepare_interview
from storymodel.interview_protocol import InterviewProtocol, InterviewTurn, Probe
from storymodel.model import Span


def main(output: Path) -> None:
    raw = b"QQ?\r\nAA PP BB\r\nSS?\r\nAA QQ BB"
    examiner, subject = "I", "P"
    turns = tuple(
        InterviewTurn(
            id=f"t{i}",
            speaker=speaker,
            spans=(Span(start=start, end=end),),
            probe=Probe(id="g", kind="general") if i == 2 else None,
        )
        for i, (speaker, start, end) in enumerate(
            ((examiner, 0, 3), (subject, 4, 12), (examiner, 13, 16), (subject, 17, 25))
        )
    )
    protocol = InterviewProtocol(
        key="synthetic-interview",
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        speakers={examiner: "interviewer", subject: "participant"},
        turns=turns,
        export_permission="allowed",
    )
    prepared = prepare_interview(protocol, raw, subject)
    source = control("source", "AA PP BB\nAA QQ BB")
    spec = LocalEvidenceSpec(
        units=tuple(
            RecallSelection(
                unit=u.id,
                content="text-only",
                function="episodic-assertion",
                targets=tuple(s.id for s in source.states),
            )
            for u in prepared.account.units
        )
    )
    inferred = infer_accounts(source, prepared.account, spec)
    assert tuple(row.unit for row in inferred.inference.posterior) == tuple(
        r.unit for r in prepared.units
    )
    assert [row.phase for row in prepared.units] == ["free-recall", "general-probe"]
    output.mkdir(parents=True, exist_ok=False)
    (output / "transcript.txt").write_bytes(raw)
    for name, artifact in (
        ("protocol", protocol),
        ("prepared", prepared),
        ("recall", prepared.account),
        ("source", source),
        ("spec", spec),
        ("inference", inferred),
    ):
        publish_json(output / f"{name}.json", artifact.model_dump(mode="json"))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
