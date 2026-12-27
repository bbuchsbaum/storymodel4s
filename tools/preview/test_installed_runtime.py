"""The preview must select a verified runtime before a request or JVM invocation."""
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import installed_runtime as rt
import run_study
from test_build_preview import COMMIT, install, write


class Runtime(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="install with spaces ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = install(self.base)
        self.repo = Mock(return_value=dict(state="git", dirty=False, commit=COMMIT))

    def test_standalone_uses_no_git(self):
        instance = rt.discover(self.root, self.repo)
        self.assertEqual(instance.launcher, self.root / "runtime/bin/storymodel4s")
        self.repo.assert_not_called()

    def test_absent_install_means_normal_build(self):
        with patch.dict(os.environ, {rt.HOME: ""}):
            self.assertIsNone(rt.discover(self.base, self.repo))
        self.repo.assert_not_called()

    def test_external_runtime_checks_revision_and_cleanliness(self):
        with patch.dict(os.environ, {rt.HOME: str(self.root)}):
            self.assertIsInstance(rt.discover(self.base, self.repo), rt.Runtime)
            for change in ({"commit": "1" * 40}, {"dirty": True}, {"state": "commit-file"}):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    rt.discover(self.base, lambda: {**self.repo.return_value, **change})

    def test_java_never_sees_a_tampered_install(self):
        write(self.root / "runtime/lib/0000.jar", b"changed")
        with patch.object(run_study, "ROOT", str(self.root)), \
                self.assertRaisesRegex(run_study.Refusal, "checksum"):
            run_study.sbt_program(None)

    def test_same_length_script_edit(self):
        write(self.root / "tools/preview/run_study.py", b"xyz")
        with self.assertRaisesRegex(ValueError, "preview file differs"):
            rt.verify(self.root)

    def test_redirected_notice(self):
        file = self.root / "runtime/notices/0000/0000/LICENSE"
        other = self.base / "other"
        file.rename(other)
        file.symlink_to(other)
        with self.assertRaisesRegex(ValueError, "redirected"):
            rt.verify(self.root)

    def test_incomplete_manifest_does_not_skip_a_library_check(self):
        path = self.root / rt.MARKER
        doc = json.loads(path.read_bytes())
        doc["files"] = [e for e in doc["files"] if not e["path"].endswith(".jar")]
        write(path, doc)
        with self.assertRaisesRegex(ValueError, "manifests disagree"):
            rt.verify(self.root)

    def test_duplicate_keys_and_escape_paths_are_refused(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            rt.distinct([("source", COMMIT)] * 2)
        for name in ("/root", "../root", "a/../../", "a//b", r"lib\jar"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "unsafe member"):
                rt.member(self.root, name)

    def test_offline_launcher_preserves_literals(self):
        paths = ['a b', 'd "quoted"', 'p\\q', '$HOME * $(test)', "anthropic-messages-v1"]
        commands = run_study.sbt_commands(*paths)
        self.assertEqual(rt.arguments(commands[0]), ["agentHarnessImport", *paths[:2]])
        self.assertEqual(rt.arguments(commands[1])[-1], paths[3])
        self.assertEqual(rt.arguments(commands[1])[-2], paths[4])

    def test_unregistered_provider_never_enters_a_command_string(self):
        with self.assertRaisesRegex(run_study.Refusal, "unknown study provider"):
            run_study.sbt_commands("a", "b", "c", "d", "unknown;exit")

    def test_foreign_main_cannot_start_even_the_first_command(self):
        runtime = rt.Runtime(self.root, COMMIT)
        good = run_study.COMMANDS + "agentHarnessImport x y"
        bad = run_study.COMMANDS + "agentStudyExecute data"
        with patch.object(rt.subprocess, "run") as invoked, self.assertRaises(ValueError):
            runtime.run([good, bad], io.BytesIO(), {})
        invoked.assert_not_called()

    def test_failure_stops_dispatch_and_key_is_removed(self):
        runtime = rt.Runtime(self.root, COMMIT)
        commands = run_study.sbt_commands("a", "b", "c", "d")
        with patch.object(rt.subprocess, "run", return_value=Mock(returncode=5)) as start, \
                patch.dict(os.environ, {"ANTHROPIC_API_KEY": "synthetic"}):
            code, _ = run_study.run_sbt(runtime, commands, self.base / "log")
        self.assertEqual(code, 5)
        start.assert_called_once()
        self.assertNotIn("ANTHROPIC_API_KEY", start.call_args.kwargs["env"])
        self.assertEqual(start.call_args.args[0][2:], ["agentHarnessImport", "a", "b"])


if __name__ == "__main__":
    unittest.main()
