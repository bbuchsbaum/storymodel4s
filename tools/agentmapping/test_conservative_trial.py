"""Exercise the actual driver and conservative offline reconstruction with stubbed calls."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import conservative_trial as t
import conservative_score as score
from test_conservative import row, sample, response

d = t.driver


class Trial(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name) / "private"
        self.k = ("synthetic", "p", "s", "key")
        sessions = {
            "synthetic": {
                ("p", "s"): {
                    "incumbent": dict(rows=[row(3)]),
                    "full": dict(rows=[row(12)]),
                }
            }
        }
        self.trial = t.Trial(sessions, {self.k: sample()}, {})

    def prepare(self, stage="propose", prev=None):
        selected, doc = t.requests(self.trial.cases, stage, prev)
        t.prepare(self.root, stage, selected, doc)
        return doc

    def run_stage(self, stage, prev=None, reply=None):
        doc = self.prepare(stage, prev)
        stub = subprocess.CompletedProcess(
            [],
            0,
            json.dumps(
                dict(
                    result=json.dumps({"units": [reply or response()]}),
                    modelUsage={t.inputs.MODEL: {}},
                    usage=dict(
                        input_tokens=9,
                        output_tokens=4,
                        cache_creation_input_tokens=0,
                        cache_read_input_tokens=0,
                    ),
                )
            ),
        )
        with patch.object(d.client, "cli_version", return_value="test"), patch.dict(
            d.os.environ, {}, clear=True
        ), patch.object(d.client.subprocess, "run", return_value=stub) as call:
            summary = t.run(self.root, stage, doc, live=True)
            self.assertEqual(call.call_count, len(doc["requests"]))
            self.assertEqual(summary["calls"], len(doc["requests"]))
        return t.replay_pass(self.root, self.trial.cases, stage, prev)[0]

    def test_two_pass_replay_is_offline_and_rejects_modified_decision(self):
        p = self.run_stage("propose")
        self.run_stage("challenge", p, dict(response(), narrative=None))
        with patch.object(d.client, "call", side_effect=AssertionError):
            _, audit = t.replay(self.root, self.trial)
            saved = self.root / "decisions.json"
            d.write(saved, audit)
            decisions, summary = t.verified(self.root, self.trial)
            self.assertEqual(
                summary["challenge"]["fields"], {"narrative": 1, "referent": 1}
            )
            self.assertFalse(decisions[self.k]["narrative"]["changed"])
            self.assertTrue(decisions[self.k]["referent"]["changed"])
            self.assertEqual(audit["units"][0]["result"]["referent"]["scene"], 12)
            audit["units"][0]["result"]["referent"]["scene"] = 3
            saved.write_text(t.rule.compact(audit) + "\n")
            with self.assertRaisesRegex(
                t.prior.ac.AccuracyError, "differs from reconstruction"
            ):
                t.verified(self.root, self.trial)

    def test_rejects_a_new_field_before_asking_for_a_second_verdict(self):
        p = self.run_stage("propose", reply=dict(response(), referent=None))
        selected, doc = t.requests(self.trial.cases, "challenge", p)
        self.assertEqual(selected, {self.k: ("narrative",)})
        prompt = d.parse(doc["requests"][0]["prompt"])
        self.assertEqual(set(prompt["pairs"]), {"narrative"})
        self.assertNotIn("why", doc["requests"][0]["prompt"])

    def test_zero_supported_fields_need_no_verification_call(self):
        p = self.run_stage("propose", reply=dict(u=1, narrative=None, referent=None))
        self.run_stage("challenge", p)
        _, audit = t.replay(self.root, self.trial)
        self.assertEqual(audit["passes"]["challenge"]["calls"], 0)
        self.assertEqual(audit["units"][0]["result"], row(3))

    def test_request_must_match_before_client_or_cache(self):
        doc = self.prepare()
        path = self.root / "propose.json"
        changed = d.read(path)
        changed["requests"].append(changed["requests"][0])
        path.write_text(t.rule.compact(changed) + "\n")
        with patch.object(d, "run", side_effect=AssertionError), self.assertRaisesRegex(
            t.prior.ac.AccuracyError, "reconstruction"
        ):
            t.run(self.root, "propose", doc, live=True)

    def test_offline_replay_refuses_foreign_binding(self):
        self.run_stage("propose")
        file = next((self.root / "cache/propose").glob("*.json"))
        file.write_text(t.rule.compact(dict(d.read(file), binding="0" * 64)))
        with self.assertRaisesRegex(d.ERROR, "does not match"):
            t.replay_pass(self.root, self.trial.cases, "propose")

    def test_filtered_rows_and_unaligned_dialogue_cannot_supply_a_citation(self):
        src = [
            dict(ordinal=1, group=3, group_label="S", text="A"),
            dict(ordinal=2, target="no"),
        ]
        data = t.inventory(
            src, dict(rows={"1": "people P; dialogue B"}, unaligned={"1": "C"})
        )
        self.assertEqual(data[3]["rows"], [dict(row=1, text="A", dialogue="B")])
        with self.assertRaisesRegex(t.prior.ac.AccuracyError, "repeated source row"):
            t.inventory([src[0]] * 2, {})

    def test_study_and_endpoint_labels_do_not_reach_prompts(self):
        _, a = t.requests(self.trial.cases, "propose")
        _, b = t.requests(
            {
                ("different", "x", "q", "anything"): sample(
                    new=dict(row(12), gold=3, endpoint="other")
                )
            },
            "propose",
        )
        self.assertEqual(a, b)

    def test_incomplete_cache_blocks_scoring_before_the_first_endpoint(self):
        p = self.run_stage("propose")
        self.run_stage("challenge", p)
        _, audit = t.replay(self.root, self.trial)
        d.write(self.root / "decisions.json", audit)
        next((self.root / "cache/challenge").glob("*.json")).unlink()
        with patch.object(t, "ROOT", self.root), patch.object(
            t, "load", return_value=self.trial
        ), patch.object(
            score, "evaluate", side_effect=AssertionError
        ), self.assertRaisesRegex(d.ERROR, "missing recording"):
            score.verified_report()
