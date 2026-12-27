"""Tests for run_export.py on an invented export, with the client stubbed. No model is called.

Run from the repository root: python3 tools/agentmapping/test_run_export.py

Most tests replace `subprocess.run` inside this process. `CommandLine` runs the script itself
against a stand-in `claude` executable placed first on the PATH (`STUB_CLIENT`).
"""

import argparse
import contextlib
import io
import itertools
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_export  # noqa: E402
import subscription_cli as client  # noqa: E402

# The record `TextExchangeSuite` (provider-agent) imports and replays for its prompt. The Scala
# test names the same model, system prompt and prompt as this file does.
FIXTURE = HERE.parents[1] / "provider-agent/src/test/resources/harness-cache"
FIXTURE = FIXTURE / "run_export-record.json"
# An export as `agentStudyPrepare` wrote it, and the cache this driver writes for it when one
# chunk's first reply does not parse. `RunExportCacheSuite` (pipeline) imports that cache with
# the code behind `agentHarnessImport` and bundles it with the code behind `agentStudyBundle`.
# The export's text is the synthetic study of `TranscriptStudySuite`, cut into two chunks.
RETRIED = HERE.parents[1] / "pipeline/src/test/resources/agentmapping/run-export"


def _scene(u, scene):
    answer = {"u": u, "narrative": scene, "narrative_film": None}
    return dict(answer, referent=scene, referent_film=None)


# What the stubbed client says to each chunk of RETRIED's export, try by try. The second
# chunk's first reply names scene 10 and holds a `NaN`: Python's reader takes that as an answer
# and the Scala reader does not, so the chunk must be asked again. The retry names scene 30.
RETRIED_REPLIES = (
    [json.dumps({"units": [_scene(1, 10), _scene(2, 30)]})],
    [
        "Voil\xe0 \N{EM DASH} unit 3:\n"
        + json.dumps({"units": [dict(_scene(3, 10), confidence=float("nan"))]}),
        json.dumps({"units": [_scene(3, 30)]}),
    ],
)
MODEL = "synthetic-model"
# Planted wherever the stubbed client could put words of its own; the driver must never print
# it. It is not a lower-case label, so it cannot pass for a `subtype`.
MARKER = "Kettle-Whistle-7f3a"
SYSTEM = "Say which scene each numbered unit tells of."
SUFFIX = "\nTry {attempt}: answer with the JSON object only."
# Invented sentences. No study's text is used here.
SESSIONS = {
    ("p01", "recall"): [
        "The kettle began to whistle.",
        "Nobody came to lift it.",
        "The cat watched the steam.",
    ],
    ("p02", "recall"): ["A boat left the pier at noon."],
}

STUB_CLIENT = r'''#!/usr/bin/env python3
"""A stand-in for the `claude` executable, for tests. It calls no model.

It answers from the plan that STUB_CLAUDE_PLAN names: {"model": the model to report,
"replies": {SHA-256 of a prompt: the reply text}, "log": a file given one line per start}.
A prompt the plan does not hold is an error, so nothing unplanned is ever answered.
"""
import hashlib
import json
import os
import sys


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


with open(os.environ["STUB_CLAUDE_PLAN"], encoding="utf-8") as handle:
    plan = json.load(handle)


def log(entry):
    with open(plan["log"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


args = sys.argv[1:]
if args == ["--version"]:
    log({"version": True, "apiKey": "ANTHROPIC_API_KEY" in os.environ})
    print("stub-claude 0.0")
    sys.exit(0)
prompt = sys.stdin.buffer.read().decode("utf-8")
entry = {
    "promptSha": sha(prompt),
    "model": args[args.index("--model") + 1],
    "systemSha": sha(args[args.index("--system-prompt") + 1]),
    "apiKey": "ANTHROPIC_API_KEY" in os.environ,
    "filesInWorkingDirectory": len(os.listdir(".")),
}
log(entry)
if entry["promptSha"] not in plan["replies"]:
    print("no planned reply for prompt " + entry["promptSha"], file=sys.stderr)
    sys.exit(3)
reply = plan["replies"][entry["promptSha"]]
usage = {
    "input_tokens": len(prompt) // 4,
    "output_tokens": len(reply) // 4,
    "cache_read_input_tokens": 0,
}
body = {"type": "result", "is_error": False, "result": reply, "usage": usage}
body["modelUsage"] = {plan["model"]: {}}
print(json.dumps(body))
'''


def prompt_of(texts, lo, hi):
    shown = "\n".join(f"[{u}] {text}" for u, text in enumerate(texts, start=1))
    return f"{shown}\nMap units {lo}-{hi}."


def units_reply(prompt):
    """A reply the replay accepts, for the units the prompt asks about."""
    lo, hi = (int(n) for n in re.search(r"Map units (\d+)-(\d+)\.", prompt).groups())
    scene = {"narrative": 10, "narrative_film": None}
    scene.update({"referent": 30, "referent_film": None})
    return json.dumps({"units": [dict(scene, u=u) for u in range(lo, hi + 1)]})


def write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pathlib.Path(path).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")


def write_export(directory, chunk=2, index_changes=None, sessions=None):
    """Write an invented study export; returns its prompts in the export's order."""
    entries, prompts = [], []
    for (participant, session), texts in (sessions or SESSIONS).items():
        bounds = [
            (lo, min(lo + chunk - 1, len(texts)))
            for lo in range(1, len(texts) + 1, chunk)
        ]
        own = [prompt_of(texts, lo, hi) for lo, hi in bounds]
        name = f"sessions/{participant}_{session}.json"
        doc = {
            "participant": participant,
            "session": session,
            "units": [
                {"u": u, "row": u, "text": text}
                for u, text in enumerate(texts, start=1)
            ],
            "chunks": [
                {"lo": lo, "hi": hi, "prompt": p} for (lo, hi), p in zip(bounds, own)
            ],
        }
        write_json(os.path.join(directory, name), doc)
        entries.append(
            {
                "participant": participant,
                "session": session,
                "file": name,
                "promptSha256": [client.sha(p) for p in own],
            }
        )
        prompts += own
    index = {
        "schema": "storymodel4s.agentmapping.study-export/v1",
        "model": MODEL,
        "condition": "synthetic",
        "system": SYSTEM,
        "systemSha256": client.sha(SYSTEM),
        "replyProtocol": "strict-chunked/v1",
        "attempts": 3,
        "retrySuffix": SUFFIX,
        "extras": [],
        "unitLine": "[{u}] {text}",
        "chunkLine": "Map units {lo}-{hi}.",
        "manifestSha256": "0" * 64,
        "sessions": entries,
    }
    index.update(index_changes or {})
    write_json(os.path.join(directory, "index.json"), index)
    return prompts


def retry(prompt, attempt, suffix=SUFFIX):
    return prompt + suffix.replace("{attempt}", str(attempt))


class Together:
    """Holds a call until another is in flight with it, or for a moment if none comes.

    A call is counted when it starts and held here before it is answered. So if the driver
    would make two calls at once, the second starts while the first is still held, and both are
    counted, however the threads happen to run. Calls made one after another each wait out the
    moment alone.
    """

    def __init__(self, moment=0.25):
        self.moment = moment
        self.in_flight = 0
        self.changed = threading.Condition()

    def __enter__(self):
        with self.changed:
            self.in_flight += 1
            self.changed.notify_all()
            self.changed.wait_for(lambda: self.in_flight > 1, timeout=self.moment)

    def __exit__(self, *raised):
        with self.changed:
            self.in_flight -= 1


