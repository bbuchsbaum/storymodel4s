"""Source-wide title summaries preserve title provenance and scope boundaries."""

import json

import pytest

from storymodel.accounts import make_account
from storymodel.claim_basis import ClaimCredence
from storymodel.cli import main
from storymodel.hierarchy import HierarchyGroup, HierarchyRef, prepare_hierarchy
from storymodel.model import Document, Span, Support, Unit
from storymodel.segment_summaries import StatedSummary
from storymodel.source_transitions import SourceProjectionPolicy
from storymodel.story_title import (
    NO_TITLE,
    TITLE_RULE,
    TITLE_UNESTABLISHED,
    StoryTitleRequest,
    derive_story_title,
    verify_story_title,
)


def source(text="quartz"):
    document = Document.create("not-a-title.txt", "source", text)
    length = len(text.encode("utf-16-le")) // 2
    whole = Support(document=document.id, spans=(Span(start=0, end=length),))
    return make_account(
        (document,), units=(Unit(kind="row", support=whole),), export_permission="allowed"
    )


def test_attributed_caller_title_reaches_full_root_with_a_rule_determined_hypothesis(tmp_path):
    account = source()
    request = StoryTitleRequest.for_source(
        account,
        document=account.documents[0].id,
        root=account.units[0].id,
        title="The Quartz Tale",
        title_origin="cataloguer-17",
    )
    result = derive_story_title(account, request)
    assert result.coverage == "covered"
    assert result.projection is not None
    assert result.projection.schema_version == "storymodel.source-projection/v4"
    assert isinstance(result.summary, StatedSummary)
    assert result.summary.text == "The Quartz Tale"
    assert result.summary.status == "hypothesized"
    assert result.summary.origin == "cataloguer-17"
    assert result.summary.procedure == TITLE_RULE
    assert result.summary.credence == ClaimCredence(determining_rule=TITLE_RULE)
    assert result.summary.credence.calibrated is None
    verify_story_title(account, request, result)
    account_path, request_path, output_path = (
        tmp_path / name for name in ("source.json", "title.json", "out.json")
    )
    account_path.write_text(account.model_dump_json())
    request_path.write_text(request.model_dump_json())
    assert (
        main(["story-title", str(account_path), str(request_path), "--output", str(output_path)])
        == 0
    )
    assert json.loads(output_path.read_text()) == result.model_dump(mode="json")
    assert main(["verify-story-title", str(account_path), str(request_path), str(output_path)]) == 0


@pytest.mark.parametrize(
    ("title", "origin", "reason"),
    [(None, None, NO_TITLE), ("unestablished words", None, TITLE_UNESTABLISHED)],
)
def test_no_title_and_unestablished_title_abstain_distinctly_without_outputting_text(
    title, origin, reason
):
    account = source()
    request = StoryTitleRequest.for_source(
        account,
        document=account.documents[0].id,
        root=account.units[0].id,
        title=title,
        title_origin=origin,
    )
    result = derive_story_title(account, request)
    assert (result.coverage, result.abstention_reason, result.summary) == (
        "abstained",
        reason,
        None,
    )
    assert result.resolution is not None and result.projection is not None
    assert "unestablished words" not in result.model_dump_json()


def test_child_scope_and_stale_input_are_not_promoted_to_story_title():
    account = source("first\nsecond")
    document = account.documents[0]
    left = Unit(kind="row", support=Support(document=document.id, spans=(Span(start=0, end=6),)))
    right = Unit(kind="row", support=Support(document=document.id, spans=(Span(start=6, end=12),)))
    account = make_account((document,), units=(left, right), export_permission="allowed")
    group = HierarchyGroup(
        key="story",
        kind="story",
        members=(
            HierarchyRef(kind="anchor", key=left.id),
            HierarchyRef(kind="anchor", key=right.id),
        ),
    )
    hierarchy = prepare_hierarchy(account, (group,))
    policy = SourceProjectionPolicy(recipe="account-source-layers/v2", hierarchy=hierarchy)
    from storymodel.hierarchy import build_hierarchy

    root = build_hierarchy(account, hierarchy).root
    assert root is not None
    request = StoryTitleRequest.for_source(
        account,
        document=document.id,
        root=root,
        title="Whole",
        title_origin="editor",
        projection=policy,
    )
    assert derive_story_title(account, request).coverage == "covered"
    child = request.model_copy(update={"root": left.id})
    with pytest.raises(ValueError, match="root segment"):
        derive_story_title(account, child)
    changed = source("different")
    with pytest.raises(ValueError, match="another account snapshot"):
        derive_story_title(changed, request)


def test_whitespace_only_row_gaps_cover_the_document_but_content_gaps_do_not():
    document = Document.create("source", "source", "first second")
    left = Unit(kind="row", support=Support(document=document.id, spans=(Span(start=0, end=5),)))
    right = Unit(kind="row", support=Support(document=document.id, spans=(Span(start=6, end=12),)))
    account = make_account((document,), units=(left, right), export_permission="allowed")
    group = HierarchyGroup(
        key="story",
        kind="story",
        members=(
            HierarchyRef(kind="anchor", key=left.id),
            HierarchyRef(kind="anchor", key=right.id),
        ),
    )
    hierarchy = prepare_hierarchy(account, (group,))
    policy = SourceProjectionPolicy(recipe="account-source-layers/v2", hierarchy=hierarchy)
    from storymodel.hierarchy import build_hierarchy

    root = build_hierarchy(account, hierarchy).root
    assert root is not None
    prepared = StoryTitleRequest.for_source(
        account,
        document=document.id,
        root=root,
        title="Whole",
        title_origin="editor",
        projection=policy,
    )
    assert derive_story_title(account, prepared).summary is not None
    content_right = Unit(
        kind="row", support=Support(document=document.id, spans=(Span(start=7, end=12),))
    )
    content_gap = make_account(
        (document,), units=(left, content_right), export_permission="allowed"
    )
    content_group = HierarchyGroup(
        key="story",
        kind="story",
        members=(
            HierarchyRef(kind="anchor", key=left.id),
            HierarchyRef(kind="anchor", key=content_right.id),
        ),
    )
    content_hierarchy = prepare_hierarchy(content_gap, (content_group,))
    content_policy = SourceProjectionPolicy(
        recipe="account-source-layers/v2", hierarchy=content_hierarchy
    )
    content_root = build_hierarchy(content_gap, content_hierarchy).root
    assert content_root is not None
    with pytest.raises(ValueError, match="leaves source content"):
        StoryTitleRequest.for_source(
            content_gap,
            document=document.id,
            root=content_root,
            title="Whole",
            title_origin="editor",
            projection=content_policy,
        )


@pytest.mark.parametrize("title", ["bad/path", "line\x85break", "😀" * 101])
def test_invalid_attributed_title_refuses_but_unattributed_string_abstains(title):
    account = source()
    kwargs = dict(document=account.documents[0].id, root=account.units[0].id, title=title)
    with pytest.raises(ValueError, match="caller-supplied"):
        StoryTitleRequest.for_source(account, title_origin="catalog", **kwargs)
    request = StoryTitleRequest.for_source(account, **kwargs)
    result = derive_story_title(account, request)
    assert result.abstention_reason == TITLE_UNESTABLISHED
    assert title not in result.model_dump_json()


def test_blank_source_label_cannot_establish_a_story_title():
    account = source()
    with pytest.raises(ValueError, match="origin"):
        StoryTitleRequest.for_source(
            account,
            document=account.documents[0].id,
            root=account.units[0].id,
            title="Something",
            title_origin="  ",
        )
