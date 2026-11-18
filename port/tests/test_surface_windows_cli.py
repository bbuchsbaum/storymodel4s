import json

from storymodel.accounts import make_account
from storymodel.artifacts import publish_json
from storymodel.cli import main
from storymodel.demo import example_account
from storymodel.model import Document, Span
from storymodel.surface_windows import SurfaceWindowSpec, surface_windows


def test_surface_windows_cli_replays_api_and_detects_change(tmp_path):
    account = example_account()
    spec = SurfaceWindowSpec(document=account.documents[0].id, width=2, edge="pad")
    expected = surface_windows(account, spec)
    paths = [tmp_path / name for name in ("account.json", "spec.json", "result.json")]
    publish_json(paths[0], account.model_dump(mode="json"))
    publish_json(paths[1], spec.model_dump(mode="json"))
    args = [str(paths[0]), str(paths[1])]
    assert main(["surface-windows", *args, "--output", str(paths[2])]) == 0
    assert json.loads(paths[2].read_bytes()) == expected.model_dump(mode="json")
    assert main(["verify-surface-windows", *args, str(paths[2])]) == 0
    changed = expected.model_dump(mode="json")
    changed["windows"][0]["padding"] += 1
    paths[2].write_text(json.dumps(changed))
    assert main(["verify-surface-windows", *args, str(paths[2])]) == 2


def test_surface_windows_denied_before_spec_read(tmp_path, capsys):
    denied = example_account().model_copy(update={"export_permission": "denied"})
    account = tmp_path / "account.json"
    output = tmp_path / "output.json"
    publish_json(account, denied.model_dump(mode="json"))
    assert main(["surface-windows", str(account), "missing.json", "--output", str(output)]) == 2
    assert "producer denies surface window export" in capsys.readouterr().err
    assert not output.exists()


def test_surface_windows_cli_replays_sparse_weighted_track_and_refuses_tampering(tmp_path):
    from storymodel.surface_windows import MeasuredWindowSpec, TokenFeatureTrack, TokenMeasurement

    document = Document.create("surface", "recall", "AA BB")
    account = make_account((document,), export_permission="allowed")
    track = TokenFeatureTrack(
        document=document.id,
        name="x",
        units="score",
        producer="p",
        receipt_sha256="0" * 64,
        observations=(
            TokenMeasurement(span=Span(start=0, end=2), status="observed", value=1, weight=1),
            TokenMeasurement(span=Span(start=3, end=5), status="observed", value=5, weight=3),
        ),
    )
    spec = MeasuredWindowSpec(track=track, width=2, reducer="weighted-mean")
    expected = surface_windows(account, spec)
    assert expected.windows[0].value == 4
    paths = [tmp_path / name for name in ("account.json", "spec.json", "result.json")]
    publish_json(paths[0], account.model_dump(mode="json"))
    publish_json(paths[1], spec.model_dump(mode="json"))
    args = [str(paths[0]), str(paths[1])]
    assert main(["surface-windows", *args, "--output", str(paths[2])]) == 0
    assert json.loads(paths[2].read_bytes()) == expected.model_dump(mode="json")
    raw = json.loads(paths[2].read_bytes())
    raw["spec"]["track"]["receipt_sha256"] = "1" * 64
    paths[2].write_text(json.dumps(raw))
    assert main(["verify-surface-windows", *args, str(paths[2])]) == 2