class Stub:
    """Stands in for `subprocess.run`: answers by exact prompt and counts every start."""

    def __init__(
        self,
        replies=None,
        reported=(MODEL,),
        usage=None,
        misreported=(),
        faults=None,
        planned_only=False,
        together=None,
    ):
        self.replies = replies or {}
        self.reported = reported
        # Prompts whose reply comes back naming another model.
        self.misreported = misreported
        self.usage = (
            {"input_tokens": 12, "output_tokens": 5} if usage is None else usage
        )
        # {prompt: what the client returns instead, one for each time the prompt is asked}.
        self.faults = {prompt: list(given) for prompt, given in (faults or {}).items()}
        # Whether a prompt with no reply above is a mistake of the test's.
        self.planned_only = planned_only
        self.together = together or contextlib.nullcontext()
        self.asked, self.commands, self.versions = [], [], 0

    @property
    def starts(self):
        """Every time the client was started, whether to ask a model or its version."""
        return len(self.asked) + self.versions

    def __call__(self, cmd, **kwargs):
        if cmd == ["claude", "--version"]:
            self.versions += 1
            return argparse.Namespace(stdout="stub 1.0\n", returncode=0)
        prompt = kwargs["input"]
        self.asked.append(prompt)
        self.commands.append((cmd, kwargs))
        with self.together:
            return self.answer(prompt)

    def answer(self, prompt):
        if self.faults.get(prompt):
            return self.faults[prompt].pop(0)
        if self.planned_only and prompt not in self.replies:
            raise AssertionError("the driver asked a prompt the test did not plan")
        reported = ("another-model",) if prompt in self.misreported else self.reported
        planned = prompt in self.replies
        body = {
            "result": self.replies[prompt] if planned else units_reply(prompt),
            "usage": self.usage,
            "modelUsage": {name: {} for name in reported},
        }
        return argparse.Namespace(stdout=json.dumps(body), returncode=0)


class Driver(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.export = os.path.join(self.dir.name, "export")
        self.cache = os.path.join(self.dir.name, "cache")
        self.prompts = write_export(self.export)
        # A transport error would otherwise wait before its retry.
        self.patch(client.time, "sleep", lambda seconds: None)

    def patch(self, owner, name, value):
        self.addCleanup(setattr, owner, name, getattr(owner, name))
        setattr(owner, name, value)

    def stub(self, replies=None, **settings):
        made = Stub(replies, **settings)
        self.patch(client.subprocess, "run", made)
        return made

    def drive(self, *extra, model=MODEL, environ=None):
        """(exit status, standard output, standard error) of one run."""
        out, err = io.StringIO(), io.StringIO()
        argv = [self.export, self.cache, "--model", model, "--jobs", "1", *extra]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_export.main(argv, environ={} if environ is None else environ)
        return code, out.getvalue(), err.getvalue()

    def records(self):
        """{cache file name: record} of everything in the cache."""
        found = {}
        for name in sorted(os.listdir(self.cache)):
            with open(os.path.join(self.cache, name), encoding="utf-8") as handle:
                found[name] = json.load(handle)
        return found

    def key(self, prompt):
        return client.cache_key(MODEL, SYSTEM, prompt) + ".json"

    def receipt(self, *extra):
        path = os.path.join(self.dir.name, "receipt.json")
        code, out, err = self.drive("--receipt", path, *extra)
        with open(path, encoding="utf-8") as handle:
            return code, out, err, json.load(handle)

    def every_call_takes_two_and_a_half_seconds(self):
        """A call reads the monotonic clock when it starts and when its reply is back."""
        clock = itertools.cycle([1000.0, 1002.5])
        self.patch(client.time, "monotonic", lambda: next(clock))


class Records(Driver):
    def test_every_prompt_is_recorded_under_its_content_in_the_form_the_import_reads(
        self,
    ):
        stub = self.stub()
        code, out, err = self.drive()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(stub.asked, self.prompts)
        self.assertEqual(
            out,
            "sessions=2 chunks=3 accepted=3 failed=0 exchanges=3 calls=3 "
            f"model={MODEL}\n",
        )
        records = self.records()
        self.assertEqual(sorted(records), sorted(self.key(p) for p in self.prompts))
        for prompt in self.prompts:
            record = records[self.key(prompt)]
            # What HarnessCacheImport keys a record by, and what it requires of one.
            self.assertEqual(record["model"], MODEL)
            self.assertEqual(record["systemSha"], client.sha(SYSTEM))
            self.assertEqual(record["promptSha"], client.sha(prompt))
            self.assertEqual(record["result"], units_reply(prompt))
            self.assertEqual(record["modelUsage"], [MODEL])
            self.assertEqual(record["usage"], {"input_tokens": 12, "output_tokens": 5})
            self.assertIsInstance(record["seconds"], float)
            self.assertGreaterEqual(record["seconds"], 0)
            self.assertEqual(record["cliVersion"], "stub 1.0")
            self.assertIsNone(run_export.import_refusal(record))

    def test_the_client_is_asked_for_the_named_model_on_the_subscription(self):
        stub = self.stub()
        self.patch(os, "environ", dict(os.environ, ANTHROPIC_API_KEY="k"))
        self.assertEqual(self.drive()[0], 0)
        for (cmd, kwargs), prompt in zip(stub.commands, self.prompts):
            self.assertEqual(
                cmd[:6], ["claude", "-p", "--model", MODEL, "--system-prompt", SYSTEM]
            )
            self.assertEqual(cmd[6:], client.CLI_FLAGS)
            self.assertEqual(kwargs["input"], prompt)
            self.assertNotIn("ANTHROPIC_API_KEY", kwargs["env"])

    def test_a_record_the_import_would_refuse_is_not_written(self):
        for usage in ({"input_tokens": 12}, {"input_tokens": 12, "output_tokens": -1}):
            stub = self.stub(usage=usage)
            code, out, err = self.drive()
            self.assertEqual((code, out), (1, ""))
            self.assertRegex(err, r"^failed: the record \w+\.json is unusable: .*\n$")
            self.assertIn("output_tokens", err)
            self.assertEqual(len(stub.asked), 1)
            self.assertEqual(os.listdir(self.cache), [])

    def test_the_cache_file_name_is_the_hash_of_one_fixed_form_of_the_exchange(self):
        """A run finds its earlier replies by these names, so the form may never drift.

        The digest was computed outside Python (perl and shasum) over 111 bytes of ASCII: the
        JSON array of the model, the system prompt and the prompt, in that order, separated by
        a comma and a space, with every character outside ASCII written as a `u` escape (the
        emoji as a surrogate pair) and the line break as a backslash and an n.
        """
        system = "Zo\xeb asks which scene."
        prompt = "[1] The caf\xe9 door stuck. \U0001f600\nMap units 1-1."
        self.assertEqual(
            client.cache_key(MODEL, system, prompt),
            "8434c7b26c209ab3ad8f46be179f561aab7db8b0b48426f98e2371ebfaf22f40",
        )

    def test_a_record_that_cannot_be_written_whole_leaves_nothing_under_its_name(self):
        def disk_full(record, handle):
            handle.write('{"model": "synth')
            handle.flush()
            raise OSError(28, "No space left on device")

        stub = self.stub()
        whole = client.json.dump
        self.patch(client.json, "dump", disk_full)
        code, out, err = self.drive()
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err,
            "failed: cannot run the client or write the cache "
            "([Errno 28] No space left on device)\n",
        )
        self.assertEqual(len(stub.asked), 1)
        # Neither the record's name, which a later run would read as a reply, nor a remnant.
        self.assertEqual(os.listdir(self.cache), [])
        self.patch(client.json, "dump", whole)
        again = self.stub()
        self.assertEqual(self.drive()[0], 0)
        self.assertEqual(again.asked, self.prompts)
        self.assertEqual(
            sorted(self.records()), sorted(self.key(p) for p in self.prompts)
        )

    def test_a_wall_clock_set_back_during_a_call_does_not_cost_the_reply(self):
        self.stub()
        wall = itertools.count(2000.0, -30.0)
        self.patch(client.time, "time", lambda: next(wall))
        code, out, err = self.drive()
        self.assertEqual((code, err), (0, ""))
        for record in self.records().values():
            self.assertGreaterEqual(record["seconds"], 0)

    def test_what_the_import_requires_of_a_record(self):
        good = {"model": "m", "systemSha": "0" * 64, "promptSha": "ab" * 32}
        good.update(result="x", seconds=0.5)
        good["usage"] = {"input_tokens": 1, "output_tokens": 2**63 - 1}
        self.assertIsNone(run_export.import_refusal(good))
        for change in (
            {"model": None},
            {"model": 1},
            {"systemSha": None},
            {"systemSha": "0" * 63},
            {"systemSha": "0" * 65},
            {"systemSha": "A" * 64},
            {"promptSha": "g" * 64},
            {"promptSha": "0" * 64 + "\n"},
            {"result": None},
            {"seconds": -0.1},
            {"seconds": float("inf")},
            {"seconds": float("nan")},
            {"seconds": 10**400},
            {"seconds": True},
            {"usage": None},
            {"usage": {"input_tokens": 1}},
            {"usage": {"input_tokens": 1.5, "output_tokens": 1}},
            {"usage": {"input_tokens": True, "output_tokens": 1}},
            {"usage": {"input_tokens": -1, "output_tokens": 1}},
            {"usage": {"input_tokens": 1, "output_tokens": 2**63}},
            {"cliVersion": float("nan")},
            {"modelUsage": [float("-inf")]},
            {"usage": {"input_tokens": 1, "output_tokens": 1, "other": [float("inf")]}},
        ):
            self.assertIsNotNone(
                run_export.import_refusal(dict(good, **change)), change
            )
        self.assertIsNotNone(run_export.import_refusal([good]))

    def test_the_import_refusals_name_each_rule(self):
        good = {"model": "m", "systemSha": "0" * 64, "promptSha": "0" * 64}
        good.update(
            result="x", seconds=1, usage={"input_tokens": 0, "output_tokens": 0}
        )
        said = {
            "model": "it names no model",
            "systemSha": "its systemSha is not 64 lowercase hexadecimal digits",
            "promptSha": "its promptSha is not 64 lowercase hexadecimal digits",
            "result": "it has no reply text",
            "seconds": "it has no duration",
        }
        found = {
            field: run_export.import_refusal(
                {k: v for k, v in good.items() if k != field}
            )
            for field in said
        }
        found["nan"] = run_export.import_refusal(dict(good, extra=float("nan")))
        said["nan"] = "it holds a number that is not finite"
        self.assertEqual(found, said)

    def test_a_recorded_record_with_a_non_finite_number_stops_the_run(self):
        self.stub()
        self.drive()
        name = sorted(self.records())[0]
        path = os.path.join(self.cache, name)
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text[:-1] + ', "extra": NaN}')
        code, _, err = self.drive()
        self.assertEqual(
            (code, err),
            (
                1,
                f"failed: the record {name} is unusable: it holds a number that is "
                "not finite\n",
            ),
        )


