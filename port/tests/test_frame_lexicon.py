import pytest
from test_parser_replay import bound, recording

from storymodel.amr import decode_penman
from storymodel.frame_lexicon import FrameArgument, FrameLexicon, FrameSpec, starter_lexicon
from storymodel.parser_replay import (
    ParserBinding,
    replay_parser,
    replay_parser_pool,
    verify_parser_replay,
)
from storymodel.proposition import CustomParticipantRole, ParticipantRole
from storymodel.structural import StructuralProgram


def custom(tag="pag", gloss="synthetic control"):
    return FrameLexicon(
        version="local-1",
        frames=(
            FrameSpec(
                id="test-01",
                gloss=gloss,
                aliases=("exam",),
                arguments=(
                    FrameArgument(index=2, description="untyped"),
                    FrameArgument(index=1, description="participant", functional_tag=tag),
                    FrameArgument(index=0, description="required", required=True),
                ),
            ),
        ),
    )


def test_lexicon_identifies_semantic_content_and_refuses_colliding_definitions():
    lex = custom(" pag ")
    frame = lex.lookup("test-01")
    assert frame.argument(1).functional_tag == "PAG"
    assert lex.by_lemma("exam") == lex.by_lemma("test") == (frame,)
    reordered = FrameSpec.model_validate(
        {**frame.model_dump(), "arguments": tuple(reversed(frame.arguments))}
    )
    assert FrameLexicon(version=lex.version, frames=(reordered,)).sha256 == lex.sha256
    assert custom("PPT").sha256 != lex.sha256
    assert custom(gloss="different metadata").sha256 != lex.sha256
    with pytest.raises(ValueError, match="duplicate frame"):
        FrameLexicon(version="local", frames=(frame, frame))
    with pytest.raises(ValueError, match="duplicate argument"):
        FrameSpec(id="test-01", gloss="", arguments=(frame.arguments[0], frame.arguments[0]))
    with pytest.raises(ValueError):
        FrameSpec(id="not-a-roleset", gloss="")
    with pytest.raises(ValueError):
        FrameArgument(index=10, description="out of range")


def test_schema_findings_are_per_frame_and_inverse_edges_use_the_canonical_source():
    lex = custom(" custom-tag ")
    chart, _ = decode_penman(
        "(x / thing :ARG1-of (f / test-01 :ARG1 (y / yes) :ARG2 (z / tag) :ARG8 (n / novel-01)))",
        lexicon=lex,
    )
    roles = {r.to.id: r.role.normalized for r in chart.relations}
    assert (
        roles["x"] == roles["y"] == CustomParticipantRole(namespace="propbank", label="CUSTOM-TAG")
    )
    assert roles["z"] is roles["n"] is None
    assert {(f.kind, f.node, f.index, f.severity) for f in lex.check(chart)} == {
        ("unknown-frame", "n", None, "warning"),
        ("missing-required", "f", 0, "warning"),
        ("duplicate-argument", "f", 1, "error"),
        ("unlicensed-argument", "f", 8, "error"),
    }
    # An empty replacement has no licenses, even for a frame the starter knows.
    chart, _ = decode_penman(
        "(f / want-01 :ARG0 (x / item))", lexicon=FrameLexicon(version="empty", frames=())
    )
    assert chart.relations[0].role.normalized is None


def test_replay_receipt_binds_full_lexicon_including_unexercised_fields():
    account, q, r = recording()
    r["items"][0]["result"]["penman"] = "(f / test-01~e.0,2 :ARG1 (x / thing))"
    old, req, rep = bound(account, q, r)

    def binding(lex):
        return ParserBinding.model_validate(
            {**old.model_dump(), "schema_version": "storymodel.parser-binding/v2", "lexicon": lex}
        )

    a, b, c = (binding(lex) for lex in (custom(), custom("PPT"), custom(gloss="other")))
    runs = [replay_parser(account, item, req, rep) for item in (a, b, c)]
    obs = [run.attempts[0].observation for run in runs]
    assert [o.chart.relations[0].role.normalized for o in obs] == [
        ParticipantRole.AGENT,
        ParticipantRole.PATIENT,
        ParticipantRole.AGENT,
    ]
    assert obs[0].chart == obs[2].chart
    assert len({o.receipt_sha256 for o in obs}) == len({o.id for o in obs}) == 3
    assert all(run.attempts[0].frame_findings[0].kind == "missing-required" for run in runs)
    assert runs[0].lexicon_sha256 == a.lexicon.sha256
    with pytest.raises(ValueError, match="differs"):
        verify_parser_replay(account, c, req, rep, runs[0])
    denied = a.model_copy(update={"schema_version": "storymodel.parser-binding/v1"})
    with pytest.raises(ValueError, match="v2"):
        replay_parser(account, denied, req, rep)
    pooled = replay_parser_pool(account, ((a, req, rep), (c, req, rep)))
    assert set(pooled.unresolved[account.units[0].id]) == {obs[0].id, obs[2].id}
    program = StructuralProgram()
    assert program.features(obs[0].chart).distance(program.features(obs[1].chart)) > 0


