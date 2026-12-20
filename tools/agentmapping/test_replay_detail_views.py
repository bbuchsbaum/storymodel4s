"""Selection is checked before opening session files or allocating work to sbt."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main, mock

import replay_detail_views as replay
from test_detail_account import fixture


class OfflineOnly(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.data = Path(self.directory.name).resolve()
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

    def test_friends_split_refusal_precedes_any_session_io(self):
        refused = replay.friends_study.friends_guard.GuardRefusal
        with mock.patch.object(replay.friends_study, "selected",
                               side_effect=refused("sealed")) as select, \
                mock.patch.object(Path, "read_bytes") as read, \
                mock.patch.object(replay.friends_study, "adapt") as adapt, \
                mock.patch.object(replay.run_study, "run_sbt") as start:
            with self.assertRaises(refused):
                replay.run("friends", self.data, self.out)
            select.assert_called_once_with()
            read.assert_not_called()
            adapt.assert_not_called()
            start.assert_not_called()
            self.assertFalse(self.out.exists())

    def test_friends_exports_cannot_choose_a_different_session(self):
        src = self.data / replay.FRIENDS
        picked = dict(self.picked, session="recall")
        dirs = [src / n for n in ("scene", "detail-export", "binding-export")]
        for folder in dirs:
            folder.mkdir(parents=True)
            self.write(folder, [picked])
            (folder / picked["file"]).write_bytes(b"unused")
        (src / "accounts").mkdir()
        (src / "accounts/sample_recall.account.json").write_bytes(b"unused")
        (src / "recordings").mkdir()
        with mock.patch.object(replay.friends_study, "selected", return_value="sample"):
            self.assertEqual(replay.selected(self.data, "friends"),
                             (src, dirs[0], "sample", "dummy"))
            for folder in dirs:
                for bad in ([picked, dict(picked, participant="other")],
                            [dict(picked, participant="other")], [dict(picked, session="one")]):
                    self.write(folder, bad)
                    with self.assertRaisesRegex(ValueError, "participant"):
                        replay.selected(self.data, "friends")
                self.write(folder, [picked])
            (src / "recordings/foreign").symlink_to(self.exports[0] / "sample.json")
            with self.assertRaisesRegex(ValueError, "invalid recordings"):
                replay.selected(self.data, "friends")

    def test_redirected_index_is_never_opened(self):
        path = self.exports[0] / "index.json"
        path.unlink()
        path.symlink_to(self.exports[1] / "index.json")
        with self.choose(), mock.patch.object(Path, "read_bytes") as read:
            with self.assertRaisesRegex(ValueError, "redirected export"):
                replay.selected(self.data, "filmfestival")
            read.assert_not_called()

    def test_nested_supplied_unit_session_is_compared(self):
        old, rebuilt = self.exports[:2]
        for folder in (old, rebuilt):
            (folder / "sessions").mkdir()
            (folder / "sample.json").rename(folder / "sessions/sample.json")
        replay.same_export(rebuilt, old)
        (old / "sessions/extra").write_text("unselected")
        with mock.patch.object(Path, "read_bytes") as read:
            with self.assertRaisesRegex(ValueError, "different export file set"):
                replay.same_export(rebuilt, old)
            read.assert_not_called()

    def test_no_traversal_of_redirected_session_directories(self):
        old, rebuilt = self.exports[:2]
        (rebuilt / "sessions").mkdir()
        (old / "sessions").symlink_to(rebuilt / "sessions", target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "redirected directory"):
            replay.same_export(rebuilt, old)

    def test_changed_export_bytes_refused(self):
        old, rebuilt = self.exports[:2]
        replay.same_export(rebuilt, old)
        (old / "sample.json").write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "regenerated export differs"):
            replay.same_export(rebuilt, old)

    def test_additional_saved_file_refused_before_reading(self):
        old, rebuilt = self.exports[:2]
        (old / "extra").write_bytes(b"other")
        with mock.patch.object(Path, "read_bytes") as read:
            with self.assertRaisesRegex(ValueError, "different export file set"):
                replay.same_export(rebuilt, old)
            read.assert_not_called()

    def test_symlinked_saved_file_refused_even_when_identical(self):
        old, rebuilt = self.exports[:2]
        (old / "sample.json").unlink()
        (old / "sample.json").symlink_to(rebuilt / "sample.json")
        with self.assertRaisesRegex(ValueError, "regenerated export differs"):
            replay.same_export(rebuilt, old)

    def test_presence_and_unavailable_speaker_and_clock_are_separate(self):
        doc = fixture()
        pair = doc, replay.detail_views.derive(doc, "0" * 64)
        a = replay.availability("friends", pair, None)
        self.assertEqual(a["source"]["rowsWithCast"], 2)
        self.assertEqual(a["source"]["rowsWithSpeaker"], 0)
        self.assertEqual(a["source"]["rowsWithCastSpeaker"], 0)
        self.assertEqual(a["correspondence"]["actors"], {"participant": 2, "none": 8})
        self.assertEqual(a["source"]["states"], {"present": 1, "not-evidenced-as-recalled": 1})
        self.assertEqual(a["recall"]["admittedAtoms"], 10)
        self.assertIsNone(a["recallTimeMatrix"])
        self.assertIn("speakers", a["unavailable"])
        self.assertIn("matrix", a["unavailable"])

    def test_matrix_reports_empty_and_uncovered_bins_separately(self):
        doc = fixture()
        pair = doc, replay.detail_views.derive(doc, "0" * 64)
        empty = dict(absence="NoSample", links=[])
        missing = dict(absence="UncoveredOnly", links=[])
        hit = dict(absence=None, links=[1])
        clock = dict(authority="example", secondsPerBin=1.5,
                     units=dict(bins=[hit, hit, empty]), atoms=dict(bins=[hit, missing, empty]))
        a = replay.availability("sherlock", pair, clock)
        self.assertEqual(a["recallTimeMatrix"]["atoms"],
                         dict(bins=3, linked=1, noSample=1, uncoveredOnly=1))
        self.assertEqual(a["recallTimeMatrix"]["units"]["linked"], 2)
        self.assertNotIn("matrix", a["unavailable"])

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
        with self.choose(), mock.patch.object(replay.detail_demo, "prepare") as prepare, \
                mock.patch.object(replay.run_study, "run_sbt", return_value=(1, 0)) as f:
            with self.assertRaisesRegex(ValueError, "build failed"):
                replay.run("filmfestival", self.data, self.out)
            self.assertFalse(self.out.exists())
            commands = f.call_args[0][1]
            prepare.assert_called_once()
            self.assertEqual(len(commands), 4)
            self.assertIn("agentDetailStudyExport", commands[0])
            for cmd, mode in zip(commands[1:], ("export", "replay", "bundle")):
                self.assertIn('agentDetailBinding "' + mode + '"', cmd)
            self.assertFalse(any("Live" in cmd for cmd in commands))

    def test_private_destination_and_no_overwrite(self):
        self.out.mkdir()
        for out in (self.out, self.data.parent / "out", self.data):
            with self.assertRaises(ValueError):
                replay.run("filmfestival", self.data, out)
        self.assertTrue(self.out.is_dir())


if __name__ == "__main__":
    main()