class ScalaFixture(Driver):
    def test_the_record_the_scala_import_is_tested_on_is_the_one_the_driver_writes(
        self,
    ):
        """Both sides are held to one file: the driver must write exactly FIXTURE, and
        `TextExchangeSuite` must import FIXTURE under the key of this prompt."""
        prompt = self.prompts[-1]
        self.assertEqual(prompt, "[1] A boat left the pier at noon.\nMap units 1-1.")
        usage = {"input_tokens": 12, "output_tokens": 5, "cache_read_input_tokens": 40}
        self.stub(usage=usage)
        self.every_call_takes_two_and_a_half_seconds()
        self.assertEqual(self.drive()[0], 0)
        written = pathlib.Path(self.cache, self.key(prompt)).read_bytes()
        self.assertEqual(written, FIXTURE.read_bytes())


class RetriedChunkFixture(Driver):
    """RETRIED is exactly what the driver writes, so the Scala suite tests the driver's bytes.

    When the export has to change (a new prompt recipe, say), prepare it again with
    `agentStudyPrepare` from its own source.csv, parts.json and manifest.json and the raw
    transcript in session-0.json, then run this test once with RUN_EXPORT_WRITE_FIXTURE=1:
    it then writes the cache in place of comparing it.
    """

    def setUp(self):
        super().setUp()
        self.export = str(RETRIED / "export")
        with open(RETRIED / "export/index.json", encoding="utf-8") as handle:
            self.index = json.load(handle)
        (entry,) = self.index["sessions"]
        with open(RETRIED / "export" / entry["file"], encoding="utf-8") as handle:
            self.chunks = json.load(handle)["chunks"]

    def test_the_driver_writes_the_committed_cache_for_the_committed_export(self):
        self.assertEqual(self.index["model"], MODEL)
        self.assertEqual([(c["lo"], c["hi"]) for c in self.chunks], [(1, 2), (3, 3)])
        prompts = [c["prompt"] for c in self.chunks]
        # Text outside ASCII and outside the basic plane: the file names and hashes are of it.
        self.assertTrue(all(max(map(ord, p)) > 0xFFFF for p in prompts))
        planned = {}
        for prompt, replies in zip(prompts, RETRIED_REPLIES):
            for n, reply in enumerate(replies):
                asked = retry(prompt, n, self.index["retrySuffix"]) if n else prompt
                planned[asked] = reply
        unparsed, parsed = RETRIED_REPLIES[1]
        # The reply that forces the retry is one a laxer reading would have taken.
        self.assertFalse(run_export.accepted(unparsed))
        self.assertEqual(client.parse_json(unparsed)["units"][0]["narrative"], 10)
        self.assertTrue(run_export.accepted(parsed))
        stub = self.stub(planned, planned_only=True)
        self.every_call_takes_two_and_a_half_seconds()
        code, out, err, receipt = self.receipt()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(stub.asked, list(planned))
        self.assertEqual(
            out,
            "sessions=1 chunks=2 accepted=2 failed=0 exchanges=3 calls=3 "
            f"model={MODEL}\n",
        )
        chunks = receipt["sessions"][0]["chunks"]
        self.assertEqual(
            [(c["attempts"], c["accepted"]) for c in chunks], [(1, True), (2, True)]
        )
        written = {
            name: pathlib.Path(self.cache, name).read_bytes()
            for name in os.listdir(self.cache)
        }
        self.assertEqual(
            sorted(written),
            sorted(
                client.cache_key(MODEL, self.index["system"], p) + ".json"
                for p in planned
            ),
        )
        if os.environ.get("RUN_EXPORT_WRITE_FIXTURE"):
            for old in (RETRIED / "cache").glob("*.json"):
                old.unlink()
            for name, raw in written.items():
                (RETRIED / "cache" / name).write_bytes(raw)
        committed = {p.name: p.read_bytes() for p in (RETRIED / "cache").iterdir()}
        self.assertEqual(written, committed)


