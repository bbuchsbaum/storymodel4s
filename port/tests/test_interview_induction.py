import hashlib
import json
import runpy
from pathlib import Path

import pytest

from storymodel.cli import main
from storymodel.interview import prepare_interview
from storymodel.interview_induction import EpisodeReadings, UnitReading, induce_episodes
from storymodel.interview_protocol import InterviewProtocol, InterviewTurn
from storymodel.model import Span


def inputs(lines, rows, **kwargs):
    raw = "\n".join(lines).encode()
    turns = []
    offset = 0
    for i, line in enumerate(lines):
        size = len(line.encode("utf-16-le")) // 2
        turns.append(
            InterviewTurn(id=str(i), speaker="P", spans=(Span(start=offset, end=offset + size),))
        )
        offset += size + 1
    protocol = InterviewProtocol(
        key="abstract",
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        speakers={"P": "participant", "Q": "participant"},
        turns=tuple(turns),
        export_permission="allowed",
    )
    prepared = prepare_interview(protocol, raw, "P")
    units = {u.unit: r for u, r in zip(prepared.units, rows, strict=True)}
    readings = EpisodeReadings.bind(
        prepared, origin="synthetic coding", units=units, cue=kwargs.pop("cue", ""), **kwargs
    )
    return protocol, raw, "P", readings


def coded(**kwargs):
    return UnitReading(function=kwargs.pop("function", "episodic-assertion"), **kwargs)


def test_top_tie_keeps_both_hypotheses_even_with_zero_alternative_margin():
    result = induce_episodes(
        *inputs(["another time AA", "another year BB"], [coded(), coded()], alternative_margin=0.0)
    )
    assert result.leaders == (1, 2)
    assert result.target is None
    assert [c.score for c in result.candidates] == [0.5, 0.5]
    assert result.alternatives == ()


def test_ambiguous_unit_is_evidence_for_neither_clusters_future_membership():
    result = induce_episodes(
        *inputs(
            ["AA", "another time BB", "CC", "then DD"],
            [
                coded(lemmas=("a",)),
                coded(lemmas=("b",)),
                coded(lemmas=("a", "b", "c")),
                coded(lemmas=("c",)),
            ],
        )
    )
    seed, other, both, last = result.placements
    assert (both.basis, both.clusters, both.seed_witness, both.digression_witness) == (
        "ambiguous",
        (0, 1),
        seed.unit,
        other.unit,
    )
    assert (last.basis, last.clusters) == ("unattached", (2,))
    assert [c.members for c in result.candidates] == [(seed.unit,), (other.unit,), (last.unit,)]
    assert result.candidates[0].prominence == 0.25


def test_zero_cutoff_requires_actual_evidence_and_shared_names_stay_typed():
    result = induce_episodes(
        *inputs(
            ["AA", "another time BB", "then CC", "then DD"],
            [
                coded(participants=("x",)),
                coded(locations=("y",)),
                coded(times=("x",)),
                coded(times=("x",)),
            ],
            continuity_threshold=0.0,
        )
    )
    seed, other, unattached, stay = result.placements
    assert unattached.basis == "unattached" and unattached.clusters == (2,)
    assert (stay.basis, stay.digression_witness) == ("continuity-stay", unattached.unit)
    assert (seed.clusters, other.clusters) == ((0,), (1,))


def test_discourse_coding_and_explicit_returns_take_precedence_over_overlap():
    rows = [
        coded(),
        coded(lemmas=("x",)),
        coded(function="source-monitoring", lemmas=("x",)),
        coded(function="summary", lemmas=("x",)),
        coded(function="not-assessed"),
    ]
    result = induce_episodes(
        *inputs(["AA", "another time BB", "anyway CC", "anyway DD", "last year EE"], rows)
    )
    assert [p.basis for p in result.placements] == [
        "seed",
        "other-episode-marker",
        "non-episodic",
        "explicit-return",
        "non-episodic",
    ]
    assert result.placements[-1].classification == "not-assessed"
    assert result.placements[-1].clusters == ()


def test_no_ranked_target_when_all_units_habitual_or_general():
    result = induce_episodes(*inputs(["usually AA", "everyone knows BB"], [coded(), coded()]))
    assert [p.classification for p in result.placements] == ["habitual", "general-fact"]
    assert result.target is None and result.leaders == () and result.candidates == ()


def test_cue_nomination_can_select_a_digression_and_returns_still_reference_seed():
    result = induce_episodes(
        *inputs(
            ["AA", "another time BB", "CC"],
            [coded(locations=("aa",)), coded(lemmas=("alphax",)), coded(locations=("aa",))],
            nominated_event="alphabet ALPHABET",
        )
    )
    seed, other, last = result.placements
    assert (last.basis, last.seed_witness) == ("continuity-return", seed.unit)
    assert (
        result.target,
        result.candidates[0].members,
        result.candidates[0].matched_cue_words,
    ) == (1, (other.unit,), ("alphabet",))


def test_boundaries_and_coverage_are_rechecked_on_consumption():
    protocol, raw, p, data = inputs(["AA"], [coded()])
    with pytest.raises(ValueError, match="another prepared interview"):
        induce_episodes(protocol, raw, "Q", data)
    with pytest.raises(ValueError, match="another prepared interview"):
        induce_episodes(protocol, raw, p, data, boundary="transcript")
    with pytest.raises(ValueError, match="one reading per"):
        induce_episodes(protocol, raw, p, data.model_copy(update={"units": {}}))
    with pytest.raises(ValueError, match="transcript bytes"):
        induce_episodes(protocol, b"BB", p, data)


