import json
import subprocess
import sys
from pathlib import Path

from storymodel.cli import main
from storymodel.local_evidence import AccountInferenceResult

PILOT = Path(__file__).resolve().parents[1]


def test_chart_roles_survive_retrieval_local_pricing_decoding_and_cli_replay(
    tmp_path: Path,
) -> None:
    output = tmp_path / "example"
    run = subprocess.run(
        [sys.executable, str(PILOT / "examples/chart_role_alignment.py"), str(output)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stderr
    source = json.loads((output / "source.json").read_bytes())
    target = source["states"][0]["id"]
    for name, status, kind in (
        ("faithful", "no-exchange", "source"),
        ("swapped", "exchanged", "distorted"),
        ("missing", "incomplete-roles", "source"),
    ):
        result = AccountInferenceResult.model_validate_json(
            (output / f"{name}-inference.json").read_bytes()
        )
        (retrieval,) = result.evidence.retrieval
        assert retrieval.status == "ranked" and target in [n.target for n in retrieval.nominations]
        cell = next(c for c in result.evidence.cells if c.target == target)
        assert cell.terms["semantic"] == 0
        witness = cell.gate_members[0].role_exchange
        assert witness.status == status
        assert cell.state.kind == kind and result.inference.best_path == (cell.state.id,)
        if name == "swapped":
            assert (witness.agent_to_patient, witness.patient_to_agent) == (("aa",), ("bb",))
            assert cell.state.facets == ("role-reversal",)
        assert (
            main(
                [
                    "verify-chart-construction",
                    *(
                        str(output / f"{name}-{file}.json")
                        for file in ("base", "charts", "plan", "construction")
                    ),
                ]
            )
            == 0
        )
    assert (
        main(
            [
                "verify-account-inference",
                str(output / "source.json"),
                str(output / "swapped.json"),
                str(output / "swapped-spec.json"),
                str(output / "swapped-inference.json"),
            ]
        )
        == 0
    )