class Retries(Driver):
    def test_a_reply_that_does_not_parse_is_asked_for_again_with_the_exports_suffix(
        self,
    ):
        first, second, third = self.prompts
        stub = self.stub({second: "I would rather describe it in words."})
        code, out, err, receipt = self.receipt()
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(stub.asked, [first, second, retry(second, 1), third])
        self.assertTrue(
            stub.asked[2].endswith("\nTry 1: answer with the JSON object only.")
        )
        self.assertIn("accepted=3 failed=0 exchanges=4 calls=4", out)
        records = self.records()
        # The reply that did not parse is kept as it came, under its own prompt.
        self.assertEqual(
            records[self.key(second)]["result"], "I would rather describe it in words."
        )
        self.assertEqual(
            records[self.key(retry(second, 1))]["result"], units_reply(second)
        )
        self.assertEqual(
            records[self.key(retry(second, 1))]["promptSha"],
            client.sha(retry(second, 1)),
        )
        chunks = receipt["sessions"][0]["chunks"]
        self.assertEqual(
            [
                (c["chunk"], c["lo"], c["hi"], c["attempts"], c["accepted"])
                for c in chunks
            ],
            [(0, 1, 2, 1, True), (1, 3, 3, 2, True)],
        )
        self.assertEqual(
            [name + ".json" for name in chunks[1]["exchanges"]],
            [self.key(second), self.key(retry(second, 1))],
        )
        self.assertEqual(
            (receipt["attempts"], receipt["retrySuffix"], receipt["retryRuleDeclared"]),
            (3, SUFFIX, True),
        )
        self.assertNotIn("kettle", json.dumps(receipt))

    def test_a_chunk_that_never_parses_is_recorded_as_failed_and_nothing_is_repaired(
        self,
    ):
        first, second, third = self.prompts
        # Each is close to an answer; none is one. The driver must not mend any of them.
        broken = {
            second: '{"units": [{"u": 3, "narrative": 10,}]}',
            retry(second, 1): '{"units": {"u": 3}}',
            retry(second, 2): '[{"u": 3, "narrative": 10}]',
        }
        stub = self.stub(broken)
        code, out, err, receipt = self.receipt()
        self.assertEqual(code, 0)
        self.assertEqual(stub.asked, [first, *broken, third])
        self.assertEqual(
            err,
            "failed chunk: p01_recall chunk 1 (units 3-3): no reply parsed in 3 tries\n",
        )
        self.assertIn("chunks=3 accepted=2 failed=1 exchanges=5 calls=5", out)
        records = self.records()
        self.assertEqual(len(records), 5)
        for prompt, reply in broken.items():
            self.assertEqual(records[self.key(prompt)]["result"], reply)
        failed = receipt["sessions"][0]["chunks"][1]
        self.assertEqual((failed["attempts"], failed["accepted"]), (3, False))
        self.assertEqual(
            [name + ".json" for name in failed["exchanges"]],
            [self.key(p) for p in broken],
        )

    def test_an_export_without_a_retry_rule_gets_two_retries_with_the_harness_suffix(
        self,
    ):
        index_path = os.path.join(self.export, "index.json")
        with open(index_path, encoding="utf-8") as handle:
            index = json.load(handle)
        del index["attempts"], index["retrySuffix"]
        write_json(index_path, index)
        first, second, third = self.prompts
        asked = [second + client.suffix(n) for n in range(3)]
        stub = self.stub({p: "not an answer" for p in asked})
        code, _, _, receipt = self.receipt()
        self.assertEqual(code, 0)
        self.assertEqual(stub.asked, [first, *asked, third])
        self.assertEqual(
            (receipt["attempts"], receipt["retrySuffix"], receipt["retryRuleDeclared"]),
            (3, client.SUFFIX, False),
        )

    def test_half_a_retry_rule_or_an_unusable_one_is_refused(self):
        index_path = os.path.join(self.export, "index.json")
        with open(index_path, encoding="utf-8") as handle:
            index = json.load(handle)
        stub = self.stub()
        for change in (
            {"attempts": None},
            {"attempts": 0},
            {"attempts": True},
            {"retrySuffix": "again"},
            {"retrySuffix": None},
        ):
            write_json(index_path, dict(index, **change))
            code, _, err = self.drive()
            self.assertEqual(
                (code, err), (2, "refused: the export's retry rule is unusable\n")
            )
        self.assertEqual(stub.starts, 0)

    def test_a_reply_is_accepted_only_if_the_replay_would_take_it(self):
        for text in (
            '{"units": []}',
            'Here you are:\n{"units": [{"u": 1, "rows": [r114, r7]}]} Done.',
            '```json\n{"units": [{"u": 1}]}\n```',
        ):
            self.assertTrue(run_export.accepted(text), text)
        for text in (
            "",
            "no json",
            '{"units": 7}',
            '{"units": {"u": 1}}',
            '{"answers": []}',
            '[{"u": 1}]',
            '```json {"units": []} ```',
            # Python's reader takes these three; the Scala reader does not.
            '{"units": [{"u": 1, "conf": NaN}]}',
            '{"units": [{"u": 1, "conf": Infinity}]}',
            '{"units": [{"u": 1, "conf": -Infinity}]}',
            "[" * 100000 + "]" * 100000,
        ):
            self.assertFalse(run_export.accepted(text), text[:40])
        # The harness reading is unchanged: it still takes the constant.
        self.assertEqual(str(client.parse_json('{"a": NaN}')["a"]), "nan")


DETAIL = {"replyProtocol": run_export.DETAIL_PROTOCOL}
# A detail reply to a chunk asking about units 1 and 2, as `DetailReply` reads one whole.
LAWFUL = json.dumps({"units": [{"u": 1, "atoms": []}, {"u": 2, "atoms": []}]})


# An integer literal one digit past Python's default limit on reading one.
LONG = "9" * 4301


def _units(*items):
    return json.dumps({"units": list(items)})