def test_cli_checks_grants_and_replays_the_complete_result(tmp_path):
    protocol, raw, p, data = inputs(["AA"], [coded()], export_permission="allowed")
    protocol_path, raw_path, readings_path, output = (
        tmp_path / name for name in ("protocol", "raw", "readings", "episodes")
    )
    protocol_path.write_text(protocol.model_dump_json())
    raw_path.write_bytes(raw)
    readings_path.write_text(data.model_dump_json())
    args = list(map(str, (protocol_path, raw_path, p, readings_path)))
    assert main(["induce-interview-episodes", *args, "--output", str(output)]) == 0
    assert main(["verify-interview-episodes", *args, str(output)]) == 0
    altered = json.loads(output.read_text())
    altered["placements"][0]["clusters"] = [123]
    output.write_text(json.dumps(altered))
    assert main(["verify-interview-episodes", *args, str(output)]) != 0
    readings_path.write_text(
        data.model_copy(update={"export_permission": "denied"}).model_dump_json()
    )
    blocked = tmp_path / "blocked"
    assert main(["induce-interview-episodes", *args, "--output", str(blocked)]) != 0
    assert not blocked.exists()


@pytest.mark.parametrize(
    ("threshold", "basis"), [(0.25, "continuity-stay"), (0.25000000000000006, "unattached")]
)
def test_lexical_continuity_cutoff_is_inclusive(threshold, basis):
    result = induce_episodes(
        *inputs(
            ["AA", "another time BB", "then CC"],
            [coded(), coded(lemmas=("a", "b")), coded(lemmas=("b", "c", "d"))],
            continuity_threshold=threshold,
        )
    )
    assert result.placements[-1].basis == basis


def test_alternative_margin_is_strict_and_ranking_uses_exact_components():
    lines = ["AA", "another time BB"]
    rows = [coded(), coded()]
    exactly = induce_episodes(*inputs(lines, rows, alternative_margin=0.15))
    within = induce_episodes(*inputs(lines, rows, alternative_margin=0.15000000000000002))
    assert exactly.target == within.target == 0
    assert exactly.alternatives == () and within.alternatives == (1,)


def test_original_utf16_spans_and_uppercase_marker_after_astral_character():
    result = induce_episodes(*inputs(["😀 AA", "ANOTHER TIME BB", "anyway CC"], [coded()] * 3))
    assert [row.basis for row in result.placements] == [
        "seed",
        "other-episode-marker",
        "explicit-return",
    ]


def test_jvm_episode_placements_and_target_rankings():
    path = Path(__file__).parents[1] / "evidence/interview-induction/results.json"
    cases = json.loads(path.read_bytes())["cases"]
    assert {case["name"] for case in cases} == {
        "continuity-stay",
        "continuity-return",
        "unattached",
        "ambiguous",
        "top-nonseed-exact-tie",
    }
    bases = {
        "Seed": "seed",
        "OtherEpisodeMarker": "other-episode-marker",
        "ContinuityStay": "continuity-stay",
        "ContinuityReturn": "continuity-return",
        "Unattached": "unattached",
        "Ambiguous": "ambiguous",
    }
    for case in cases:
        ordered = case["input"]
        assert all(u["discourseFunction"] == "EpisodicAssertion" for u in ordered)
        # These sketches carry participant surface labels with no resolved entity IDs.
        rows = [
            coded(
                lemmas=tuple(u["lemmas"]), locations=tuple(u["locations"]), times=tuple(u["times"])
            )
            for u in ordered
        ]
        result = induce_episodes(*inputs([u["text"] for u in ordered], rows, cue=case["cue"]))
        expected = case["output"]
        for placed, ref in zip(result.placements, expected["placements"], strict=True):
            assert placed.basis == bases[ref["placementBasis"]], case["name"]
            assert placed.clusters == (
                (0, ref["cluster"]) if placed.basis == "ambiguous" else (ref["cluster"],)
            )
        if case["name"] == "top-nonseed-exact-tie":
            assert expected["selectedCluster"] == 1
            assert expected["alternativeClusters"] == [{"cluster": 2, "score": 0.7}]
            assert result.target is None and result.leaders == (1, 2)
            assert [c.score for c in result.candidates] == [0.7, 0.7]
        else:
            assert result.target == expected["selectedCluster"]
            assert result.alternatives == tuple(
                alt["cluster"] for alt in expected["alternativeClusters"]
            )


def test_runnable_example_refuses_a_protocol_that_denies_export(tmp_path):
    protocol, raw, _, _ = inputs(["AA"], [coded()])
    (tmp_path / "protocol.json").write_text(
        protocol.model_copy(update={"export_permission": "denied"}).model_dump_json()
    )
    (tmp_path / "transcript.txt").write_bytes(raw)
    output = tmp_path / "published"
    example = Path(__file__).parents[1] / "examples/interview_induction.py"
    with pytest.raises(PermissionError, match="protocol denies"):
        runpy.run_path(str(example))["main"](tmp_path, output)
    assert not output.exists()