def test_bundled_starter_keeps_tagged_and_untagged_arguments():
    lex = starter_lexicon()
    assert lex.version == "starter-0.1"
    assert lex.lookup("enter-01").argument(1).role is ParticipantRole.PATIENT
    assert lex.lookup("go-02").argument(4).role is None
    assert lex.lookup("go-02").argument(2) is None
    assert sum(a.functional_tag is not None for f in lex.frames for a in f.arguments) == 70


def test_check_and_conversion_revalidate_supplied_lexicons():
    lex = custom()
    forged = lex.model_copy(update={"frames": (lex.frames[0], lex.frames[0])})
    chart, _ = decode_penman("(f / test-01)", lexicon=lex)
    with pytest.raises(ValueError, match="duplicate frame"):
        forged.check(chart)
    with pytest.raises(ValueError, match="duplicate frame"):
        decode_penman("(f / test-01)", lexicon=forged)


def test_python_replays_scala_frame_normalization_and_schema_findings():
    import json
    from pathlib import Path

    witness = json.loads(
        (Path(__file__).parents[1] / "evidence/frame-lexicon/frame-lexicon-jvm.json").read_bytes()
    )
    lexicon = FrameLexicon(
        version="frame-lexicon-evidence-1",
        frames=tuple(
            FrameSpec(
                id=frame,
                gloss="",
                arguments=(
                    FrameArgument(
                        index=0, description="role", functional_tag=tag, required=required
                    ),
                ),
            )
            for frame, tag, required in (
                ("tagged-01", " pag ", False),
                ("custom-01", " x-new ", False),
                ("padded-01", "\u00a0PAG\u00a0", False),
                ("untagged-01", None, False),
                ("required-01", None, True),
            )
        ),
    )
    assert starter_lexicon().model_dump(mode="json") == witness["starter_lexicon"]
    frames = {
        "known-tag": "tagged-01",
        "custom-tag": "custom-01",
        "nbsp-tag": "padded-01",
        "untagged": "untagged-01",
        "unknown-frame": "absent-01",
        "abstract-91": "have-org-role-91",
    }
    assert {row["name"] for row in witness["normalization"]} == frames.keys()
    for row in witness["normalization"]:
        name = row["name"]
        chart, _ = decode_penman(
            f"(f / {frames[name]} :ARG0 (x / entity))",
            lexicon=starter_lexicon() if name == "abstract-91" else lexicon,
        )
        role = chart.relations[0].role.normalized
        if isinstance(role, CustomParticipantRole):
            value = {"kind": "Custom", "namespace": role.namespace, "label": role.label}
        else:
            value = {"kind": role.value.title()} if role is not None else None
        assert value == row["normalized"]
    graphs = {
        "duplicate": "(d / tagged-01 :ARG0 (x / entity) :ARG0 (y / entity))",
        "unlicensed": "(u / tagged-01 :ARG7 (x / entity))",
        "missing-required": "(r / required-01)",
        "unknown-frame": "(z / absent-01)",
    }
    names = {
        "duplicate-argument": "DuplicateArgument",
        "unlicensed-argument": "UnlicensedArgument",
        "missing-required": "MissingRequiredArgument",
        "unknown-frame": "UnknownFrame",
    }
    assert {row["name"] for row in witness["schema_checker"]} == graphs.keys()
    for row in witness["schema_checker"]:
        chart, _ = decode_penman(graphs[row["name"]], lexicon=lexicon)
        assert [
            {"finding": names[f.kind], "severity": f.severity.title()} for f in lexicon.check(chart)
        ] == row["findings"]


def test_custom_tags_preserve_unicode_spacing_and_empty_tags_are_untyped():
    assert custom(" pag ").frames[0].argument(1).role is ParticipantRole.AGENT
    padded = "\u00a0PAG\u00a0"
    assert custom(padded).frames[0].argument(1).role == CustomParticipantRole(
        namespace="propbank", label=padded
    )
    for blank in ("", " \t\n", "\x00"):
        assert custom(blank).frames[0].argument(1).role is None


def test_schema_findings_group_duplicates_then_unlicensed_then_missing():
    lex = custom()
    graph, _ = decode_penman(
        "(f / test-01 :ARG3 (a / aa) :ARG6 (b / bb) :ARG6 (c / cc))", lexicon=lex
    )
    assert [(x.kind, x.index) for x in lex.check(graph)] == [
        ("duplicate-argument", 6),
        ("unlicensed-argument", 3),
        ("unlicensed-argument", 6),
        ("missing-required", 0),
    ]
