"""Exercise the public ZIP with a restricted PATH and the synthetic example only."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def require(ok, message):
    if not ok:
        raise SystemExit(message)


# Only the fixture and the mock live in the checkout. Load the tested modules from the ZIP.
MESSAGES = """
import runpy, sys
from pathlib import Path
sys.path.insert(0, str(Path("tools/preview").resolve()))
import make_pack, run_study, messages_api, run_export
for module in (make_pack, run_study, messages_api, run_export):
    if Path.cwd() not in Path(module.__file__).resolve().parents:
        raise SystemExit("foreign study module")
runpy.run_path(sys.argv[1], run_name="__main__")
"""


def run(archive, base):
    # Use the same Java and Python as the caller, with neither sbt nor a model client.
    bindir = base / "bin"
    bindir.mkdir()
    # A hosted worker may already have sbt in /usr/bin. Admit only these executables.
    for name in ("python3", "java", "sh", "cat", "dirname", "unzip"):
        tool = sys.executable if name == "python3" else shutil.which(name)
        require(tool, f"missing installation prerequisite: {name}")
        (bindir / name).symlink_to(Path(tool).resolve())
    env = {"PATH": str(bindir), "HOME": str(base), "TMPDIR": str(base),
           "LC_ALL": "C", "PYTHONUTF8": "1"}
    for name in ("sbt", "claude"):
        require(shutil.which(name, path=env["PATH"]) is None, "use a minimal PATH")
    digest = hashlib.sha256()
    with archive.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    expected = digest.hexdigest() + "  " + archive.name + "\n"
    require(archive.with_suffix(".zip.sha256").read_text(encoding="ascii") == expected,
            "wrong sidecar or archive")
    root = base / archive.stem
    work = base / "study with spaces"
    work.mkdir()

    def command(*args, cwd=root, status=0):
        done = subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL)
        require(done.returncode == status, "unexpected exit from " + str(args[0]))

    command("java", "-version", cwd=base)
    command("python3", "--version", cwd=base)
    command("unzip", "-q", str(archive), cwd=base)
    verify = ["python3", "-B", "tools/preview/installed_runtime.py"]
    command(*verify)
    command("sh", "runtime/bin/storymodel4s", "--help")
    revision = (root / "COMMIT").read_text(encoding="ascii").strip()
    require(archive.stem == "storymodel4s-preview-" + revision[:12], "archive revision")
    command("python3", "-B", "tools/preview/make_pack.py", "examples/agent-study/export",
            "examples/agent-study/cache", work / "pack")
    study = ["python3", "-B", "tools/preview/run_study.py", work / "pack"]
    command(*study, work / "run", "--offline")
    command(*study, "--verify", work / "run")
    scene = json.loads((work / "run/receipt.json").read_bytes())
    require(scene["offline"] is True and scene["repository"]["commit"] == revision
            and [len(scene["sessions"]), scene["table"]["rows"], scene["table"]["unresolvedRows"],
                 scene["modelCalls"], scene["failedChunks"]] == [3, 14, 0, 0, 0], "scene receipt")
    views = ["python3", "-B", "tools/agentmapping/replay_detail_views.py"]
    command(*views, "ferry", work / "views", "--data", work)
    command("python3", "-B", "tools/agentmapping/check_detail_fixture.py", work / "views/tables")
    detail = json.loads((work / "views/receipt.json").read_bytes())
    require([detail[name] for name in ("sessions", "admittedAtoms", "conditionalMembers",
                                       "sourceRows", "modelCalls")] == [3, 17, 18, 6, 0],
            "detail receipt")
    fake = Path(__file__).resolve().parents[1] / "messages-api-20261227/rehearse.py"
    command("python3", "-I", "-B", "-c", MESSAGES, str(fake))
    command(*views, "friends", work / "foreign", "--data", work, status=2)
    require(not (work / "foreign.logs").exists(), "private inputs must require a checkout")
    # Corrupt the disposable extracted copy, preserving size, and check refusal before Java.
    with (root / "runtime/lib/0000.jar").open("r+b") as jar:
        byte = jar.read(1)[0]
        jar.seek(0)
        jar.write(bytes([byte ^ 1]))
    command(*verify, status=1)
    command(*study, work / "damaged", "--offline", status=2)
    require(not (work / "damaged").exists(), "changed JAR reached the study")
    print(f"passed source={revision} scenes=14 details=17 members=18 modelCalls=0")


if __name__ == "__main__":
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="preview installation ") as directory:
        run(Path(sys.argv[1]).resolve(), Path(directory).resolve())