# (case, reply text, the scene rule's verdict, Scala's chunk verdict, Python's detail verdict).
#
# "The scene rule" is `AgentReplay.parseReply` (AgentReplay.scala 39-60) then a `units` array,
# which `run_export.accepted` mirrors. Before this change both the driver and
# `DetailReply.session` chose a detail chunk's try by it; now neither does.
# "Scala's chunk verdict" is what DetailReply.scala 813-821 makes of a try: `readRaw` (422-434)
# then the `Left` branches of `readChunk` (668-692). `DetailReply.session` reads the first try
# whose verdict is Read (765-781), and `detail_parsable` mirrors the verdict, so the driver and
# the reader stop at the same try. The verdicts were derived by reading the Scala source;
# DetailReplySuite runs the chunk-level ones.
DETAIL_REPLIES = (
    ("lawful reply", LAWFUL, True, "Read", True),
    # parseReply parses from the first `{` to the last `}` (53-58); readRaw's strict parse
    # fails, the whole text does not parse leniently, its braces do: SurroundingText (432-433).
    ("prose before", "Here are the atoms:\n" + LAWFUL, True, "SurroundingText", False),
    ("prose after", LAWFUL + "\nThat is all.", True, "SurroundingText", False),
    # parseReply drops the fence (42-50); readRaw sees the fence as surrounding text.
    ("code fence", "```json\n" + LAWFUL + "\n```", True, "SurroundingText", False),
    # parseReply rewrites `r12` after a space to 12 (AgentReplay.scala 33-34, 52); no parse in
    # readRaw reads it: NotJson (434).
    ("r12 unit", '{"units": [{"u": r12, "atoms": []}]}', True, "NotJson", False),
    # The lenient `io.circe.jawn.parse` (AgentReplay.scala 57) keeps one of the two; readRaw's
    # parser refuses a key given twice at any depth (422, 426) and says so (431).
    ("duplicate key", '{"units": [], "units": []}', True, "DuplicateKey", False),
    (
        "duplicate key in an atom",
        '{"units": [{"u": 1, "atoms": [{"q": "a", "q": "b"}]}]}',
        True,
        "DuplicateKey",
        False,
    ),
    (
        "extra top-level key",
        '{"units": [], "note": "x"}',
        True,
        "ExtraKey(note)",
        False,
    ),
    # Not chosen: parseReply finds no object and the array has no `units`. Read, NotAnObject
    # (427).
    ("not an object", "[]", False, "NotAnObject", False),
    ("not an object, naming units", '["units"]', False, "NotAnObject", False),
    ("units missing", "{}", False, "UnitsMissing", False),
    ("units not an array", '{"units": {}}', False, "UnitsNotArray", False),
    # Every asked unit is then Omitted (697).
    ("empty units", '{"units": []}', True, "Read", True),
    ("invalid JSON", '{"units": [', False, "NotJson", False),
    # jawn refuses the constant in both readers.
    ("NaN", '{"units": [{"u": 1, "atoms": [], "c": NaN}]}', False, "NotJson", False),
    (
        "units out of the asked order",
        _units({"u": 2, "atoms": []}, {"u": 1, "atoms": []}),
        True,
        "UnitsOutOfOrder(1, 2)",
        False,
    ),
    # Below the chunk: these leave the chunk Read. `1.0` is not an integer literal
    # (StudyReplay.strictInteger), so its item is a stray (680-681) and is not out of order;
    # a unit outside the chunk is a stray too (683); a unit given twice is refused as a unit
    # (698-699); an atom's refusal is the atom's (710).
    (
        "unit number 1.0 is no unit",
        _units({"u": 2, "atoms": []}, {"u": 1.0, "atoms": []}),
        True,
        "Read",
        True,
    ),
    (
        "unit outside the chunk first",
        _units({"u": 3, "atoms": []}, {"u": 1, "atoms": []}),
        True,
        "Read",
        True,
    ),
    (
        "unit number too large for an Int",
        _units({"u": 2, "atoms": []}, {"u": 2**31 + 1, "atoms": []}),
        True,
        "Read",
        True,
    ),
    (
        "unit given twice",
        _units({"u": 1, "atoms": []}, {"u": 1, "atoms": []}),
        True,
        "Read",
        True,
    ),
    ("atom refused", _units({"u": 1, "atoms": [{"q": "nowhere"}]}), True, "Read", True),
    # An integer literal past Python's 4300-digit limit: jawn reads it, and as a `u` it is a
    # stray (680-681). The scene rule's Python reader refuses it, though `parseReply` reads it.
    (
        "atom value of 4301 digits",
        '{"units": [{"u": 1, "atoms": [{"q": ' + LONG + "}]}]}",
        False,
        "Read",
        True,
    ),
    (
        "unit number of 4301 digits",
        '{"units": [{"u": 2, "atoms": []}, {"u": ' + LONG + ', "atoms": []}]}',
        False,
        "Read",
        True,
    ),
    # An exponent too large for a double: jawn reads it as a decimal, Python as an infinity;
    # as a `u` it is not an integer literal, so a stray (680-681).
    (
        "unit number 1e99999",
        '{"units": [{"u": 2, "atoms": []}, {"u": 1e99999, "atoms": []}]}',
        True,
        "Read",
        True,
    ),
    # jawn, like Python's reader, allows JSON whitespace around the value.
    ("whitespace around", "\n  " + LAWFUL + "\n", True, "Read", True),
)


class BindingProtocol(Driver):
    def test_framing_is_separate_from_atom_admission(self):
        rule = run_export.acceptance(
            {"replyProtocol": run_export.BINDING_PROTOCOL}, {"lo": 2, "hi": 3}
        )
        self.assertTrue(rule('{"bindings":[{"i":2,"invalid":true},{"i":3}]}'))
        for bad in (
            '{"bindings":[{"i":3},{"i":2}]}',
            '{"bindings":[{"i":2},{"i":2}]}',
            '{"bindings":[{"i":2.0},{"i":3}]}',
            '{"bindings":[{"i":2,"i":2},{"i":3}]}',
            '{"bindings":[{"i":2},{"i":3}],"accepted":true}',
            '{"bindings":[{"i":2}]}',
            '{"units":[]}', '{}', 'null', '[]',
        ):
            self.assertFalse(rule(bad), bad)

    def test_binding_recipe_is_checked_before_either_transport(self):
        path = pathlib.Path(self.export) / "index.json"
        original = json.loads(path.read_text())
        original.update(schema=run_export.BINDING_SCHEMA, attempts=1,
                        replyProtocol=run_export.BINDING_PROTOCOL)
        text = SYSTEM + " Additional synthetic instructions."
        # This fixture needs two different, correctly hashed systems without a copy of the prompt.
        self.patch(run_export.detail_account, "CLOSED_SYSTEM", client.sha(text))
        named = dict(original, system=text, systemSha256=client.sha(text),
                     promptRecipe="detail-binding-prompt/v2")
        for valid in (original, named):
            write_json(path, valid)
            self.assertEqual(run_export.load_export(self.export)[0], valid)

        stub = self.stub()
        self.patch(run_export.messages_api, "authorize", lambda env: self.fail("API access"))
        missing = dict(named)
        del missing["promptRecipe"]
        for bad in (missing, dict(named, promptRecipe="other"), dict(original, promptRecipe=None),
                    dict(original, promptRecipe=named["promptRecipe"])):
            write_json(path, bad)
            for provider in run_export.PROVIDERS:
                self.assertEqual(self.drive("--provider", provider),
                                 (2, "", "refused: binding prompt recipe and system differ\n"))
        self.assertEqual(stub.starts, 0)
        self.assertFalse(os.path.exists(self.cache))
    def test_binding_cannot_fall_through_to_scene_or_request_retries(self):
        path = pathlib.Path(self.export) / "index.json"
        index = json.loads(path.read_text())
        index.update(schema=run_export.BINDING_SCHEMA, attempts=1)
        for extra in ({}, {"replyProtocol": run_export.BINDING_PROTOCOL, "attempts": 2}):
            path.write_text(json.dumps({**index, **extra}))
            with self.assertRaises(run_export.ExportError):
                run_export.load_export(self.export)


