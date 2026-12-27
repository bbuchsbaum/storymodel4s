"""Scripted JVM layout only. The engineering receipt also exercises the real distribution."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import build_preview as build
import installed_runtime as rt


COMMIT = "a" * 40


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())


def stage_at(root):
    files = {"LICENSE": b"terms", "README.txt": b"instructions", "bin/storymodel4s": b"launcher",
             "lib/0000.jar": b"library", "classpath.txt": b"0000.jar\n",
             "notices/0000/0000/LICENSE": b"notice"}

    def entry(name):
        return dict(path=name, bytes=len(files[name]), sha256=build.digest(files[name]))

    provenance = dict(schemaVersion="storymodel4s-cli-dependencies/v1", source=COMMIT,
                      classpath=[dict(**entry("lib/0000.jar"),
                                      notices=[entry("notices/0000/0000/LICENSE")])])
    files["dependency-provenance.json"] = json.dumps(provenance).encode()
    for key, data in files.items():
        write(root / key, data)
    manifest = dict(schemaVersion="storymodel4s-cli-distribution/v1", source=COMMIT,
                    classpath=["0000.jar"], files=[entry(n) for n in files])
    write(root / "manifest.json", manifest)
    return root


def scripts():
    return {"README.md": b"guide", "LICENSE": b"terms", "COMMIT": (COMMIT + "\n").encode(),
            "tools/preview/installed_runtime.py": b"validator",
            "tools/preview/run_study.py": b"run",
            "tools/agentmapping/replay_detail_views.py": b"detail"}


def install(folder):
    stage = stage_at(folder / "stage")
    target = folder / "preview.zip"
    build.archive(target, COMMIT, scripts(), stage)
    with ZipFile(target) as z:
        z.extractall(folder)
    return folder / target.stem


class Archive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="archive test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.staged = stage_at(self.root / "stage")
        self.zip = self.root / "demo.zip"

    def test_deterministic_and_limited_to_named_files(self):
        write(self.staged / "private.json", b"absent")
        write(self.staged / "lib/9999.jar", b"absent")
        total = build.archive(self.zip, COMMIT, scripts(), self.staged)
        other = self.root / "other" / self.zip.name
        other.parent.mkdir()
        build.archive(other, COMMIT, scripts(), self.staged)
        self.assertEqual(self.zip.read_bytes(), other.read_bytes())
        with ZipFile(self.zip) as z:
            self.assertEqual(len(z.namelist()), total + 1)
            self.assertIn("demo/runtime/notices/0000/0000/LICENSE", z.namelist())
            self.assertNotIn("demo/runtime/private.json", z.namelist())
            self.assertNotIn("demo/runtime/lib/9999.jar", z.namelist())

    def test_wrong_source_revision_is_refused(self):
        with self.assertRaisesRegex(ValueError, "foreign JVM"):
            build.archive(self.zip, "b" * 40, scripts(), self.staged)

    def test_same_size_change_in_staged_jar(self):
        write(self.staged / "lib/0000.jar", b"changed")
        with self.assertRaisesRegex(ValueError, "changed staged JVM"):
            build.archive(self.zip, COMMIT, scripts(), self.staged)

    def test_jar_changed_between_validation_and_copy_is_not_published(self):
        original = build.write

        def replace_jar(archive, base, name, item):
            if name == "runtime/lib/0000.jar":
                write(item, b"changed")
            return original(archive, base, name, item)

        out = self.root / "deliver"
        with patch.object(build, "write", side_effect=replace_jar), \
                patch.object(build, "git", side_effect=[b"", COMMIT.encode(), COMMIT.encode(), b""]), \
                patch.object(build, "source_files", return_value=scripts()):
            with self.assertRaisesRegex(ValueError, "archived bytes differ"):
                build.build(self.staged, out)
        self.assertFalse(out.exists())

    def test_path_escape(self):
        for name in ("/tmp", "a//b", "a/../b", r"a\b"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "unsafe ZIP"):
                build.write(None, "demo", name, b"x")

    def test_changed_example_requires_review(self):
        with patch.object(build, "git", return_value=b"another-file"):
            with self.assertRaisesRegex(ValueError, "review the changed example"):
                build.source_files(COMMIT)

    def test_existing_destination_is_not_overwritten(self):
        with self.assertRaisesRegex(ValueError, "destination exists"):
            build.build(self.staged, self.root)

    def test_dirty_checkout_stops_before_opening_the_distribution(self):
        with patch.object(build, "git", return_value=b"M stuff"):
            with self.assertRaisesRegex(ValueError, "clean checkout"):
                build.build(self.root / "absent", self.root / "out")
        self.assertFalse((self.root / "out").exists())


if __name__ == "__main__":
    unittest.main()
