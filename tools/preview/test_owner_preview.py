"""Invented identifiers and markup exercise the offline boundary without study files."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, call

import owner_preview as owner


def assignment(n):
    row = dict(participant="example", session="one", u=n, text='<script>" &',
               processing="answered", status="ok", problems=[])
    for key in ("narrative", "referent"):
        row.update({key + "_" + k: v for k, v in dict(
            kind="scene", film=None, film_label=None, scene=n, scene_label="<a>",
            failure=None).items()})
    return row


class Walkthrough(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name).resolve() / "data"
        self.dataset = "filmfestival"
        self.pack = self.data / owner.STAGED / self.dataset / "scene"
        self.out = self.data / "my study" / "fresh"
        (self.pack / "export").mkdir(parents=True)
        (self.pack / "cache").mkdir()
        self.index = self.pack / "export/index.json"
        self.index.write_text(json.dumps(dict(sessions=[
            dict(participant="example", session="one", file="one.json", units=2)])))
        self.reply = self.pack / "cache/recording.json"
        self.reply.write_text("{}")
        self.session = self.pack / "export/one.json"
        self.session.write_text("{}")
        files = ["cache/recording.json", "export/index.json", "export/one.json"]
        pins = ("Example", 2, owner.digest(files),
                owner.digest([[f, owner.run_study.file_sha(self.pack / f)] for f in files]))
        self.enter(patch.dict(owner.STUDIES, {self.dataset: pins}))
        a = owner.detail_demo.accuracy
        self.cohort = dict(dataset=self.dataset)
        self.enter(patch.object(a, "load_cohort", return_value=self.cohort))
        self.members = self.enter(patch.object(a, "expected_sessions",
                                               return_value={"example": ["one"]}))
        self.runner = self.enter(patch.object(owner.run_study, "main", side_effect=self.stage))
        self.receipt = dict(offline=True, modelCalls=0, table=dict(rows=2, unresolvedRows=0),
                            failedChunks=0)
        self.enter(patch.object(owner.run_study, "read_saved", return_value=self.receipt))
        self.rows = [assignment(7), assignment(8)]
        self.enter(patch.object(owner.bundle_table, "read_table", return_value=self.rows))

    def enter(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def stage(self, args):
        print("private marker")
        if "--verify" in args:
            self.assertIn(self.data, Path(tempfile.gettempdir()).parents)
            return owner.run_study.COMPLETE
        Path(args[1]).mkdir()
        return owner.run_study.COMPLETE

    def execute(self):
        return owner.run(self.dataset, self.data, self.out)

    def test_build_and_verify_only(self):
        previous = tempfile.tempdir
        self.assertEqual(self.execute(), self.receipt)
        self.assertEqual(tempfile.tempdir, previous)
        self.assertFalse(list(self.out.parent.glob("fresh-diagnostics-*")))
        self.members.assert_called_once_with(self.cohort, "tuning")
        root = self.runner.call_args_list[0].args[0][1]
        self.assertEqual(self.runner.call_args_list, [
            call([str(self.pack), root, "--offline"]),
            call([str(self.pack), "--verify", root])])
        self.assertEqual((self.out / "assignments.html").read_text().count('<th scope="row">'), 2)

    def test_unknown_member_stops_before_content(self):
        (self.pack / "export/extra.json").touch()
        with patch.object(owner.detail_demo.make_pack, "read_index") as index, \
                patch.object(owner.run_study, "file_sha") as sha:
            with self.assertRaisesRegex(ValueError, "membership"):
                self.execute()
            index.assert_not_called()
            sha.assert_not_called()
        self.runner.assert_not_called()

    def test_tuning_gate_before_session_or_recording(self):
        self.members.return_value = {"example": ["other"]}
        with patch.object(owner.run_study, "file_sha") as sha:
            with self.assertRaisesRegex(ValueError, "eligible"):
                self.execute()
            sha.assert_not_called()
        self.runner.assert_not_called()

    def test_changed_bytes(self):
        self.reply.write_text("{ }")
        with self.assertRaisesRegex(ValueError, "different recording"):
            self.execute()
        self.runner.assert_not_called()

    def test_symlink_with_same_contents(self):
        self.reply.unlink()
        self.reply.symlink_to(self.session)
        with self.assertRaisesRegex(ValueError, "redirected"):
            self.execute()
        self.runner.assert_not_called()

    def test_hardlink_with_same_contents(self):
        os.link(self.reply, self.data / "second")
        with self.assertRaisesRegex(ValueError, "non-local"):
            self.execute()
        self.runner.assert_not_called()

    def test_outside_data_or_overwrite(self):
        self.out.mkdir(parents=True)
        for out in (self.out, self.data.parent / "outside", self.pack / "overwrite"):
            with self.subTest(out=out), self.assertRaises(ValueError):
                owner.run(self.dataset, self.data, out)
        self.runner.assert_not_called()

    def test_disagreement_with_saved_run(self):
        def difference(args):
            return owner.run_study.FINDINGS if "--verify" in args else self.stage(args)

        self.runner.side_effect = difference
        with self.assertRaisesRegex(ValueError, "verification failed"):
            self.execute()
        self.assertFalse(self.out.exists())

    def test_failed_build_keeps_private_logs_only(self):
        def failure(args):
            print("private session marker")
            work = Path(args[1] + ".partial")
            work.mkdir()
            (work / "sbt.log").write_text("private build marker")
            (work / "unfinished.tsv").write_text("unfinished")
            return owner.run_study.FAILED

        self.runner.side_effect = failure
        console = io.StringIO()
        with (contextlib.redirect_stderr(console), contextlib.redirect_stdout(console),
              self.assertRaises(SystemExit), patch.object(owner.os, "umask")):
            owner.main([self.dataset, str(self.out), "--data", str(self.data)])
        self.assertNotIn("marker", console.getvalue())
        self.assertFalse(self.out.exists())
        folder, = self.out.parent.glob("fresh-diagnostics-*")
        self.assertEqual(folder.stat().st_mode & 0o077, 0)
        self.assertCountEqual([p.read_text().strip() for p in folder.iterdir()],
                              ["private session marker", "private build marker"])

    def test_unexpected_call(self):
        self.receipt["modelCalls"] = 1
        with self.assertRaisesRegex(ValueError, "not offline"):
            self.execute()
        self.assertFalse(self.out.exists())

    def test_wrong_session(self):
        self.rows[0]["session"] = "other"
        with self.assertRaisesRegex(ValueError, "table identity"):
            self.execute()
        self.assertFalse(self.out.exists())

    def test_gap_or_duplicate_or_reverse(self):
        for index in (9, 7, 6):
            self.rows[1]["u"] = index
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "table identity"):
                self.execute()
            self.assertFalse(self.out.exists())

    def test_private_failure_is_redacted(self):
        self.runner.side_effect = owner.run_study.Refusal("private marker")
        console = io.StringIO()
        with contextlib.redirect_stderr(console), self.assertRaises(SystemExit), \
                patch.object(owner.os, "umask"):
            owner.main([self.dataset, str(self.out), "--data", str(self.data)])
        self.assertIn("could not verify", console.getvalue())
        self.assertNotIn("private marker", console.getvalue())

    def test_no_live_mode(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            owner.main([self.dataset, str(self.out), "--data", str(self.data), "--live"])
        self.runner.assert_not_called()

    def test_readable_safe_values_and_explicit_none(self):
        self.rows[1].update(referent_kind="none", referent_scene=None,
                            problems=["<image>"], narrative_failure="<failure>")
        html = owner.page("Invented", self.rows)
        self.assertIn('default-src \'none\'', html)
        self.assertIn("<td>none</td>", html)
        self.assertIn("&lt;script&gt;&quot; &amp;", html)
        self.assertIn("Scene 7 · &lt;a&gt;", html)
        self.assertIn("&lt;image&gt;", html)
        self.assertIn("&lt;failure&gt;", html)
        self.assertNotIn("<script>", html)


if __name__ == "__main__":
    unittest.main()
