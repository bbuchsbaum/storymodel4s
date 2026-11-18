import json
import subprocess
import sys
from pathlib import Path

import pytest
from test_local_evidence import rich

from storymodel.cli import main

PILOT = Path(__file__).resolve().parents[1]


def test_proposition_reference_example_replays_and_detects_change(tmp_path: Path) -> None:
    output = tmp_path / "example"
    run = subprocess.run(
        [sys.executable, str(PILOT / "examples/proposition_reference.py"), str(output)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stderr
    args = [str(output / name) for name in ("source.json", "recall.json", "spec.json")]
    assert main(["proposition-reference", *args, "--output", str(output / "cli.json")]) == 0
    assert json.loads((output / "cli.json").read_bytes()) == json.loads(
        (output / "result.json").read_bytes()
    )
    assert main(["verify-proposition-reference", *args, str(output / "result.json")]) == 0
    changed = json.loads((output / "result.json").read_bytes())
    changed["units"][0]["claims"][0]["situation"] = "state:changed"
    (output / "changed.json").write_text(json.dumps(changed))
    assert main(["verify-proposition-reference", *args, str(output / "changed.json")]) == 2


@pytest.mark.parametrize("denied", ["source", "recall"])
def test_proposition_reference_denied_export_writes_nothing(tmp_path: Path, capsys, denied) -> None:
    paths = []
    for side in ("source", "recall"):
        account = rich(side, "AA", (), (), grant="denied" if side == denied else "allowed")
        path = tmp_path / (side + ".json")
        path.write_text(account.model_dump_json())
        paths.append(str(path))
    output = tmp_path / "output.json"
    assert main(["proposition-reference", *paths, "missing", "--output", str(output)]) == 2
    assert f"producer denies {denied} inference export" in capsys.readouterr().err
    assert not output.exists()
