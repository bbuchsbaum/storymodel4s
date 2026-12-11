#!/usr/bin/env python3
"""Run the commands of docs/guide/preview-quickstart.md verbatim, on the committed synthetic study.

The marker convention:

- A command this test runs sits in a fenced block whose opening line is exactly
  ```` ```sh quickstart ````. Any other block, ```` ```sh ```` included, is for reading only and
  is never run.
- The marked blocks are run verbatim, in the order of the guide, in one `bash` process, as a
  reader runs them in one terminal: a variable a block sets (`work`) is set for the next. The
  shell runs with `set -eu -o pipefail`; after each block the test records its exit status, and
  the first block that fails, a failing command inside a pipeline included, ends the run with
  that status.
- The block whose text holds `--verify` is the verify step. The guide's first block makes its
  directory with `work="$(mktemp -d)"`, and after the last block the shell writes `$work` to a
  file, which is how the test finds the run. `mktemp` on macOS ignores `TMPDIR`, so the
  directory is not under the test's own; the test removes it when it is done.

Where the commands run: in a temporary copy of the repository, never in the checkout itself.
From a git checkout the copy is `git archive HEAD`, tracked files only, with a `COMMIT` file
naming HEAD. A checkout whose tracked files differ from HEAD is refused (an error, not a skip),
so that `COMMIT` is true of every file copied: commit first. Untracked files are never copied.
From a checkout with no git metadata, such as a `git archive` export, the copy holds the tree
but for `.git`, build output (`target`) and sbt's editor directories, and its own `COMMIT`.
Neither copy reads, lists or copies anything under a directory named `data`: the ignored data
root holds study material.
The copy has no git metadata, so `run_study.py` reads its commit from `COMMIT`, and the first
sbt start in it compiles the library, as in a fresh clone. A `claude` on the shell's search path
is replaced by a stub that records being started and fails, and the test asserts it never was.

When it runs:

- `GuideText` needs nothing but Python and always runs: the guide has the marked blocks, the
  README and docs/README point to the guide, the committed replies are what
  `examples/agent-study/write_stub_replies.py` writes, and `ADMISSION.txt` names every example
  file with its SHA-256.
- `QuickstartRun` needs a JDK and sbt, and compiles the library, which takes minutes. It runs
  only when the environment variable STORYMODEL4S_QUICKSTART is `1` and `sbt` is on the search
  path. Otherwise it is skipped, and the reason, naming which of the two is missing, is printed
  on standard error as well as in unittest's report. It also checks that the commands changed
  no file of the repository copy outside build output: everything they write is under `$work`.

The hosted check `Python tools / Unit tests` (`tools/ci/python-tool-tests.sh`) does not run this
file: it discovers tests in tools/ci, tools/agentmapping, tools/filmfestival and tools/preview,
not in tools/ itself, and its runner has no sbt. The entry point that runs it for real is this
file itself:

    python3 tools/test_preview_quickstart.py

It sets STORYMODEL4S_QUICKSTART=1, runs every test with unittest's verbose report, prints the
totals, and exits 1 if any test failed, erred or was skipped, so a run without sbt cannot pass.
It prints how long the guided commands took.

Only that command is a passing gate. `python3 -m unittest tools/test_preview_quickstart.py`
without STORYMODEL4S_QUICKSTART=1 exits 0 with `skipped=1`, having run none of the guide's
commands; a unittest run counts as the quickstart's evidence only when it reports `skipped=0`.
"""

import hashlib
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]
GUIDE = "docs/guide/preview-quickstart.md"
EXAMPLE = "examples/agent-study"
VARIABLE = "STORYMODEL4S_QUICKSTART"
OPENING = "```sh quickstart"
# The example study: 3 invented sessions of 5, 4 and 5 recall units.
SESSIONS = {"demo01_recall": 5, "demo02_recall": 4, "demo03_recall": 5}
ROWS = sum(SESSIONS.values())
# What the copy leaves out of a checkout with no git metadata, at any depth.
LEFT_OUT = {
    ".git",
    "target",
    "data",
    ".bsp",
    ".bloop",
    ".metals",
    ".idea",
    "__pycache__",
}
# Directories sbt and editors write in the copy, at any depth; and sbt's own `project/project`.
BUILD_OUTPUT = {"target", ".bsp", ".bloop", ".metals", ".idea", "__pycache__"}
STUB_CLAUDE = """#!/bin/sh
# Stands in for the subscription client: the offline quickstart must never start it.
echo started >> "$QUICKSTART_CLAUDE_LOG"
exit 1
"""


def marked_blocks(text):
    """The marked blocks of the guide, each as its exact text, in order."""
    blocks, current = [], None
    for line in text.splitlines(keepends=True):
        if current is None:
            if line.rstrip("\n") == OPENING:
                current = []
        elif line.rstrip("\n") == "```":
            blocks.append("".join(current))
            current = None
        else:
            current.append(line)
    if current is not None:
        raise ValueError("a marked block is not closed")
    return blocks


