"""Replay the Scala parser test fixture onto independent source and synthetic recall accounts."""

import argparse
from hashlib import sha256
from pathlib import Path
from typing import Literal

from storymodel.accounts import make_account
from storymodel.artifacts import export_supported_account, publish_json
from storymodel.chart_evidence import ChartEvidence
from storymodel.frame_lexicon import FrameLexicon
from storymodel.local_evidence import LocalEvidenceSpec, RecallSelection, infer_accounts
from storymodel.model import Context, Document, Event, Span, Support, Unit
from storymodel.parser_replay import ParserBinding, ParserOccurrence, replay_parser
from storymodel.serialization import canonical, digest, strict_json
from storymodel.structural import StructuralProgram


def run(
    output: Path,
    fixture: Path,
    *,
    structural_rounds: int | None = None,
    lexicon: FrameLexicon | None = None,
) -> None:
    request = (fixture / "request.json").read_bytes()
    response = (fixture / "result.json").read_bytes()
    items = strict_json(request)["items"]
    # The original Scala provider-parser TestFixtures atlas, including the inter-sentence space.
    text = "The boy wants to go. A girl sleeps."

    def account_for(side: Literal["source", "recall"]):
        doc = Document.create("parser-replay-" + side, side, text)
        root = Context(side=side, kind="narrated")
        owners = {}
        events = []
        units = []
        for item in items:
            support = Support(
                document=doc.id, spans=(Span(start=item["sentenceStart"], end=item["sentenceEnd"]),)
            )
            if side == "source":
                event = Event(
                    side=side,
                    context=root.id,
                    predicate={"The boy wants to go.": "want", "A girl sleeps.": "sleep"}[
                        item["text"]
                    ],
                    participants=(),
                    evidence=(support,),
                )
                events.append(event)
                owner = event.id
            else:
                unit = Unit(kind="recall", support=support)
                units.append(unit)
                owner = unit.id
            owners[item["id"]] = ParserOccurrence(document=doc.id, owner=owner)
        account = make_account(
            (doc,), units=units, contexts=(root,), events=events, export_permission="allowed"
        )
        binding = ParserBinding(
            schema_version="storymodel.parser-binding/v1"
            if lexicon is None
            else "storymodel.parser-binding/v2",
            lexicon=lexicon,
            account_sha256=digest(account.model_dump(mode="json")),
            request_sha256=sha256(request).hexdigest(),
            response_sha256=sha256(response).hexdigest(),
            origin="scala-parser-test-fixture",
            occurrences=owners,
        )
        return account, binding, replay_parser(account, binding, request, response)

    source, sb, sr = account_for("source")
    recall, rb, rr = account_for("recall")
    assert len(sr.charts.observations) == len(rr.charts.observations) == len(items)
    spec = LocalEvidenceSpec(
        schema_version="storymodel.local-evidence-spec/v2"
        if structural_rounds is None
        else "storymodel.local-evidence-spec/v3",
        structural=StructuralProgram(rounds=structural_rounds)
        if structural_rounds is not None
        else None,
        charts=ChartEvidence(source=sr.charts, recall=rr.charts),
        units=tuple(
            RecallSelection(unit=u.id, targets=tuple(e.id for e in source.events))
            for u in recall.units
        ),
    )
    inference = infer_accounts(source, recall, spec)
    for e, u in zip(source.events, recall.units, strict=True):
        cell = next(c for c in inference.evidence.cells if c.unit == u.id and c.target == e.id)
        assert cell.terms["chart"] == 0
        if structural_rounds is not None:
            assert cell.terms["structural"] == 0
    output.mkdir(parents=True, exist_ok=False)
    export_supported_account(output / "source.json", source)
    export_supported_account(output / "recall.json", recall)
    for label, result in (
        ("source-binding", sb),
        ("recall-binding", rb),
        ("source-replay", sr),
        ("recall-replay", rr),
        ("spec", spec),
        ("inference", inference),
    ):
        publish_json(output / (label + ".json"), result.model_dump(mode="json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--fixture",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "evidence" / "parser-replay",
    )
    parser.add_argument(
        "--structural-rounds", type=int, help="Include the WL distance at this refinement depth"
    )
    parser.add_argument(
        "--frame-lexicon",
        type=Path,
        help="Replay both accounts with these complete frame definitions",
    )
    args = parser.parse_args()
    lexicon = (
        FrameLexicon.model_validate_json(canonical(strict_json(args.frame_lexicon.read_bytes())))
        if args.frame_lexicon is not None
        else None
    )
    run(args.output, args.fixture, structural_rounds=args.structural_rounds, lexicon=lexicon)
