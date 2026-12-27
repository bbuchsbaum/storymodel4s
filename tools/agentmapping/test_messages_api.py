"""Direct transport, record/replay and failure tests with an in-process fake HTTPS endpoint."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

import messages_api as api
import run_export as driver
import subscription_cli as cli
import test_run_export as fixture


PROFILE = "anthropic-messages-v1"
MODEL = fixture.MODEL
SECRET = "synthetic-authorization-must-stay-private"
ENV = {"ANTHROPIC_API_KEY": SECRET}
CACHE_FIXTURE = fixture.FIXTURE.with_name("messages-record.json")


def reply(text='{"units": []}'):
    return dict(type="message", role="assistant", model=MODEL, stop_reason="end_turn",
                content=[{"type": "text", "text": text}],
                usage={"input_tokens": 12, "output_tokens": 5, "cache_read_input_tokens": 40})


class Direct(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.export = self.root / "export"
        self.cache = self.root / "records"
        self.receipt = self.root / "receipt"
        self.prompt, = fixture.write_export(
            str(self.export), sessions={("p02", "recall"): fixture.SESSIONS["p02", "recall"]})
        self.path = self.cache / (api.cache_key(MODEL, fixture.SYSTEM, self.prompt) + ".json")
        self.http = Mock()
        self.response = self.http.return_value.getresponse.return_value
        self.response.status = 200
        self.respond(reply())
        for stub in (patch.object(api.http.client, "HTTPSConnection", self.http),
                     patch.object(driver.subprocess, "run", side_effect=AssertionError("CLI"))):
            stub.start()
            self.addCleanup(stub.stop)

    def respond(self, doc):
        self.response.read.return_value = json.dumps(doc).encode()

    def drive(self, env=ENV):
        args = [str(self.export), str(self.cache), "--model", MODEL, "--provider", PROFILE,
                "--receipt", str(self.receipt)]
        out = io.StringIO()
        with contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
            code = driver.main(args, environ=env)
        self.assertNotIn(SECRET, out.getvalue())
        self.assertNotIn(self.prompt, out.getvalue())
        for file in self.root.rglob("*"):
            if file.is_file():
                self.assertNotIn(SECRET.encode(), file.read_bytes())
        return code

    def test_fixed_endpoint_authentication_and_payload(self):
        self.assertEqual(self.drive(), 0)
        self.http.assert_called_once_with("api.anthropic.com", timeout=600)
        request = self.http.return_value.request
        self.assertEqual(request.call_count, 1)
        method, target, body, headers = request.call_args.args
        self.assertEqual((method, target), ("POST", "/v1/messages"))
        self.assertEqual(headers, {"Content-Type": "application/json",
                                   "anthropic-version": "2026-10-21",
                                   "Authorization": "Bearer " + SECRET})
        self.assertEqual(json.loads(body), dict(system=fixture.SYSTEM, model=MODEL, stream=False,
            max_tokens=8192, messages=[dict(role="user", content=self.prompt)]))
        self.http.return_value.close.assert_called_once()

    def test_only_selected_fields_enter_the_scala_fixture(self):
        expected = json.loads(CACHE_FIXTURE.read_text())
        doc = reply(expected["responseText"])
        doc["content"].insert(0, dict(type="thinking", thinking=SECRET))
        doc["debug"] = SECRET
        doc["usage"]["debug"] = SECRET
        self.respond(doc)
        with patch.object(api.time, "monotonic", side_effect=[1.5, 4.0]):
            self.assertEqual(self.drive(), 0)
        self.assertEqual(json.loads(self.path.read_text()), expected)
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)

    def test_no_network_or_credentials_on_cache_hit(self):
        self.assertEqual(self.drive(), 0)
        first = json.loads(self.receipt.read_text())
        self.assertEqual((first["provider"], first["newCalls"]), (PROFILE, 1))
        self.assertEqual(self.drive({}), 0)
        self.assertEqual(json.loads(self.receipt.read_text())["newCalls"], 0)
        self.assertEqual(self.http.call_count, 1)

    def test_missing_and_invalid_key(self):
        for key in ("", " ", "bad\nheader", " leading", "x\0", "\u00f1"):
            self.assertEqual(self.drive({"ANTHROPIC_API_KEY": key}), 2)
        self.http.assert_not_called()
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_provider_keys_are_disjoint(self):
        self.assertNotEqual(self.path.stem, cli.cache_key(MODEL, fixture.SYSTEM, self.prompt))

    def test_records_cannot_cross_between_clients(self):
        live = json.loads(CACHE_FIXTURE.read_text())
        legacy = json.loads(fixture.FIXTURE.read_text())
        self.assertIsNotNone(driver.import_refusal(live))
        self.assertIsNotNone(driver.import_refusal(legacy, PROFILE))
        self.assertIsNone(driver.import_refusal(live, PROFILE))
        self.assertIsNone(driver.import_refusal(legacy))
        for name in api.MARKERS:
            self.assertIsNotNone(driver.import_refusal({**legacy, name: None}))

    def test_bad_profile_never_falls_back_to_a_live_call(self):
        self.cache.mkdir()
        record = json.loads(CACHE_FIXTURE.read_text())
        for key, value in [("apiVersion", "other"), ("provider", None), ("maxTokens", 8192.0),
                           ("stopReason", "max_tokens"), ("modelUsage", ["unknown"]),
                           ("result", "conflict"), ("cliVersion", None), ("promptSha", "0" * 64)]:
            with self.subTest(key=key):
                self.path.write_text(json.dumps({**record, key: value}))
                self.assertEqual(self.drive(), 1)
        self.http.assert_not_called()

    def test_disappearing_record_has_no_sender(self):
        with self.assertRaisesRegex(cli.ProtocolFailure, "disappeared"):
            api.call(MODEL, self.prompt, fixture.SYSTEM, self.cache, None, check=lambda _: None)
        self.http.assert_not_called()

    def test_http_error_or_redirect_never_forwards_credentials(self):
        self.response.status = 307
        self.response.read.side_effect = AssertionError("error body read")
        self.assertEqual(self.drive(), 1)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.http.call_count, 1)

    def test_concurrent_writers_send_one_request_between_them(self):
        self.cache.mkdir()
        ready = threading.Barrier(2, timeout=10)
        refused = threading.Event()
        check = driver.checker(MODEL, fixture.SYSTEM, self.prompt, PROFILE)

        def answer(*_):
            self.assertTrue(refused.wait(10), "the second writer must stop before sending")
            return reply()

        sender = Mock(side_effect=answer)

        def write():
            ready.wait()
            try:
                return api.call(MODEL, self.prompt, fixture.SYSTEM, self.cache, sender, check=check)
            except cli.ProtocolFailure as exc:
                self.assertIn("uncertain delivery", str(exc))
                refused.set()
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(write) for _ in range(2)]
            results = [f.result() for f in futures]
        self.assertEqual(sender.call_count, 1)
        self.assertCountEqual(results, [None, json.loads(self.path.read_text())])
        self.assertEqual(list(self.cache.iterdir()), [self.path])

    def test_uncertain_delivery_is_not_automatically_charged_again(self):
        self.response.read.side_effect = OSError(SECRET)
        self.assertEqual(self.drive(), 1)
        self.assertEqual(self.drive(), 1)
        self.assertTrue(self.path.with_suffix(".pending").is_file())
        self.assertFalse(self.path.exists())
        self.assertEqual(self.http.call_count, 1)

    def test_truncated_or_untrusted_response_is_never_recorded(self):
        invalid = [dict(model="other"), dict(role="user"), dict(type="error"),
                   dict(stop_reason="max_tokens"), dict(stop_reason="refusal"),
                   dict(usage={}), dict(content=[]), dict(content=[{"type": "tool_use"}]),
                   dict(content=reply()["content"] * 2), reply(""), reply("\ud800")]
        for k in ("input_tokens", "output_tokens", "cache_read_input_tokens"):
            for value in (None, False, -1, 1.0, 2**63):
                invalid.append(dict(usage={**reply()["usage"], k: value}))
        for i, change in enumerate(invalid):
            with self.subTest(index=i):
                self.respond({**reply(), **change})
                self.assertEqual(self.drive(), 1)
                self.assertFalse(self.path.exists())
                self.path.with_suffix(".pending").unlink()

    def test_malformed_big_or_duplicate_response_is_never_recorded(self):
        raw = json.dumps(reply()).encode()
        for data in (b'{', b'\xff', b'{"type":"other",' + raw[1:],
                     b'{"debug":NaN,' + raw[1:], raw + b" " * api.MAX_BYTES):
            self.response.read.return_value = data
            self.assertEqual(self.drive(), 1)
            self.assertFalse(self.path.exists())
            self.path.with_suffix(".pending").unlink()

    def test_explicit_parse_retry_is_a_separate_exchange(self):
        self.response.read.side_effect = [
            json.dumps(reply("bad-format")).encode(), json.dumps(reply()).encode()]
        self.assertEqual(self.drive(), 0)
        self.assertEqual(json.loads(self.receipt.read_text())["newCalls"], 2)
        calls = self.http.return_value.request.call_args_list
        retry = json.loads(calls[1].args[2])["messages"][0]["content"]
        self.assertEqual(retry, fixture.retry(self.prompt, 1))
        self.assertEqual(self.drive({}), 0)
        self.assertEqual(self.http.call_count, 2)


if __name__ == "__main__":
    unittest.main()
