import json

from storymodel.artifacts import publish_json
from storymodel.cli import main
from storymodel.demo import example_account
from storymodel.narrative_windows import NarrativeWindowSpec, narrative_windows


def test_narrative_windows_cli_replays_and_detects_change(tmp_path):
    account = example_account()
    spec = NarrativeWindowSpec(
        document=account.documents[0].id,
        targets=(account.events[0].id,),
        family="situation",
        half_width=1,
        measure="length",
        reducer="mean",
    )
    expected = narrative_windows(account, spec)
    paths = [tmp_path / name for name in ("account.json", "spec.json", "result.json")]
    publish_json(paths[0], account.model_dump(mode="json"))
    publish_json(paths[1], spec.model_dump(mode="json"))
    args = [str(paths[0]), str(paths[1])]
    assert main(["narrative-windows", *args, "--output", str(paths[2])]) == 0
    assert json.loads(paths[2].read_bytes()) == expected.model_dump(mode="json")
    assert main(["verify-narrative-windows", *args, str(paths[2])]) == 0
    changed = expected.model_dump(mode="json")
    changed["rows"][0]["target"] = "changed"
    paths[2].write_text(json.dumps(changed))
    assert main(["verify-narrative-windows", *args, str(paths[2])]) == 2


def test_narrative_windows_denied_before_spec_read(tmp_path):
    account = example_account().model_copy(update={"export_permission": "denied"})
    path, output = tmp_path / "account.json", tmp_path / "output.json"
    publish_json(path, account.model_dump(mode="json"))
    assert main(["narrative-windows", str(path), "missing.json", "--output", str(output)]) == 2
    assert not output.exists()