def shell_script(blocks, status):
    """The script `bash` runs: the blocks verbatim, each followed by a record of its status."""
    lines = [
        "set -eu -o pipefail",
        f'trap \'printf "%s %s\\n" "$__block" "$?" >> "{status}"\' EXIT',
    ]
    for i, block in enumerate(blocks):
        lines.append(f"__block={i}")
        lines.append(block.rstrip("\n"))
        lines.append(f'printf "%s 0\\n" "$__block" >> "{status}"')
    lines.append(f'printf "%s" "${{work-}}" > "{status}.work"')
    return "\n".join(lines) + "\n"


# Every git command names these paths, so git never reads, lists or archives a `data` directory.
NO_DATA = ["--", ".", ":(exclude)data", ":(exclude,glob)**/data/**"]


class DirtyCheckout(Exception):
    """The checkout's tracked files differ from HEAD, so HEAD would not name what is copied."""


def copy_repository(target):
    """Copy the repository to `target`, which must not exist; never into a `data` directory."""
    if (REPO / ".git").exists():
        changed = subprocess.run(
            ["git", "-C", str(REPO), "status", "--porcelain", "--untracked-files=no"]
            + NO_DATA,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        if changed.strip():
            raise DirtyCheckout(
                "tracked files differ from HEAD; commit them first, because the copy is "
                "`git archive HEAD` and its COMMIT names HEAD"
            )
        target.mkdir()
        archive = subprocess.run(
            ["git", "-C", str(REPO), "archive", "--format=tar", "HEAD"] + NO_DATA,
            capture_output=True,
            check=True,
        ).stdout
        subprocess.run(["tar", "-x", "-C", str(target)], input=archive, check=True)
        head = subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        (target / "COMMIT").write_text(head + "\n", encoding="ascii")
    else:
        shutil.copytree(
            REPO,
            target,
            symlinks=True,
            ignore=lambda _, names: [n for n in names if n in LEFT_OUT],
        )


def sha256(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def tree_state(root):
    """{path: SHA-256 or link target} of every file under `root` but build output."""
    state = {}
    for folder, names, files in os.walk(root):
        here = pathlib.Path(folder)
        names[:] = [
            n
            for n in names
            if n not in BUILD_OUTPUT
            and not (n == "project" and here.name == "project")
        ]
        for name in files:
            path = here / name
            key = str(path.relative_to(root))
            state[key] = os.readlink(path) if path.is_symlink() else sha256(path)
    return state


def output_arguments(blocks):
    """(command, argument) for each output path the marked commands name.

    The output of `make_pack.py` is its third positional argument, and of `run_study.py` its
    second, when it has one (`--verify` writes nothing). Arguments keep their quotes.
    """
    found = []
    for block in blocks:
        for command in block.replace("\\\n", " ").splitlines():
            words = shlex.split(command, posix=False)
            scripts = [i for i, w in enumerate(words) if w.endswith(".py")]
            if not scripts:
                continue
            script = words[scripts[0]]
            positional = [w for w in words[scripts[0] + 1 :] if not w.startswith("--")]
            if script.endswith("make_pack.py"):
                found.append((script, positional[2] if len(positional) > 2 else None))
            elif script.endswith("run_study.py") and "--verify" not in words:
                found.append((script, positional[1] if len(positional) > 1 else None))
    return found


class GuideText(unittest.TestCase):
    """What can be checked without sbt."""

    def setUp(self):
        self.guide = (REPO / GUIDE).read_text(encoding="utf-8")
        self.blocks = marked_blocks(self.guide)

    def test_the_guide_marks_a_pack_an_offline_run_a_table_and_a_verify(self):
        self.assertGreaterEqual(len(self.blocks), 3)
        commands = "\n".join(self.blocks)
        self.assertIn("tools/preview/make_pack.py", commands)
        self.assertIn(f"{EXAMPLE}/export", commands)
        self.assertIn(f"{EXAMPLE}/cache", commands)
        self.assertIn("--offline", commands)
        self.assertIn("units.tsv", commands)
        self.assertEqual(sum("--verify" in block for block in self.blocks), 1)
        self.assertIn("--verify", self.blocks[-1])

    def test_every_output_argument_is_under_the_temporary_directory(self):
        # "$work" is made by `mktemp -d`. That nothing else is written is QuickstartRun's check.
        self.assertTrue(self.blocks[0].startswith('work="$(mktemp -d)"\n'))
        found = output_arguments(self.blocks)
        self.assertEqual(
            [script for script, _ in found],
            ["tools/preview/make_pack.py", "tools/preview/run_study.py"],
        )
        for script, argument in found:
            self.assertTrue(
                argument is not None and argument.startswith('"$work/'), (script, argument)
            )

    def run_script(self, blocks):
        with tempfile.TemporaryDirectory(prefix="quickstart-shell-") as scratch:
            status = pathlib.Path(scratch, "status")
            done = subprocess.run(
                ["bash", "-c", shell_script(blocks, status)],
                cwd=scratch,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
            )
            lines = status.read_text(encoding="ascii").splitlines()
        return done.returncode, [line.split() for line in lines]

    def test_a_block_whose_pipeline_fails_ends_the_run_with_its_status(self):
        # Positive control: the same script with a pipeline that succeeds runs every block.
        self.assertEqual(
            self.run_script(["true | true\n", "true\n"]),
            (0, [["0", "0"], ["1", "0"], ["1", "0"]]),
        )
        self.assertEqual(
            self.run_script(["false | true\n", "true\n"]), (1, [["0", "1"]])
        )

    def test_the_readme_and_the_documentation_map_point_to_the_guide(self):
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        docs = (REPO / "docs/README.md").read_text(encoding="utf-8")
        self.assertIn(f"({GUIDE})", readme)
        self.assertIn("(guide/preview-quickstart.md)", docs)

    def test_the_committed_replies_are_what_the_stub_writer_writes(self):
        with tempfile.TemporaryDirectory(prefix="quickstart-replies-") as scratch:
            cache = pathlib.Path(scratch, "cache")
            done = subprocess.run(
                [
                    sys.executable,
                    str(REPO / EXAMPLE / "write_stub_replies.py"),
                    str(cache),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            written = {p.name: p.read_bytes() for p in cache.iterdir()}
        committed = {
            p.name: p.read_bytes() for p in (REPO / EXAMPLE / "cache").iterdir()
        }
        self.assertEqual(sorted(written), sorted(committed))
        self.assertEqual(written, committed)
        for raw in committed.values():
            record = json.loads(raw)
            self.assertIn("no model was called", record["note"])
            self.assertEqual(record["usage"], {"input_tokens": 0, "output_tokens": 0})

    def test_the_admission_record_names_every_example_file_with_its_hash(self):
        root = REPO / EXAMPLE
        text = (root / "ADMISSION.txt").read_text(encoding="utf-8")
        listed = dict(re.findall(r"^(\S+)\n    sha256 ([0-9a-f]{64})$", text, re.M))
        # Every file of the example but the record itself, so that a new file must be listed.
        held = {
            str(p.relative_to(root))
            for p in root.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.name != "ADMISSION.txt"
        }
        self.assertEqual(set(listed), held)
        self.assertIn("write_stub_replies.py", listed)
        for name, digest in listed.items():
            self.assertEqual(sha256(root / name), digest, name)
        self.assertIn("synthetic", text.lower())
        self.assertIn("not model output", text)


class QuickstartRun(unittest.TestCase):
    """The marked commands run verbatim, offline, with the real sbt, in a copy of the repository."""

    @classmethod
    def setUpClass(cls):
        why = None
        if os.environ.get(VARIABLE) != "1":
            why = f"{VARIABLE} is not 1; set it, or run this file, to run the guide with sbt"
        elif shutil.which("sbt") is None:
            why = "sbt is not on the search path; the guided commands need it"
        if why is not None:
            sys.stderr.write(f"SKIPPED QuickstartRun: {why}\n")
            raise unittest.SkipTest(why)
        cls.scratch = tempfile.TemporaryDirectory(prefix="preview-quickstart-")
        root = pathlib.Path(cls.scratch.name)
        cls.copy = root / "repository"
        copy_repository(cls.copy)
        cls.tmp = root / "tmp"
        cls.tmp.mkdir()
        stubs = root / "bin"
        stubs.mkdir()
        claude = stubs / "claude"
        claude.write_text(STUB_CLAUDE, encoding="utf-8")
        claude.chmod(0o755)
        cls.claude_log = root / "claude.log"
        cls.status = root / "status"
        cls.blocks = marked_blocks((cls.copy / GUIDE).read_text(encoding="utf-8"))
        cls.before = tree_state(cls.copy)
        cls.env = dict(
            os.environ,
            TMPDIR=str(cls.tmp),
            PATH=f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}",
            QUICKSTART_CLAUDE_LOG=str(cls.claude_log),
        )
        started = time.monotonic()
        cls.done = subprocess.run(
            ["bash", "-c", shell_script(cls.blocks, cls.status)],
            cwd=cls.copy,
            env=cls.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        cls.seconds = time.monotonic() - started
        sys.stderr.write(
            f"\nquickstart: the guided commands took {cls.seconds:.1f} s\n"
        )
        cls.after = tree_state(cls.copy)
        cls.statuses = {}
        if cls.status.exists():
            for line in cls.status.read_text(encoding="ascii").splitlines():
                block, code = line.split()
                cls.statuses[int(block)] = int(code)
        found = pathlib.Path(f"{cls.status}.work")
        named = found.read_text(encoding="utf-8") if found.exists() else ""
        cls.work = pathlib.Path(named) if named else None
        if cls.work is not None and not (cls.work / "run/units.tsv").is_file():
            cls.work = None

    @classmethod
    def tearDownClass(cls):
        # The guide's own directory: made by `mktemp -d`, holding only the pack and the runs.
        work = getattr(cls, "work", None)
        if work is not None and set(os.listdir(work)) <= {"pack", "run", "edited-pack"}:
            shutil.rmtree(work, ignore_errors=True)
        if hasattr(cls, "scratch"):
            cls.scratch.cleanup()

    def said(self):
        return f"stdout:\n{self.done.stdout}\nstderr:\n{self.done.stderr}"

    def test_every_marked_block_exits_0_and_verify_reproduces_the_saved_run(self):
        self.assertEqual(self.done.returncode, 0, self.said())
        self.assertEqual(
            self.statuses, {i: 0 for i in range(len(self.blocks))}, self.said()
        )
        (verify,) = [i for i, block in enumerate(self.blocks) if "--verify" in block]
        self.assertEqual(self.statuses[verify], 0)
        self.assertIn(
            f"verify: SAVED is reproduced: bundles={len(SESSIONS)} identical, "
            f"table identical, rows={ROWS}",
            self.done.stdout,
        )
        self.assertFalse(self.claude_log.exists(), "the client was started")

    def test_the_commands_change_no_file_of_the_repository_outside_build_output(self):
        added = sorted(set(self.after) - set(self.before))
        removed = sorted(set(self.before) - set(self.after))
        changed = sorted(
            k for k in set(self.before) & set(self.after) if self.before[k] != self.after[k]
        )
        self.assertEqual((added, removed, changed), ([], [], []), self.said())
        self.assertTrue(self.before)

    def test_the_table_has_one_row_per_unit_of_the_example(self):
        self.assertIsNotNone(self.work, self.said())
        lines = (self.work / "run/units.tsv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1 + ROWS)
        self.assertEqual(lines[0].split("\t")[:3], ["participant", "session", "u"])
        counted = {}
        for line in lines[1:]:
            cells = line.split("\t")
            counted[f"{cells[0]}_{cells[1]}"] = (
                counted.get(f"{cells[0]}_{cells[1]}", 0) + 1
            )
            self.assertEqual(cells[4], "ok", line)
        self.assertEqual(counted, SESSIONS)
        with open(self.work / "run/receipt.json", encoding="utf-8") as handle:
            receipt = json.load(handle)
        self.assertEqual(
            (receipt["offline"], receipt["modelCalls"], receipt["table"]["rows"]),
            (True, 0, ROWS),
        )
        self.assertEqual(receipt["repository"]["state"], "commit-file")

    def test_an_edited_reply_makes_verify_exit_1(self):
        self.assertIsNotNone(self.work, self.said())
        pack = self.work / "edited-pack"
        shutil.copytree(self.work / "pack", pack)
        # The first record, by name, whose reply answers unit 1 with scene 1 now says scene 2.
        edited = 0
        for path in sorted((pack / "cache").iterdir()):
            record = json.loads(path.read_text(encoding="utf-8"))
            reply = json.loads(record["result"])
            first = reply["units"][0]
            if first["u"] == 1 and first["narrative"] == 1 and not edited:
                first["narrative"] = 2
                record["result"] = json.dumps(reply)
                path.write_text(json.dumps(record) + "\n", encoding="utf-8")
                edited += 1
        self.assertEqual(edited, 1)
        done = subprocess.run(
            [sys.executable, "tools/preview/run_study.py", str(pack)]
            + ["--verify", str(self.work / "run")],
            cwd=self.copy,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        self.assertEqual(done.returncode, 1, f"{done.stdout}\n{done.stderr}")
        self.assertIn("verify: SAVED is not reproduced", done.stderr)
        self.assertIn("difference:", done.stderr)
        self.assertFalse(self.claude_log.exists(), "the client was started")


def main():
    os.environ[VARIABLE] = "1"
    started = time.monotonic()
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(
        f"totals: ran={result.testsRun} failures={len(result.failures)} "
        f"errors={len(result.errors)} skipped={len(result.skipped)} "
        f"seconds={time.monotonic() - started:.1f}"
    )
    whole = result.wasSuccessful() and not result.skipped and result.testsRun > 0
    print(
        "quickstart: passed"
        if whole
        else "quickstart: FAILED (a failure, error or skip)"
    )
    return 0 if whole else 1


if __name__ == "__main__":
    sys.exit(main())