class DetailProtocol(Driver):
    """A `detail-inventory/v1` export is driven by `DetailReply`'s chunk-level reading.

    The table `DETAIL_REPLIES` gives, for each reply shape, the Scala verdicts derived by
    reading DetailReply.scala and AgentReplay.scala (cited row by row there), and the Python
    ones asserted here. The driver and `DetailReply.session` both stop at the first try whose
    chunk verdict is Read, so for the shapes the scene rule takes and the chunk reading refuses
    (prose before or after, a code fence, an `r12` unit, a duplicate key, an extra top-level
    key, units out of order) both go on to the retry.
    """

    def test_each_reply_shape_gets_the_verdicts_the_scala_reader_gives_it(self):
        for case, text, chosen, chunk, parsable in DETAIL_REPLIES:
            with self.subTest(case):
                self.assertEqual(run_export.detail_parsable(text, [1, 2]), parsable)
                self.assertEqual(run_export.accepted(text), chosen)
                # The Python detail verdict is the Scala chunk verdict.
                self.assertEqual(parsable, chunk == "Read")

    def test_the_asked_units_are_the_chunks_in_the_sessions_order(self):
        doc = {"units": [{"u": 1}, {"u": 3}, {"u": 2}, {"u": 4}]}
        self.assertEqual(run_export.asked_units(doc, {"lo": 2, "hi": 3}, "s"), [3, 2])
        # In that order, 3 before 2 is in order and 2 before 3 is not.
        self.assertTrue(run_export.detail_parsable(_units({"u": 3}, {"u": 2}), [3, 2]))
        self.assertFalse(run_export.detail_parsable(_units({"u": 2}, {"u": 3}), [3, 2]))

    def test_a_detail_session_without_numbered_units_is_refused_and_a_scene_one_is_not(
        self,
    ):
        name = os.path.join(self.export, "sessions/p02_recall.json")
        with open(name, encoding="utf-8") as handle:
            doc = json.load(handle)
        doc["units"][0]["u"] = "1"
        write_json(name, doc)
        # A scene export does not read its units here.
        run_export.load_export(self.export)
        index_path = os.path.join(self.export, "index.json")
        with open(index_path, encoding="utf-8") as handle:
            index = json.load(handle)
        write_json(index_path, dict(index, **DETAIL))
        with self.assertRaisesRegex(
            run_export.ExportError, "p02_recall.json is malformed"
        ):
            run_export.load_export(self.export)

    def test_a_reply_the_detail_reader_refuses_is_asked_for_again_and_a_scene_one_is_not(
        self,
    ):
        first = self.prompts[0]
        refused = (
            "Here are the atoms:\n" + LAWFUL,
            '{"units": [{"u": r1, "atoms": []}, {"u": r2, "atoms": []}]}',
            LAWFUL.replace("{", '{"model": "x", ', 1),
        )
        for text in refused:
            for changes, tries in ((DETAIL, 2), ({}, 1)):
                with self.subTest(text=text[:30], protocol=changes):
                    where = tempfile.mkdtemp(dir=self.dir.name)
                    self.export = os.path.join(where, "export")
                    self.cache = os.path.join(where, "cache")
                    write_export(self.export, index_changes=changes)
                    self.stub({first: text, retry(first, 1): LAWFUL})
                    code, _, _, doc = self.receipt()
                    self.assertEqual(code, 0)
                    chunk = doc["sessions"][0]["chunks"][0]
                    self.assertEqual(
                        (chunk["attempts"], chunk["accepted"]), (tries, True)
                    )

    def test_a_detail_chunk_whose_every_reply_is_refused_has_failed(self):
        self.export = os.path.join(self.dir.name, "detail")
        self.prompts = write_export(self.export, index_changes=DETAIL)
        first = self.prompts[0]
        prose = "Atoms:\n" + LAWFUL
        self.stub({first: prose, retry(first, 1): prose, retry(first, 2): prose})
        code, _, err, doc = self.receipt()
        self.assertEqual(code, 0)
        chunk = doc["sessions"][0]["chunks"][0]
        self.assertEqual((chunk["attempts"], chunk["accepted"]), (3, False))
        self.assertIn("p01_recall chunk 0 (units 1-2): no reply parsed in 3 tries", err)


class Resume(Driver):
    def test_a_second_run_starts_the_client_not_once(self):
        first, second, third = self.prompts
        replies = {second: "words, not JSON"}
        replies.update({retry(third, n) if n else third: "nothing" for n in range(3)})
        stub = self.stub(replies)
        code, out, err, receipt = self.receipt()
        self.assertEqual(code, 0)
        self.assertEqual((len(stub.asked), stub.versions), (6, 1))
        self.assertIn("accepted=2 failed=1 exchanges=6 calls=6", out)
        before = self.records()
        again = self.stub(replies)
        code, out, err_again, receipt_again = self.receipt()
        self.assertEqual(code, 0)
        # Not a model call, and not a version query either.
        self.assertEqual((again.asked, again.versions, again.starts), ([], 0, 0))
        self.assertIn("accepted=2 failed=1 exchanges=6 calls=0", out)
        self.assertEqual(err_again, err)
        self.assertEqual(self.records(), before)
        self.assertEqual(receipt_again, dict(receipt, newCalls=0))
        self.assertEqual(receipt["newCalls"], 6)

    def test_a_stopped_run_asks_only_for_what_is_missing(self):
        first, second, third = self.prompts
        replies = {second: "words, not JSON"}
        stopped = self.stub(replies, misreported=(retry(second, 1),))
        code, out, err = self.drive()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("another-model", err)
        # The failure ended the run: the last chunk was never asked.
        self.assertEqual(stopped.asked, [first, second, retry(second, 1)])
        self.assertEqual(
            sorted(self.records()), sorted([self.key(first), self.key(second)])
        )
        resumed = self.stub({second: "a different reply that is never asked for"})
        code, out, _ = self.drive()
        self.assertEqual(code, 0)
        self.assertEqual(resumed.asked, [retry(second, 1), third])
        self.assertIn("accepted=3 failed=0 exchanges=4 calls=2", out)
        self.assertEqual(self.records()[self.key(second)]["result"], "words, not JSON")

    def test_a_prompt_that_two_chunks_share_is_asked_once(self):
        sessions = {
            ("p01", "recall"): ["The kettle began to whistle."],
            ("p02", "recall"): ["A boat left the pier at noon."],
            ("p03", "recall"): ["A boat left the pier at noon."],
        }
        self.export = os.path.join(self.dir.name, "export-shared")
        alone, shared, same = write_export(self.export, sessions=sessions)
        self.assertEqual(shared, same)
        # The first chunk is asked alone; the two that share a prompt are then in flight at once.
        stub = self.stub(together=Together())
        code, out, err = self.drive("--jobs", "2")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(stub.asked, [alone, shared])
        self.assertEqual(
            out,
            "sessions=3 chunks=3 accepted=3 failed=0 exchanges=3 calls=2 "
            f"model={MODEL}\n",
        )
        self.assertEqual(len(self.records()), 2)

    def test_asking_several_chunks_at_once_records_the_same_exchanges(self):
        first, second, third = self.prompts
        replies = {second: "words, not JSON"}
        self.stub(replies)
        self.assertEqual(self.drive()[0], 0)
        serial = {name: r["result"] for name, r in self.records().items()}
        self.cache = os.path.join(self.dir.name, "cache-parallel")
        stub = self.stub(replies)
        self.assertEqual(self.drive("--jobs", "4")[0], 0)
        self.assertEqual(sorted(stub.asked), sorted([*self.prompts, retry(second, 1)]))
        self.assertEqual(stub.versions, 1)
        parallel = {name: r["result"] for name, r in self.records().items()}
        self.assertEqual(parallel, serial)


