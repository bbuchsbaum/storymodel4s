"""Synthetic subscription transport tests. No live network or model client."""
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import subprocess

import crossfilm_run as r
import crossfilm_studies as studies


def queue():
    prompt = "P"
    system = "S"
    model = studies.MODEL
    binding = "a" * 64
    job = {
        "key": r.key(model, system, prompt, binding),
        "binding": binding,
        "prompt": prompt,
        "units": [1],
    }
    return dict(
        schema=r.SCHEMA,
        recipe=r.RECIPE,
        attempts=3,
        system=system,
        model=model,
        requests=[job],
    )


class Transport(unittest.TestCase):
    def setUp(self):
        scope = tempfile.TemporaryDirectory()
        self.addCleanup(scope.cleanup)
        root = Path(scope.name)
        self.path = root / "jobs.json"
        self.cache = root / "cache"
        self.doc = queue()
        r.write(self.path, self.doc)

    @staticmethod
    def reply(text):
        return subprocess.CompletedProcess(
            [],
            0,
            json.dumps(
                {
                    "result": text,
                    "modelUsage": {studies.MODEL: {}},
                    "usage": {"input_tokens": 10, "output_tokens": 3},
                }
            ),
            "",
        )

    def test_default_offline_and_fresh_refuses_existing(self):
        with patch.object(r.client, "call", side_effect=AssertionError):
            with self.assertRaises(r.ERROR):
                r.run(self.path, self.cache)
            self.cache.mkdir()
            with self.assertRaises(FileExistsError):
                r.run(self.path, self.cache, live=True)

    def test_retry_binds_each_result_and_replays_without_client(self):
        raw = '{"units":[{"u":1,"opening":"r20"}]}'
        with patch.object(r.client, "cli_version", return_value="stub"), patch.dict(
            r.os.environ, {"ANTHROPIC_API_KEY": "unused"}, clear=True
        ), patch.object(
            r.client.subprocess,
            "run",
            side_effect=[self.reply('{"units":[],"units":[]}'), self.reply(raw)],
        ) as mock:
            result = r.run(self.path, self.cache, live=True)
            self.assertIs(result["resumed"], False)
            self.assertEqual(result["retries"], 1)
            self.assertEqual(result["input_tokens"], 20)
            self.assertEqual(mock.call_args.kwargs["input"], "P" + r.client.suffix(1))
            self.assertNotIn("ANTHROPIC_API_KEY", mock.call_args.kwargs["env"])
            self.assertIn("--no-session-persistence", mock.call_args.args[0])
        with patch.object(r.client, "call", side_effect=AssertionError):
            self.assertEqual(r.run(self.path, self.cache)["calls"], 2)
            self.assertEqual(
                r.request(self.doc, self.doc["requests"][0], self.cache)[0][0][
                    "opening"
                ],
                "r20",
            )
        path = next(self.cache.glob("*.json"))
        path.write_text(json.dumps(dict(r.read(path), binding="0" * 64)))
        with self.assertRaisesRegex(r.ERROR, "does not match"):
            r.run(self.path, self.cache)

    def test_denies_changed_prompt_or_duplicate_request_before_transport(self):
        doc = queue()
        doc["requests"][0]["prompt"] = "T"
        with self.assertRaises(r.ERROR):
            r.check_requests(doc)
        with self.assertRaises(r.ERROR):
            r.check_requests(dict(self.doc, requests=self.doc["requests"] * 2))

    def test_no_live_calls_when_environment_routes_to_another_provider(self):
        with patch.dict(r.os.environ, {"ANTHROPIC_BASE_URL": "routed"}), patch.object(
            r.client, "cli_version", side_effect=AssertionError
        ):
            with self.assertRaisesRegex(r.ERROR, "subscription"):
                r.run(self.path, self.cache, live=True)

    def test_legacy_and_new_readers_share_context_model_and_row_inventory(self):
        for study in studies.SOURCES:
            doc = studies.incumbent(study, self.doc)
            self.assertEqual(doc["model"], self.doc["model"])
            a, b = self.doc["requests"][0], doc["requests"][0]
            for k in ("prompt", "units", "binding"):
                self.assertEqual(a[k], b[k])
            self.assertNotEqual(a["key"], b["key"])
            self.assertNotEqual(self.doc["system"], doc["system"])

    def test_cannot_inject_a_checking_session_into_either_adapter(self):
        for study, loader in (
            ("sherlock", "sherlock_inputs"),
            ("filmfestival", "festival_inputs"),
        ):
            with patch.object(
                studies,
                loader,
                return_value=([dict(participant="extra", session="a", units=[])], {}),
            ):
                with self.assertRaisesRegex(studies.ac.AccuracyError, "unexpected"):
                    studies.manifest(study)

    def test_fences_are_not_permission_to_extract_embedded_json(self):
        raw = '```json\r\n{"units":[{"u":1,"quote":"r17 😀"}]}\r\n```\n'
        self.assertEqual(r.items(raw), [{"u": 1, "quote": "r17 😀"}])
        self.assertIsNone(r.items("x" + raw))
        self.assertIsNone(r.items(raw + "x"))
        self.assertIsNone(r.items(raw + raw))

    def test_timeout_survives_resume_and_cost_is_explicitly_incomplete(self):
        with patch.object(r.client, "cli_version", return_value="stub"), patch.dict(
            r.os.environ, {}, clear=True
        ), patch.object(
            r.client.subprocess,
            "run",
            side_effect=[
                subprocess.TimeoutExpired(["test"], 1),
                self.reply('{"units":[]}'),
            ],
        ):
            with self.assertRaises(subprocess.TimeoutExpired):
                r.run(self.path, self.cache, live=True)
            resumed = r.run(self.path, self.cache, live=True, resume=True)
            self.assertIs(resumed["resumed"], True)
            self.assertEqual(resumed["calls"], 2)
            self.assertEqual(resumed["prior_transport_failures"], 1)
            self.assertFalse(resumed["usage_complete"])
            self.assertIsNone(resumed["input_tokens"])
            self.assertEqual(resumed["successful_calls_only"]["input_tokens"], 10)
            self.assertEqual(r.run(self.path, self.cache)["calls"], 2)

    def test_transport_limit_does_not_reset_on_resume(self):
        with patch.object(r.client, "cli_version", return_value="stub"), patch.dict(
            r.os.environ, {}, clear=True
        ), patch.object(r.client.subprocess, "run", side_effect=TimeoutError) as f:
            for i in range(3):
                with self.assertRaises(TimeoutError):
                    r.run(self.path, self.cache, live=True, resume=i > 0)
            with self.assertRaisesRegex(r.ERROR, "attempts exhausted"):
                r.run(self.path, self.cache, live=True, resume=True)
            self.assertEqual(f.call_count, 3)
