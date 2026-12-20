"""Selection is checked before opening session files or allocating work to sbt."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main, mock

import replay_detail_views as replay


class OfflineOnly(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.data = Path(self.directory.name)
        self.out = self.data / "new"
        self.study = self.data / replay.FROZEN / "filmfestival"
        self.picked = dict(participant="sample", session="one", file="sample.json")
        self.exports = [self.study / f for f in ("scene/export", "detail-export", "binding-export")]
        for folder in self.exports:
            folder.mkdir(parents=True)
            self.write(folder, [self.picked])
            (folder / self.picked["file"]).write_bytes(b"unused")
        (self.study / "accounts").mkdir()
        (self.study / "accounts/sample_one.account.json").write_bytes(b"unused")
        (self.study / "recordings").mkdir()

    def write(self, folder, entries):
        (folder / "index.json").write_text(json.dumps(dict(model="dummy", sessions=entries)))

    def choose(self):
        return mock.patch.object(replay.detail_demo, "select_from", return_value=(None, None,
                                                                                self.picked))

    def test_each_index_must_match_one_tuning_session(self):
        with self.choose():
            self.assertEqual(replay.selected(self.data, "filmfestival")[2:], ("sample", "dummy"))
            for folder in self.exports:
                for entries in ([self.picked, self.picked], [dict(self.picked, session="else")],
                                [dict(self.picked, file="../outside")]):
                    self.write(folder, entries)
                    with self.assertRaisesRegex(ValueError, "participant"):
                        replay.selected(self.data, "filmfestival")
                self.write(folder, [self.picked])

    def test_wrong_cohort_never_starts_the_build(self):
        self.write(self.exports[-1], [dict(self.picked, participant="other")])
        with self.choose(), mock.patch.object(replay.run_study, "run_sbt") as start:
            with self.assertRaises(ValueError):
                replay.run("filmfestival", self.data, self.out)
            start.assert_not_called()
            self.assertFalse(self.out.exists())

    def test_incomplete_or_wrong_account_set_before_recording_access(self):
        with self.choose():
            (self.study / "accounts/stray").write_bytes(b"unexpected")
            with self.assertRaisesRegex(ValueError, "saved account set"):
                replay.selected(self.data, "filmfestival")

    def test_no_live_command_and_no_sbt_task_separator(self):
        for main_name, arg in (("agentStudyLive", "go"), ("agentDetailBinding", "bad;exit"),
                               ("agentHarnessImport", "x\ny")):
            with self.assertRaises(ValueError):
                replay.task(main_name, arg)
        self.assertTrue(replay.task("agentDetailBinding", "a b").endswith('"a b"'))

    def test_failed_offline_build_cannot_publish(self):
        with self.choose(), mock.patch.object(replay.run_study, "run_sbt", return_value=(1, 0)) as f:
            with self.assertRaisesRegex(ValueError, "build failed"):
                replay.run("filmfestival", self.data, self.out)
            self.assertFalse(self.out.exists())
            commands = f.call_args[0][1]
            self.assertEqual(len(commands), 1)
            self.assertIn('agentDetailBinding "bundle"', commands[0])

    def test_private_destination_and_no_overwrite(self):
        self.out.mkdir()
        for out in (self.out, self.data.parent / "out", self.data):
            with self.assertRaises(ValueError):
                replay.run("filmfestival", self.data, out)
        self.assertTrue(self.out.is_dir())


if __name__ == "__main__":
    main()