class Refusals(Driver):
    def test_a_rerouting_variable_refuses_the_run_before_any_call(self):
        stub = self.stub()
        self.assertEqual(
            client.ROUTING_VARIABLES,
            (
                "ANTHROPIC_AUTH_TOKEN",
                "ANTHROPIC_BASE_URL",
                "CLAUDE_CODE_USE_BEDROCK",
                "CLAUDE_CODE_USE_VERTEX",
            ),
        )
        for variable in client.ROUTING_VARIABLES:
            code, out, err = self.drive(environ={variable: "x", "HOME": "/h"})
            self.assertEqual((code, out), (2, ""))
            self.assertEqual(
                err, f"refused: {variable} is set; calls must use the subscription\n"
            )
        self.assertEqual(stub.starts, 0)
        self.assertFalse(os.path.exists(self.cache))
        # An empty value is not a route, and the API key alone is removed, not refused.
        self.assertEqual(
            self.drive(environ={"ANTHROPIC_BASE_URL": "", "ANTHROPIC_API_KEY": "k"})[0],
            0,
        )

    def test_the_environment_checked_is_the_processs_own_by_default(self):
        stub = self.stub()
        self.patch(os, "environ", {"ANTHROPIC_BASE_URL": "https://elsewhere.invalid"})
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_export.main([self.export, self.cache, "--model", MODEL])
        self.assertEqual(code, 2)
        self.assertIn("ANTHROPIC_BASE_URL is set", err.getvalue())
        self.assertEqual(stub.starts, 0)

    def test_a_reply_from_another_model_stops_the_run_and_is_not_recorded(self):
        for reported in (("another-model",), (MODEL, "another-model"), ()):
            stub = self.stub(reported=reported)
            code, out, err = self.drive()
            self.assertEqual((code, out), (1, ""))
            self.assertEqual(
                err,
                f"failed: the CLI reported models {sorted(reported)}, not {MODEL}\n",
            )
            self.assertEqual(len(stub.asked), 1)
            self.assertEqual(os.listdir(self.cache), [])

    def test_a_client_answering_as_another_model_costs_one_call_whatever_the_jobs(self):
        said = f"failed: the CLI reported models ['another-model'], not {MODEL}\n"
        stub = self.stub(reported=("another-model",), together=Together())
        code, out, err = self.drive("--jobs", "4")
        # One line, which names the model asked for and the model that answered.
        self.assertEqual((code, out, err), (1, "", said))
        self.assertEqual(len(stub.asked), 1)
        self.assertEqual(os.listdir(self.cache), [])
        # Where a run resumes, the first call it makes is likewise made alone.
        first, second, third = self.prompts
        self.stub()
        self.assertEqual(self.drive()[0], 0)
        os.remove(os.path.join(self.cache, self.key(second)))
        os.remove(os.path.join(self.cache, self.key(third)))
        stub = self.stub(reported=("another-model",), together=Together())
        code, out, err = self.drive("--jobs", "4")
        self.assertEqual((code, out, err), (1, "", said))
        self.assertEqual(stub.asked, [second])
        self.assertEqual(os.listdir(self.cache), [self.key(first)])

    def test_models_reported_in_another_form_are_one_line_not_a_traceback(self):
        first = self.prompts[0]
        for reported in ([MODEL], MODEL, 7):
            body = {"result": units_reply(first), "modelUsage": reported}
            body["usage"] = {"input_tokens": 12, "output_tokens": 5}
            answer = argparse.Namespace(stdout=json.dumps(body), returncode=0)
            stub = self.stub(faults={first: [answer]})
            code, out, err = self.drive()
            self.assertEqual((code, out), (1, ""))
            self.assertEqual(
                err, "failed: the CLI did not report its models as an object\n"
            )
            self.assertEqual(len(stub.asked), 1)
            self.assertEqual(os.listdir(self.cache), [])

    def test_the_model_named_must_be_the_exports(self):
        stub = self.stub()
        code, out, err = self.drive(model="synthetic")
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(
            err, f"refused: the export names the model {MODEL}, not synthetic\n"
        )
        self.assertEqual(stub.starts, 0)
        with self.assertRaises(SystemExit) as raised, contextlib.redirect_stderr(
            io.StringIO()
        ):
            run_export.main([self.export, self.cache])
        self.assertEqual(raised.exception.code, 2)

    def test_an_export_that_fails_its_own_hashes_is_refused_before_any_call(self):
        stub = self.stub()
        index_path = os.path.join(self.export, "index.json")
        session_path = os.path.join(self.export, "sessions", "p01_recall.json")
        with open(index_path, encoding="utf-8") as handle:
            index = json.load(handle)
        with open(session_path, encoding="utf-8") as handle:
            session = json.load(handle)

        def refused(path, doc, reason):
            original = pathlib.Path(path).read_text(encoding="utf-8")
            write_json(path, doc)
            code, out, err = self.drive()
            pathlib.Path(path).write_text(original, encoding="utf-8")
            self.assertEqual((code, out, err), (2, "", f"refused: {reason}\n"))

        refused(index_path, dict(index, schema="other/v1"), "not a study export")
        refused(
            index_path,
            dict(index, system=SYSTEM + " Be brief."),
            "the system prompt does not have its recorded hash",
        )
        refused(
            index_path,
            dict(index, model=""),
            "index.json names no model or no system prompt",
        )
        edited = json.loads(json.dumps(session))
        edited["chunks"][1]["prompt"] += " "
        refused(
            session_path,
            edited,
            "sessions/p01_recall.json: a prompt does not have its recorded hash",
        )
        refused(
            session_path,
            dict(session, chunks=session["chunks"][:1]),
            "sessions/p01_recall.json: a prompt does not have its recorded hash",
        )
        refused(
            session_path,
            dict(session, participant="p09"),
            "sessions/p01_recall.json is not the session the index names",
        )
        refused(session_path, [], "sessions/p01_recall.json is malformed")
        os.remove(session_path)
        code, _, err = self.drive()
        self.assertEqual(
            (code, err), (2, "refused: cannot read sessions/p01_recall.json\n")
        )
        self.assertEqual(stub.starts, 0)
        self.assertFalse(os.path.exists(self.cache))

    def test_a_cache_file_that_records_another_exchange_is_not_used(self):
        first = self.prompts[0]
        self.stub()
        self.assertEqual(self.drive()[0], 0)
        path = os.path.join(self.cache, self.key(first))
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
        stub = self.stub()
        for change in ({"promptSha": client.sha("another prompt")}, {"model": "other"}):
            write_json(path, dict(record, **change))
            code, out, err = self.drive()
            self.assertEqual((code, out), (1, ""))
            self.assertEqual(
                err,
                f"failed: the record {self.key(first)} is unusable: "
                "it records another exchange\n",
            )
        pathlib.Path(path).write_text("{", encoding="utf-8")
        code, _, err = self.drive()
        self.assertEqual(
            (code, err), (1, f"failed: the record {self.key(first)} is not JSON\n")
        )
        self.assertEqual(stub.starts, 0)

    def test_a_client_that_cannot_be_started_is_one_line_not_a_traceback(self):
        def absent(cmd, **kwargs):
            raise FileNotFoundError(2, "No such file or directory", "claude")

        self.patch(client.subprocess, "run", absent)
        code, out, err = self.drive()
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith("failed: cannot run the client"), err)
        self.assertEqual(err.count("\n"), 1)


