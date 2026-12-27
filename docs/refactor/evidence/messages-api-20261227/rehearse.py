"""Exercise the direct API route against fake HTTPS, then import and replay using the real JVM."""
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / "tools/preview"), str(ROOT / "tools/agentmapping")]
import make_pack
import run_study
import test_run_export as fixture
from test_messages_api import ENV, PROFILE, reply


def require(ok):
    if not ok:
        raise SystemExit("direct API rehearsal failed")


def run(root):
    raw, pack, out, clone = (root / p for p in ("empty", "api pack", "result", "repacked"))
    raw.mkdir()
    selection = ["--provider", PROFILE]
    require(make_pack.main([str(fixture.RETRIED / "export"), str(raw), str(pack), *selection]) == 0)
    fake = Mock()
    response = fake.return_value.getresponse.return_value
    response.status = 200
    response.read.side_effect = [json.dumps(reply(t)).encode()
                                 for chunk in fixture.RETRIED_REPLIES for t in chunk]
    with (patch("http.client.HTTPSConnection", fake),
          patch.object(run_study.client, "call", side_effect=AssertionError("CLI")),
          patch.dict(os.environ, ENV)):
        require(run_study.main([str(pack), str(out), "--jobs", "1", *selection]) == 0)
        require(fake.call_count == 3)
    receipt = run_study.read_saved(out)
    require((receipt["provider"], receipt["modelCalls"], receipt["retriedChunks"],
             receipt["failedChunks"]) == (PROFILE, 3, 1, 0))
    bundle = json.loads(next((out / "bundles").glob("*.bundle.json")).read_bytes())
    require(bundle["provenance"]["provider"] == PROFILE)
    rows = run_study.bundle_table.read_table(out / run_study.TABLE)
    require([x["referent_scene"] for x in rows] == [10, 30, 30])
    with (patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}),
          patch("http.client.HTTPSConnection", side_effect=AssertionError("HTTP")),
          patch.object(run_study.client, "call", side_effect=AssertionError("CLI"))):
        require(make_pack.main([str(pack / "export"), str(pack / "cache"), str(clone),
                                *selection]) == 0)
        require(run_study.main([str(clone), "--verify", str(out)]) == 0)
        record = next((clone / "cache").glob("*.json"))
        record.unlink()
        require(run_study.main([str(clone), "--verify", str(out)]) == 2)
    print("rehearsal passed: 3 simulated exchanges, 1 parse retry, 3 units, 0 network calls")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="messages test ") as directory:
        run(Path(directory))
