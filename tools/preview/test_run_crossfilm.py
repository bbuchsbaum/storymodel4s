"""Preview checks use the admitted export and stub Scala bundle from test_run_study."""
import csv
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_crossfilm as c  # noqa: E402
import test_run_study as old  # noqa: E402


class CrossFilmPreview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pack = self.root / "study"
        self.out = self.root / "result"

    def fixture(self, failed=False):
        """A real Python bundle read and table join, using the earlier synthetic export."""
        study = self.pack / "input"
        shutil.copytree(old.FIXTURE / "export", study)
        index = c.driver.read(study / "index.json")
        index["replyProtocol"] = c.driver.RECIPE
        old.write_json(study / "index.json", index)
        source = c.driver.read(study / index["sessions"][0]["file"])
        session = {k: source[k] for k in ("participant", "session", "units")}
        manifest = study / "manifest.json"
        old.write_json(manifest, dict(model=index["model"], sessions=[session]))
        choices = dict(old.ANSWERS)
        if failed:
            choices[1] = None
        bundle = json.loads(old.stand_in_bundle(study, choices, "cross-film-full"))
        bundle["provenance"]["manifestSha256"] = c.sha(manifest)
        path = self.out / "bundles" / old.BUNDLE
        path.parent.mkdir(parents=True)
        audit = []
        for unit in bundle["units"]:
            n = unit["u"]
            good = choices[n] is not None
            entry = dict(
                u=n,
                row=unit["row"],
                opening=None,
                review=not good,
                fields={
                    f: dict(
                        reason="not-requested" if good else "invalid-first",
                        evidence=None,
                        initial=dict(kind="scene", scene=choices[n]) if good else None,
                    )
                    for f in c.table.FIELDS
                },
            )
            if good:
                unit["extras"]["crossFilm"] = entry
            audit.append(entry)
        c.driver.write(path, bundle)
        log = dict(
            participant=session["participant"],
            session=session["session"],
            units=audit,
            bundleSha256=c.sha(path),
        )
        c.driver.write(
            self.out / "receipt.json",
            dict(
                recipe=c.driver.RECIPE,
                policy="full",
                model=index["model"],
                modelCalls=0,
                manifestSha256=c.sha(manifest),
                sessions=[log],
            ),
        )
        return study

    def test_review_shows_both_fields_and_distinguishes_failure(self):
        study = self.fixture(failed=True)
        self.assertEqual(
            c.write_tables(study, self.out), dict(units=3, unresolved=1, review=1)
        )
        with (self.out / "review.tsv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f, **c.table.DIALECT))
        self.assertEqual(len(rows), 6)
        self.assertEqual({r["field"] for r in rows[:2]}, set(c.table.FIELDS))
        self.assertEqual(rows[0]["initial_kind"], "invalid")
        self.assertEqual(rows[0]["final_kind"], "unparsable-chunk")
        self.assertEqual(rows[2]["initial_scene"], str(old.ANSWERS[2]))
        self.assertEqual(rows[2]["final_scene"], rows[2]["initial_scene"])

    def test_changed_decision_is_not_allowed_beside_original_bundle(self):
        study = self.fixture()
        log = self.out / "receipt.json"
        doc = c.driver.read(log)
        doc["sessions"][0]["units"][0]["fields"]["narrative"]["reason"] = "changed"
        old.write_json(log, doc)
        with self.assertRaisesRegex(c.FAIL, "audit"):
            c.write_tables(study, self.out)

    def test_swapped_row_cannot_supply_review_evidence(self):
        study = self.fixture()
        log = self.out / "receipt.json"
        doc = c.driver.read(log)
        rows = doc["sessions"][0]["units"]
        rows[0]["row"] = rows[1]["row"]
        old.write_json(log, doc)
        with self.assertRaisesRegex(c.FAIL, "does not match"):
            c.write_tables(study, self.out)

    def test_utf16_citations_refuse_split_surrogates_and_bad_bounds(self):
        self.assertEqual(c.phrase("A😀B", dict(start=1, endExclusive=3)), "😀")
        for start, end in [(0, 2), (2, 3), (True, 3), (1, 5), (-1, 3), (1, 1)]:
            with self.subTest(start=start, end=end), self.assertRaises(c.FAIL):
                c.phrase("A😀B", dict(start=start, endExclusive=end))

    def test_verify_requires_every_artifact_and_rejects_extras(self):
        c.write_tables(self.fixture(), self.out)
        fresh = self.root / "new"
        shutil.copytree(self.out, fresh)
        c.compare(self.out, fresh)
        (fresh / "extra").write_text("extra")
        with self.assertRaises(c.FAIL):
            c.compare(self.out, fresh)
        (fresh / "extra").unlink()
        (fresh / "review.tsv").write_text("changed")
        with self.assertRaises(c.FAIL):
            c.compare(self.out, fresh)

    def test_extra_link_is_not_invisible_to_verification(self):
        c.write_tables(self.fixture(), self.out)
        fresh = self.root / "new"
        shutil.copytree(self.out, fresh)
        c.compare(self.out, fresh)
        link = self.out / "extras"
        link.symlink_to(self.pack, target_is_directory=True)
        with self.assertRaises(c.FAIL):
            c.compare(self.out, fresh)
        link.unlink()
        link.symlink_to(self.root / "absent")
        with self.assertRaises(c.FAIL):
            c.compare(self.out, fresh)
        link.unlink()
        review = self.out / "review.tsv"
        review.unlink()
        review.symlink_to(fresh / "review.tsv")
        with self.assertRaises(c.FAIL):
            c.compare(self.out, fresh)

    def test_default_is_offline_and_does_not_retry_live_after_refusal(self):
        study = self.pack / "input"
        study.mkdir(parents=True)
        c.driver.write(study / "manifest.json", {})
        with patch.object(c.preview, "sbt_program", return_value="sbt"), patch.object(
            c, "stage", side_effect=c.FAIL("stop")
        ) as stage, patch.object(c.driver.client, "call") as client, redirect_stderr(
            io.StringIO()
        ):
            self.assertEqual(c.main([str(self.pack), str(self.out)]), 2)
            self.assertEqual(
                [x[0] for x in stage.call_args.args[1]], ["prepare", "rivals", "replay"]
            )
            client.assert_not_called()
            self.assertFalse(self.out.exists())

    def test_verify_picks_saved_policy_and_stays_offline(self):
        self.out.mkdir()
        proof = dict(policy="first", units=1, unresolved=0, review=0)
        c.driver.write(self.out / "preview.json", proof)

        def rebuild(pack, out, policy, *, mode="offline"):
            self.assertEqual(
                (pack, policy, mode), (self.pack.resolve(), "first", "offline")
            )
            out.mkdir()
            c.driver.write(out / "preview.json", proof)
            return proof

        with patch.object(c, "execute", side_effect=rebuild) as run, redirect_stdout(
            io.StringIO()
        ):
            self.assertEqual(c.main([str(self.pack), "--verify", str(self.out)]), 0)
            run.assert_called_once()

    def test_demo_cannot_be_sent_to_the_client(self):
        c.demo.prepare(self.pack / "input", False)
        with patch.object(c.preview, "sbt_program", return_value="sbt"), patch.object(
            c, "stage"
        ) as stage, self.assertRaisesRegex(c.FAIL, "stub"):
            c.execute(self.pack, self.out, "full", mode="live")
        stage.assert_not_called()

    def test_existing_output_is_never_overwritten(self):
        self.out.mkdir()
        with self.assertRaisesRegex(c.FAIL, "must be new"):
            c.execute(self.pack, self.out, "full", mode="automatic")
        self.assertFalse(self.pack.exists())


if __name__ == "__main__":
    unittest.main()
