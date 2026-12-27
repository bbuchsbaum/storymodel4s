"""Verify a local preview and dispatch its offline Scala commands without sbt."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

SCHEMA = "storymodel4s.study-preview/v1"
MARKER = "PREVIEW.json"
HOME = "STORYMODEL4S_PREVIEW_HOME"
MAIN = "storymodel4s.pipeline.agentmapping."
COMMANDS = {"agentHarnessImport", "agentStudyPrepare", "agentStudyBundle",
            "agentDetailStudyExport", "agentDetailBinding"}
INVALID = (KeyError, AttributeError, TypeError, OSError, ValueError, RecursionError)


def require(test, why):
    if not test:
        raise ValueError(why)


def distinct(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate manifest field")
    return result


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def member(root, name):
    require(isinstance(name, str) and "\\" not in name and not any(ord(c) < 32 for c in name)
            and all(c not in ("", ".", "..") for c in name.split("/")), "unsafe member name")
    path = root / name
    require(path.resolve() == path and path.is_file(), "missing or redirected member")
    return path


def read(root, name):
    return json.loads(member(root, name).read_bytes(), object_pairs_hook=distinct)


def inventory(root, entries):
    result = {}
    for entry in entries:
        name = entry["path"]
        path = member(root, name)
        require(name not in result and type(entry["bytes"]) is int
                and path.stat().st_size == entry["bytes"]
                and re.fullmatch("[0-9a-f]{64}", entry["sha256"]), "invalid member")
        result[name] = entry["sha256"]
    return result


def runtime_files(root, revision):
    """Cross-check the staged distribution, class path and attribution before using any JAR."""
    manifest_bytes = member(root, "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes, object_pairs_hook=distinct)
    origins_bytes = member(root, "dependency-provenance.json").read_bytes()
    origins = json.loads(origins_bytes, object_pairs_hook=distinct)
    require(manifest["schemaVersion"] == "storymodel4s-cli-distribution/v1"
            and origins["schemaVersion"] == "storymodel4s-cli-dependencies/v1"
            and manifest["source"] == origins["source"] == revision, "foreign JVM build")
    files = inventory(root, manifest["files"])
    classpath = member(root, "classpath.txt").read_bytes()
    require(hashlib.sha256(origins_bytes).hexdigest() == files["dependency-provenance.json"]
            and hashlib.sha256(classpath).hexdigest() == files["classpath.txt"],
            "JVM metadata differs")
    jars = classpath.decode("utf-8").splitlines()
    require(jars and jars == manifest["classpath"] == [f"{i:04d}.jar" for i in range(len(jars))]
            and len(jars) == len(origins["classpath"]), "invalid class path")
    names = {"LICENSE", "README.txt", "bin/storymodel4s", "classpath.txt",
             "dependency-provenance.json"}
    for jar, production in zip(jars, origins["classpath"]):
        path = "lib/" + jar
        require(production["path"] == path and production["sha256"] == files[path],
                "JAR provenance differs")
        names.add(path)
        for notice in production["notices"]:
            name = notice["path"]
            require(name.startswith("notices/") and name not in names
                    and files[name] == notice["sha256"], "notice provenance differs")
            names.add(name)
    require(names == set(files), "unexpected JVM member list")
    files["manifest.json"] = hashlib.sha256(manifest_bytes).hexdigest()
    return files


def verify(root):
    root = root.resolve()
    require(os.pathsep not in str(root), "class path delimiter in installation path")
    doc = read(root, MARKER)
    revision = doc["source"]
    require(doc["schema"] == SCHEMA and re.fullmatch("[0-9a-f]{40}", revision)
            and member(root, "COMMIT").read_text(encoding="ascii") == revision + "\n",
            "inconsistent preview revision")
    files = inventory(root, doc["files"])
    expected = {"runtime/" + name: value for name, value
                in runtime_files(root / "runtime", revision).items()}
    require(expected == {k: v for k, v in files.items() if k.startswith("runtime/")},
            "JVM and preview manifests disagree")
    require({"COMMIT", "README.md", "LICENSE", "tools/preview/run_study.py",
             "tools/preview/installed_runtime.py", "tools/agentmapping/replay_detail_views.py"}
            <= files.keys(), "incomplete preview")
    for name, expected in files.items():
        require(sha(root / name) == expected, "preview file differs")
    return revision, len(files)


def arguments(command):
    """Decode only the existing preview command grammar. No string is run by a shell."""
    words = shlex.split(command, comments=False, posix=True)
    require(len(words) >= 2 and words[0] == "pipeline/runMain"
            and words[1].startswith(MAIN), "unexpected command")
    task = words[1][len(MAIN):]
    require(task in COMMANDS, "not an offline preview command")
    return [task, *words[2:]]


class Runtime:
    """A checked local installation. Arguments are passed to the existing Java launcher."""

    def __init__(self, root, revision):
        self.root = root.resolve()
        source, _ = verify(self.root)
        require(revision is None or revision == source, "preview and checkout differ")
        self.launcher = self.root / "runtime/bin/storymodel4s"

    def run(self, commands, log, environment):
        for args in [arguments(c) for c in commands]:
            done = subprocess.run(
                ["/bin/sh", str(self.launcher), *args], cwd=self.root,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=environment)
            if done.returncode:
                return done.returncode
        return 0


def discover(root, repository):
    root = Path(root).resolve()
    if (root / MARKER).is_file() or (root / "runtime/manifest.json").is_file():
        return Runtime(root, None)
    home = os.environ.get(HOME)
    if not home:
        return None
    # A private replay still needs the checkout's committed split files and their guards.
    repo = repository()
    require(repo["state"] == "git" and repo["dirty"] is False and repo["commit"],
            "use a clean checkout of the installed revision")
    return Runtime(Path(home), repo["commit"])


if __name__ == "__main__":
    try:
        source, count = verify(Path(__file__).resolve().parents[2])
    except INVALID:
        sys.exit("refused: missing, changed or inconsistent preview. Check the archive checksum.")
    print(f"verified source={source} files={count}")
