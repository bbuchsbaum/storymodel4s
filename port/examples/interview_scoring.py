"""Admit the synthetic interview's supplied details and score two placement policies."""

import sys
from pathlib import Path

from storymodel.artifacts import publish_json
from storymodel.detail_admission import admit_details, detail_request_digest, prepare_details
from storymodel.interview import prepare_interview
from storymodel.interview_profile import profile_interview
from storymodel.interview_protocol import InterviewProtocol
from storymodel.interview_scores import AddressWeight, Assessment, ScorePolicy
from storymodel.interview_scoring import InterviewAssessments, score_interview
from storymodel.model import text_support
from storymodel.rich_account import upgrade_account
from storymodel.serialization import canonical


def main(interview_dir: Path, output: Path) -> None:
    raw = (interview_dir / "transcript.txt").read_bytes()
    protocol = InterviewProtocol.model_validate_json((interview_dir / "protocol.json").read_bytes())
    prepared = prepare_interview(protocol, raw, "P")
    request = prepare_details(
        upgrade_account(prepared.account), tuple(u.unit for u in prepared.units)
    )
    # Each response repeats the same first symbol and supplies a different second one.
    proposals = []
    for unit in prepared.account.units:
        start = text_support(unit.support).spans[0].start
        text = prepared.account.documents[0].text
        drafts = [
            {
                "key": f"k{i}",
                "kind": "event" if i else "participant",
                "address": "unresolved",
                "discourse": "content",
                "quotes": [
                    {
                        "span": {"start": start + n, "end": start + n + 2},
                        "text": text[start + n : start + n + 2],
                    }
                ],
            }
            for i, n in enumerate((0, 3))
        ]  # The existing example uses only ASCII symbols.
        proposals.append(
            {
                "unit": unit.id,
                "status": "completed",
                "reason": "synthetic annotation",
                "details": drafts,
            }
        )
    proposal = {
        "schema_version": "storymodel.detail-proposal/v1",
        "request_sha256": detail_request_digest(request),
        "units": proposals,
    }
    admitted = admit_details(request, canonical(proposal))
    assert all(receipt.status == "admitted" for receipt in admitted.receipts), admitted.receipts
    account = admitted.account
    first, second, repeat, fourth = account.details
    target = AddressWeight(kind="episode", ref="focus", weight=1)

    def placed(detail, mass, *addresses):
        return Assessment(
            detail=detail.id,
            count_mass=mass,
            count_missing_reason="provider-abstained" if mass is None else None,
            addresses=tuple(addresses),
            facets={"event": 1},
        )

    recorded = InterviewAssessments.bind(
        prepared,
        account,
        origin="synthetic supplied placement",
        episodes={"focus": "target-specific"},
        assessments=(
            placed(first, 1, target, AddressWeight(kind="unresolved", weight=1)),
            placed(second, 1, AddressWeight(kind="general-knowledge", weight=1)),
            placed(repeat, 1, AddressWeight(kind="repetition", ref=first.id, weight=1)),
            placed(fourth, None, target),
        ),
    )
    drop = ScorePolicy(repetition_rule="ignore")
    result = score_interview(protocol, raw, "P", account, recorded, policy=drop)
    assert result.pooled.internal_ratio == 1 / 3 and result.pooled.coverage.observed == 3
    assert result.pooled.resolution.excluded_mass == 1
    profile = profile_interview(protocol, raw, "P", account, recorded)
    assert profile.measures.post_probe_target_share == 0.5
    assert profile.measures.episodic_density_per_word == 2 / 6
    output.mkdir(parents=True, exist_ok=False)
    publish_json(output / "detail-proposal.json", proposal)
    for name, record in (
        ("account", account),
        ("assessments", recorded),
        ("ignore-repetitions", drop),
        ("scores", result),
        ("unit-profile", profile),
    ):
        publish_json(output / f"{name}.json", record.model_dump(mode="json"))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
