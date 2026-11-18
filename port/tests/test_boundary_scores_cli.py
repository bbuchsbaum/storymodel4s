import json

from test_boundary_scores import case

from storymodel.artifacts import publish_json
from storymodel.boundary_scores import boundary_scores
from storymodel.cli import main


def test_boundary_scores_export_and_verified_replay(tmp_path):
    account, request = case()
    a, s, r = (tmp_path / k for k in ("account", "spec", "result"))
    publish_json(a, account.model_dump(mode="json"))
    publish_json(s, request.model_dump(mode="json"))
    assert main(["boundary-scores", str(a), str(s), "--output", str(r)]) == 0
    received = json.loads(r.read_bytes())
    assert received == boundary_scores(account, request).model_dump(mode="json")
    verify = ["verify-boundary-scores", str(a), str(s), str(r)]
    assert main(verify) == 0
    received["gaps"][0]["scores"][0]["raw_score"] = 100.0
    r.write_text(json.dumps(received))
    assert main(verify) == 2


def test_boundary_scores_respects_grant_before_spec_read(tmp_path, capsys):
    account, _ = case()
    path = tmp_path / "denied"
    publish_json(
        path, account.model_copy(update={"export_permission": "denied"}).model_dump(mode="json")
    )
    assert main(["boundary-scores", str(path), "absent", "--output", str(tmp_path / "out")]) == 2
    assert "denies" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()
