"""Rebuild the same invented ferry account under two disjoint binding instructions."""
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "tools/agentmapping"))
import detail_account as account
import detail_fixture as fixture
import detail_views as views
import replay_detail_views as demo
import run_export
from detail_account import require


def exercise(root):
    # Keep logs available in the output directory if a replay fails.
    logs, new = root / "logs", root / "new"
    logs.mkdir()
    new.mkdir()
    demo.ferry(root, logs)
    src = root / "work"
    scene = src / "scene"
    records = src / "recordings"

    def closed(mode, *targets):
        return demo.task("agentDetailBinding", "--recipe", account.CLOSED_RECIPE, mode,
                         scene / "source.csv", scene / "parts.json", scene, records,
                         demo.PROVIDER, src / "detail-export", src / "inputs.json", "-",
                         fixture.MODEL, *targets)

    export = new / "binding-export"
    demo.build(logs / "export.log", [closed("export", export)])
    a = json.loads((src / "binding-export/index.json").read_bytes())
    b = run_export.load_export(str(export))[0]
    require("promptRecipe" not in a and b["promptRecipe"] == account.CLOSED_RECIPE, "recipe")
    require(a["systemSha256"] != b["systemSha256"] == account.CLOSED_SYSTEM, "system")
    require(a["sessions"] == b["sessions"], "different questions")
    saved = new / "accounts"
    negative = logs / "original-only.log"
    code, _ = demo.run_study.run_sbt("sbt", [closed("replay", saved)], negative)
    require(code != 0 and not saved.exists()
            and "unavailable or invalid binding recording" in negative.read_text(), "cross-replay")
    fixture.record(new, "binding")
    demo.build(logs / "rebuild.log", [
        demo.task("agentHarnessImport", new / "binding-cache", records),
        closed("replay", saved), closed("verify", saved),
        closed("bundle", saved, new / "bundles"),
        demo.binding("replay", src, scene, src / "inputs.json", "-", fixture.MODEL,
                     new / "original-again")])
    original = views.load_set(root / "bundles", src / "accounts")
    rebuilt = views.load_set(new / "bundles", saved)
    require(len(original) == len(rebuilt) == 3, "incomplete example")
    for old, current in zip(original, rebuilt):
        require(old[0]["bindings"] == current[0]["bindings"], "decisions changed")
        require(old[0]["provenance"]["indexSha256"] != current[0]["provenance"]["indexSha256"],
                "index digest collision")
        require(set(c["key"] for c in old[0]["provenance"]["chunks"]).isdisjoint(
            c["key"] for c in current[0]["provenance"]["chunks"]), "wrong recording domain")
    try:
        views.common_producer([original[0], rebuilt[1]])
    except ValueError as exc:
        require(str(exc) == "incompatible producer conditions", "unexpected failure")
    else:
        raise AssertionError("mixed recipes pooled")
    for path in (src / "accounts").iterdir():
        require(path.read_bytes() == (new / "original-again" / path.name).read_bytes(),
                "old replay changed")
    print("verified 3 sessions, disjoint recordings, identical scripted decisions, "
          "unchanged original accounts, mixed pooling refused, modelCalls=0")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        destination = Path(sys.argv[1]).resolve()
        destination.mkdir(mode=0o700)
        exercise(destination)
    elif len(sys.argv) == 1:
        with tempfile.TemporaryDirectory(prefix="binding-recipe-") as temp:
            exercise(Path(temp))
    else:
        raise SystemExit("usage: rehearse.py [NEW_SYNTHETIC_OUTPUT_DIRECTORY]")