class NothingQuoted(Driver):
    """A client error is told without the client's words: no reply text, no standard error."""

    def fault(self, returncode, **changes):
        body = {
            "type": "result",
            "is_error": False,
            "result": f"The reply says {MARKER}.",
            "errors": [f"An error says {MARKER}."],
            "usage": {"input_tokens": 12, "output_tokens": 5},
            "modelUsage": {MODEL: {}},
        }
        body.update(changes)
        return self.said(json.dumps(body), returncode)

    def said(self, stdout, returncode=0):
        return argparse.Namespace(
            stdout=stdout, stderr=f"The client says {MARKER}.\n", returncode=returncode
        )

    def faults(self):
        """{what the driver may say of it: what the client returned}."""
        size = len(f"The reply says {MARKER}.")
        result = f"a result of {size} characters"
        labelled = self.fault(0, is_error=True, subtype="error_during_execution")
        return {
            f"an unusable reply (exit 1, is_error false, {result})": self.fault(1),
            "an unusable reply (exit 0, is_error true, "
            f"subtype error_during_execution, {result})": labelled,
            # Text where a flag and a label belong is not passed on either.
            f"an unusable reply (exit 0, is_error true, {result})": self.fault(
                0, is_error=MARKER, subtype=f"{MARKER} as a label"
            ),
            "an unusable reply (exit 2, is_error false, no result text)": self.fault(
                2, result=[MARKER]
            ),
            "non-json stdout (exit 0)": self.said(f"Plain words: {MARKER}."),
            "stdout is not a JSON object (exit 0)": self.said(json.dumps([MARKER])),
        }

    def test_an_error_that_ends_the_run_is_one_line_holding_none_of_the_clients_words(
        self,
    ):
        first = self.prompts[0]
        receipt = os.path.join(self.dir.name, "receipt.json")
        for said, fault in self.faults().items():
            stub = self.stub(faults={first: [fault] * 3})
            code, out, err = self.drive("--receipt", receipt)
            self.assertEqual((code, out), (1, ""))
            self.assertEqual(err, f"failed: a call failed 3 times: {said}\n")
            self.assertNotIn(MARKER, err)
            self.assertEqual(stub.asked, [first] * 3)
            self.assertFalse(os.path.exists(receipt))
            self.assertEqual(os.listdir(self.cache), [])

    def test_an_error_that_passes_leaves_no_word_of_it_in_the_output_or_the_receipt(
        self,
    ):
        first, second, third = self.prompts
        for n, fault in enumerate(self.faults().values()):
            self.cache = os.path.join(self.dir.name, f"cache-{n}")
            stub = self.stub(faults={first: [fault]})
            code, out, err, receipt = self.receipt()
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(stub.asked, [first, first, second, third])
            self.assertIn("accepted=3 failed=0 exchanges=3 calls=3", out)
            written = pathlib.Path(self.dir.name, "receipt.json").read_text("utf-8")
            kept = "".join(json.dumps(r) for r in self.records().values())
            for text in (out, err, written, json.dumps(receipt), kept):
                self.assertNotIn(MARKER, text)

    def test_output_that_cannot_be_decoded_is_named_by_its_kind_only(self):
        def undecodable(cmd, **kwargs):
            if cmd == ["claude", "--version"]:
                return argparse.Namespace(stdout="stub 1.0\n", returncode=0)
            raw = MARKER.encode("utf-8")
            raise UnicodeDecodeError("utf-8", raw, 0, 1, f"it says {MARKER}")

        self.patch(client.subprocess, "run", undecodable)
        code, out, err = self.drive()
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(
            err, "failed: cannot read what the client printed (UnicodeDecodeError)\n"
        )


class CommandLine(unittest.TestCase):
    """The script as typed, against a stand-in `claude` executable on the PATH."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        root = self.dir.name
        self.export, self.cache = (
            os.path.join(root, "export"),
            os.path.join(root, "cache"),
        )
        self.log = os.path.join(root, "starts.jsonl")
        first, second, third = self.prompts = write_export(self.export)
        self.replies = {p: units_reply(p) for p in (first, third)}
        self.replies[second] = "I would rather describe it in words."
        self.replies[retry(second, 1)] = units_reply(second)
        plan = {
            "model": MODEL,
            "log": self.log,
            "replies": {client.sha(p): reply for p, reply in self.replies.items()},
        }
        write_json(os.path.join(root, "plan.json"), plan)
        stub = os.path.join(root, "bin", "claude")
        os.makedirs(os.path.dirname(stub))
        pathlib.Path(stub).write_text(STUB_CLIENT, encoding="utf-8")
        os.chmod(stub, 0o755)
        self.env = {
            k: v for k, v in os.environ.items() if k not in client.ROUTING_VARIABLES
        }
        self.env["PATH"] = os.path.dirname(stub) + os.pathsep + self.env.get("PATH", "")
        self.env["STUB_CLAUDE_PLAN"] = os.path.join(root, "plan.json")
        self.env["ANTHROPIC_API_KEY"] = "k"

    def command(self, *extra, env=None):
        argv = [sys.executable, str(HERE / "run_export.py"), self.export, self.cache]
        return subprocess.run(
            argv + ["--model", MODEL, *extra],
            env=self.env if env is None else env,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def starts(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle]

    def test_it_records_through_the_client_and_a_second_run_starts_none(self):
        done = self.command()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(
            done.stdout,
            f"sessions=2 chunks=3 accepted=3 failed=0 exchanges=4 calls=4 model={MODEL}\n",
        )
        starts = self.starts()
        asked = [s for s in starts if "promptSha" in s]
        self.assertEqual(len(starts) - len(asked), 1)
        self.assertFalse(any(item["apiKey"] for item in starts))
        self.assertEqual(
            sorted(s["promptSha"] for s in asked),
            sorted(client.sha(p) for p in self.replies),
        )
        for start in asked:
            self.assertEqual(start["model"], MODEL)
            self.assertEqual(start["systemSha"], client.sha(SYSTEM))
            self.assertFalse(start["apiKey"])
            self.assertEqual(start["filesInWorkingDirectory"], 0)
        names = sorted(os.listdir(self.cache))
        self.assertEqual(
            names,
            sorted(client.cache_key(MODEL, SYSTEM, p) + ".json" for p in self.replies),
        )
        for prompt, reply in self.replies.items():
            path = os.path.join(
                self.cache, client.cache_key(MODEL, SYSTEM, prompt) + ".json"
            )
            with open(path, encoding="utf-8") as handle:
                record = json.load(handle)
            self.assertEqual(
                (record["model"], record["promptSha"], record["result"]),
                (MODEL, client.sha(prompt), reply),
            )
            self.assertEqual(record["cliVersion"], "stub-claude 0.0")
            self.assertIsNone(run_export.import_refusal(record))
        again = self.command()
        self.assertEqual((again.returncode, again.stderr), (0, ""))
        self.assertEqual(
            again.stdout,
            f"sessions=2 chunks=3 accepted=3 failed=0 exchanges=4 calls=0 model={MODEL}\n",
        )
        self.assertEqual(self.starts(), starts)
        self.assertEqual(sorted(os.listdir(self.cache)), names)

    def test_a_rerouting_variable_refuses_the_command(self):
        done = self.command(
            env=dict(self.env, ANTHROPIC_BASE_URL="https://elsewhere.invalid")
        )
        self.assertEqual(done.returncode, 2)
        self.assertEqual(
            done.stderr,
            "refused: ANTHROPIC_BASE_URL is set; calls must use the subscription\n",
        )
        self.assertEqual(self.starts(), [])
        self.assertFalse(os.path.exists(self.cache))

    def test_a_reply_from_another_model_fails_the_command_and_records_nothing(self):
        plan_path = self.env["STUB_CLAUDE_PLAN"]
        with open(plan_path, encoding="utf-8") as handle:
            plan = json.load(handle)
        write_json(plan_path, dict(plan, model="another-model"))
        done = self.command("--jobs", "1")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertEqual(
            done.stderr,
            f"failed: the CLI reported models ['another-model'], not {MODEL}\n",
        )
        self.assertEqual(os.listdir(self.cache), [])

    def test_help_names_the_arguments(self):
        done = self.command("--help")
        self.assertEqual(done.returncode, 0)
        self.assertIn("EXPORT CACHE", done.stdout)
        self.assertIn("--model MODEL", done.stdout)
        self.assertEqual(self.starts(), [])


if __name__ == "__main__":
    unittest.main()
