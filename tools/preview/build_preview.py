"""Combine one reviewed Git tree and its staged JVM distribution. Publish nothing."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

import installed_runtime as runtime
from installed_runtime import require

ROOT = Path(__file__).resolve().parents[2]
# Only this admitted synthetic file set can ship. An extra tracked cache record also changes it.
EXAMPLE = "9b48ab5e3a6eaa6dcdf5f6754f7a8e401fa5ac32e9b69e6c68744870fd340982"
SCRIPTS = {
    "preview": ("installed_runtime", "make_pack", "run_study"),
    "agentmapping": (
        "accuracy", "bundle_table", "check_detail_fixture", "compare_bundles",
        "compare_sherlock", "detail_account", "detail_demo", "detail_designs",
        "detail_fixture", "detail_onsets", "detail_views", "friends_study", "messages_api",
        "read_bundle", "replay_detail_views", "run_export", "study_bundle", "subscription_cli",
    ),
    "corpus": ("xlsx_rows",),
    "recall-study": ("friends_guard", "sealed_split"),
}


def git(*args):
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    return subprocess.check_output(["git", *args], cwd=ROOT, env=env)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source_files(commit):
    def blob(path):
        return git("cat-file", "blob", commit + ":" + path)

    names = git("ls-tree", "-r", "--name-only", "-z", commit,
                "--", "examples/agent-study").decode().split("\0")
    example = {name: blob(name) for name in names if name}
    index = [[k, digest(v)] for k, v in sorted(example.items())]
    require(digest(json.dumps(index, separators=(",", ":")).encode()) == EXAMPLE,
            "review the changed example before packaging")
    scripts = ["tools/" + folder + "/" + script + ".py"
               for folder, group in SCRIPTS.items() for script in group]
    files = {name: blob(name) for name in scripts}
    files.update(example)
    files["COMMIT"] = (commit + "\n").encode("ascii")
    files["LICENSE"] = blob("LICENSE")
    guide = blob("docs/guide/install-preview.md")
    files["README.md"] = guide.replace(b"/blob/main/", b"/blob/" + commit.encode("ascii") + b"/")
    return files


def write(archive, base, name, item):
    require(not name.startswith("/") and "\\" not in name
            and all(c not in ("", ".", "..") for c in name.split("/")), "unsafe ZIP path")
    info = ZipInfo(base + "/" + name, (1980, 1, 2, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (0o100755 if name == "runtime/bin/storymodel4s" else 0o100644) << 16
    info.compress_type = ZIP_STORED if name.endswith(".jar") else ZIP_DEFLATED
    if isinstance(item, bytes):
        archive.writestr(info, item)
    else:
        with item.open("rb") as src, archive.open(info, "w") as out:
            shutil.copyfileobj(src, out)


def archive(target, commit, sources, stage):
    expected = runtime.runtime_files(stage, commit)
    items = {**sources, **{"runtime/" + k: stage / k for k in expected}}
    rows = []
    with ZipFile(target, "x") as z:
        for name, item in sorted(items.items()):
            if isinstance(item, bytes):
                size, checksum = len(item), digest(item)
            else:
                size, checksum = item.stat().st_size, runtime.sha(item)
                require(checksum == expected[name[len("runtime/"):]], "changed staged JVM member")
            write(z, target.stem, name, item)
            rows.append(dict(path=name, bytes=size, sha256=checksum))
        manifest = dict(schema=runtime.SCHEMA, source=commit, files=rows)
        encoded = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
        write(z, target.stem, runtime.MARKER, encoded)
    # A concurrent rebuild can replace a staged file after its first hash. Verify the
    # actual archived bytes, including their CRC, before this ZIP can leave scratch.
    with ZipFile(target) as z:
        prefix = target.stem + "/"
        names = [prefix + row["path"] for row in rows]
        require(z.namelist() == names + [prefix + runtime.MARKER]
                and z.read(prefix + runtime.MARKER) == encoded, "corrupt archive")
        for name, row in zip(names, rows):
            with z.open(name) as f:
                actual = hashlib.sha256()
                for block in iter(lambda: f.read(1024 * 1024), b""):
                    actual.update(block)
                require(f.tell() == row["bytes"] and actual.hexdigest() == row["sha256"],
                        "archived bytes differ from manifest")
    return len(rows)


def build(stage, out):
    require(not out.exists() and not out.is_symlink(), "destination exists")
    require(not git("status", "--porcelain"), "build from a clean checkout")
    commit = git("rev-parse", "HEAD").decode().strip()
    sources = source_files(commit)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".preview-") as scratch:
        deliver = Path(scratch) / "result"
        deliver.mkdir()
        target = deliver / ("storymodel4s-preview-" + commit[:12] + ".zip")
        count = archive(target, commit, sources, stage.resolve())
        checksum = runtime.sha(target)
        target.with_suffix(".zip.sha256").write_text(checksum + "  " + target.name + "\n",
                                                    encoding="ascii")
        require(commit == git("rev-parse", "HEAD").decode().strip()
                and not git("status", "--porcelain"), "checkout changed during packaging")
        require(not out.exists() and not out.is_symlink(), "destination exists")
        deliver.rename(out)
    print(f"source={commit} files={count} sha256={checksum} archive={out / target.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path, help="directory from pipeline/stageCliDistribution")
    parser.add_argument("out", type=Path, help="new output directory outside the source tree")
    args = parser.parse_args()
    build(args.stage, args.out)
