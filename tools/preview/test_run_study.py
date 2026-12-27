"""Tests for run_study.py on the committed synthetic pack, with sbt and the client stubbed.

Run from the repository root: python3 -m unittest discover -s tools/preview -p 'test_*.py'

No sbt is run, no model is called and no network is used. Every test runs the script itself,
as typed, in a miniature checkout: a temporary directory that holds the script and the tools it
imports at their places in the repository. So a test decides what the checkout looks like
(a linked worktree, a clone, an export with no git metadata), wherever the tests themselves
are run from. `STUB_SBT` stands in for sbt and `STUB_CLIENT` for the `claude` executable; the
search path the script is given holds the stubs and the system's own directories, and nowhere
a real client is installed.

The pack is the committed synthetic export and cache under
`pipeline/src/test/resources/agentmapping/run-export` (its `ADMISSION.txt` covers the text): one
session, three units in two chunks, the second chunk asked twice. No other text is added: the
markers planted in `marked_pack` are invented identifiers. What the stubbed sbt writes as a
bundle is `stand_in_bundle`: enough of one for the Python reader, not the library's output.
The real commands are run on the same pack by `RunExportCacheSuite` (pipeline).
"""

import copy
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "tools/agentmapping"))

import bundle_table  # noqa: E402
import run_export  # noqa: E402
import study_bundle  # noqa: E402
import subscription_cli as client  # noqa: E402

FIXTURE = REPO / "pipeline/src/test/resources/agentmapping/run-export"
TOOLS = (
    "run_export",
    "subscription_cli",
    "messages_api",
    "detail_account",
    "bundle_table",
    "study_bundle",
    "compare_bundles",
)
MODEL = "synthetic-model"
SESSION = "synthetic_trial"
BUNDLE = f"{SESSION}.bundle.json"
MAIN = "storymodel4s.pipeline.agentmapping."
# The scene each unit is answered with in the committed cache: unit 3 from its retried reply.
ANSWERS = {1: 10, 2: 30, 3: 30}
# How many tries the committed cache holds for each chunk.
TRIES = (1, 2)
# Invented identifiers, planted where study text is, and in what the stubs print. None may
# reach what the command prints or its receipt.
MARKED = "Lantern-"
PROMPT_MARKER, REPLY_MARKER, UNIT_MARKER = (
    MARKED + "Prompt-5c1e",
    MARKED + "Reply-9d07",
    MARKED + "Unit-3b62",
)
SBT_MARKER, CLIENT_MARKER = MARKED + "Sbt-e4a8", MARKED + "Client-71f0"

STUB_CLIENT = r'''
"""A stand-in for the `claude` executable, for tests. It calls no model.

It answers from the plan that STUB_CLAUDE_PLAN names: {"model": the model to report,
"replies": {SHA-256 of a prompt: the reply text}, "log": a file given one line per start,
"noise": a line for its standard error}. A prompt the plan does not hold is an error.
"""
import hashlib
import json
import os
import sys

with open(os.environ["STUB_CLAUDE_PLAN"], encoding="utf-8") as handle:
    plan = json.load(handle)


def log(entry):
    with open(plan["log"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


if sys.argv[1:] == ["--version"]:
    log({"version": True})
    print("stub-claude 0.0")
    sys.exit(0)
prompt = sys.stdin.buffer.read().decode("utf-8")
asked = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
log({"promptSha": asked})
print(plan["noise"], file=sys.stderr)
if asked not in plan["replies"]:
    sys.exit(3)
usage = {"input_tokens": 1, "output_tokens": 1}
body = {"type": "result", "is_error": False, "result": plan["replies"][asked]}
print(json.dumps(dict(body, usage=usage, modelUsage={plan["model"]: {}})))
'''

STUB_SBT = r'''
"""A stand-in for sbt, for tests. It compiles nothing and runs nothing of the library.

It follows the plan that STUB_SBT_PLAN names: {"log": a file given one line per start,
"say": a line printed first on both streams, "bundles": {file name: text} to write as the
bundle command's output}, and any of: "fail" ("import" or "bundle": that command ends the
session with status 1, as a refusal does), "exit" (the status to end with after both
commands), "skipRecordings" (the import writes nothing), "plantTable" (a file is left where
the table goes), "makeOut" (OUT is made while the session runs), "byRecordings" ({digest of
the imported recordings, as `recordings_digest` makes it: {file name: text}}, the bundles
written in place of "bundles" when the recordings have that digest, so that a bundle depends
on the replies as the real command's does).
"""
import hashlib
import json
import os
import shutil
import sys


def words(command):
    """A command's words as sbt's parser splits them (`spaceDelimited` over `StringBasic`).

    At spaces, except that a double-quoted string is one word, in which a backslash makes
    the next character literal: the only escapes the command under test writes are of a
    backslash and of a quote.
    """
    found, i = [], 0
    while i < len(command):
        if command[i] == " ":
            i += 1
            continue
        word = ""
        if command[i] == '"':
            i += 1
            while command[i] != '"':
                if command[i] == "\\":
                    i += 1
                word += command[i]
                i += 1
            i += 1
        else:
            while i < len(command) and command[i] != " ":
                word += command[i]
                i += 1
        found.append(word)
    return found


with open(os.environ["STUB_SBT_PLAN"], encoding="utf-8") as handle:
    plan = json.load(handle)


def log(entry):
    with open(plan["log"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry) + "\n")


if plan.get("refuseKey") and "ANTHROPIC_API_KEY" in os.environ:
    sys.exit(2)

given = sys.argv[1:]
commands = [words(a) for a in given if not a.startswith("-")]
options = [a for a in given if a.startswith("-")]
log(
    {
        "options": options,
        "commands": commands,
        "cwd": os.getcwd(),
        "input": sys.stdin.read(),
    }
)
print(plan["say"])
print(plan["say"], file=sys.stderr)
for task, main, *arguments in commands:
    name = main.rsplit(".", 1)[-1]
    if plan.get("fail") == {"agentHarnessImport": "import"}.get(name, "bundle"):
        print("[error] refused: " + plan["say"], file=sys.stderr)
        sys.exit(1)
    if name == "agentHarnessImport":
        cache, recordings = arguments
        names = [n for n in os.listdir(cache) if n.endswith(".json")]
        log({"imported": len(names)})
        if not plan.get("skipRecordings"):
            shutil.copytree(cache, recordings)
    elif name == "agentStudyBundle":
        source, parts, export, recordings, provider, output = arguments
        usable = os.path.isfile(source) and os.path.isfile(parts)
        if not (usable and os.path.isdir(export)) or os.path.exists(output):
            print("[error] refused: an input is missing, or the output exists")
            sys.exit(1)
        os.makedirs(output)
        digest = hashlib.sha256()
        imported = os.listdir(recordings) if os.path.isdir(recordings) else []
        for file in sorted(imported):
            with open(os.path.join(recordings, file), "rb") as handle:
                digest.update(file.encode() + b"\0" + handle.read() + b"\0")
        bundles = plan.get("byRecordings", {}).get(digest.hexdigest(), plan["bundles"])
        for file, text in bundles.items():
            with open(os.path.join(output, file), "w", encoding="utf-8") as handle:
                handle.write(text)
        stage = os.path.dirname(output)
        if plan.get("plantTable"):
            with open(os.path.join(stage, "units.tsv"), "w") as handle:
                handle.write("planted\n")
        if plan.get("makeOut"):
            os.mkdir(stage[: -len(".partial")])
    else:
        sys.exit(1)
sys.exit(plan.get("exit", 0))
'''


def recordings_digest(cache):
    """The digest the stubbed sbt gives the recordings it imports from `cache`."""
    digest = hashlib.sha256()
    for path in sorted(pathlib.Path(cache).iterdir()):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_json(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def write_json(path, doc):
    pathlib.Path(path).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")


def asked(index, prompt, attempt):
    """What try `attempt` of a prompt sends: the prompt, and from the second try the suffix."""
    if attempt == 0:
        return prompt
    return prompt + index["retrySuffix"].replace("{attempt}", str(attempt))


def record_name(index, prompt, attempt):
    return (
        client.cache_key(MODEL, index["system"], asked(index, prompt, attempt))
        + ".json"
    )


def stand_in_bundle(export, answers=None, condition=None):
    """Enough of a bundle for the Python reader to take, for the export's one session.

    It stands in for what `agentStudyBundle` writes. `answers` gives each unit's scene, or
    None for a unit whose chunk no reply parsed. The source dictionary is the one the
    export's prompts show, and the unit texts are the export's. The records hold only what
    `study_bundle.check` reads; they are not the library's records.
    """
    answers = ANSWERS if answers is None else answers
    index = read_json(export / "index.json")
    (entry,) = index["sessions"]
    session = read_json(export / entry["file"])
    source = json.loads(session["chunks"][0]["prompt"].split("\n")[1])
    targets = {scene["scene"]: scene["target"] for scene in source["scenes"]}
    texts = [unit["text"] for unit in session["units"]]
    canonical = "\n".join(texts)
    spans, at = [], 0
    for text in texts:
        length = len(text.encode("utf-16-le")) // 2
        spans.append((at, at + length))
        at += length + 1
    ids = [f"stand-in:u{number}" for number in range(len(texts))]
    raw_sha, canonical_sha = sha("raw:" + canonical), sha(canonical)
    provenance = {
        "participant": entry["participant"],
        "session": entry["session"],
        "condition": condition or index["condition"],
        "model": index["model"],
        "provider": run_export.PROVIDER,
        "protocol": index["replyProtocol"],
        "systemSha256": index["systemSha256"],
        "manifestSha256": index["manifestSha256"],
        "segmentation": {
            "kind": "segmenter",
            "recipe": "recall-segmenter/v1",
            "artifactSha256": raw_sha,
        },
        "modelCalls": 0,
    }
    rows, outcomes = [], []
    for unit, unit_id in zip(session["units"], ids):
        scene = answers[unit["u"]]
        if scene is None:
            answer = {
                "stated": {"status": "failed", "reason": "unparsable-chunk"},
                "judgement": {"kind": "unparsable-chunk"},
            }
            outcomes.append(
                {"unit": unit_id, "processing_status": {"status": "failed"}}
            )
        else:
            answer = {
                "stated": {"status": "answered", "kind": "scene", "scene": scene},
                "judgement": {"kind": "scene", "scene": scene},
            }
            chosen = {"status": "present", "value": targets[scene]}
            decision = {
                "support": {"status": "categorical"},
                "decoded_target_id": chosen,
            }
            outcomes.append(
                {
                    "unit": unit_id,
                    "processing_status": {"status": "complete"},
                    "decision": {"value": decision},
                }
            )
        rows.append(
            {
                "u": unit["u"],
                "unit": unit_id,
                "row": unit["row"],
                "processing": "unparsable-chunk" if scene is None else "answered",
                "narrative": answer,
                "referent": copy.deepcopy(answer),
                "extras": {},
            }
        )
    interpretations = {}
    for field in study_bundle.FIELDS:
        policy = f'agent-localization:{provenance["condition"]}:{provenance["protocol"]}:{field}'
        made_from = {
            "policy": policy,
            "provider": {"model": index["model"], "provider": run_export.PROVIDER},
            "config": index["systemSha256"],
            "inputs": [
                raw_sha,
                source["artifact"],
                study_bundle.answers_digest(rows, field),
            ],
        }
        record = {
            "policies": {"decision_policy_id": {"id": policy}},
            "stage_assumption_receipts": [
                {"stage": "Decision", "provenance": {"asserted": {"value": made_from}}}
            ],
            "inventory": {
                "transcript_checksum": canonical_sha,
                "word_id_policy": {"input_artifact": raw_sha},
                "units": [
                    {"id": unit_id, "spans": [{"start": lo, "end_exclusive": hi}]}
                    for unit_id, (lo, hi) in zip(ids, spans)
                ],
            },
            "outcomes": outcomes,
        }
        interpretations[field] = {"policy": policy, "record": record}
    bundle = {
        "schema": study_bundle.SCHEMA,
        "provenance": provenance,
        "interpretations": interpretations,
        "units": rows,
        "source": source,
        "recall": {
            "recipe": "recall-segmenter/v1",
            "rawSha256": raw_sha,
            "canonicalSha256": canonical_sha,
            "canonicalization": "story-source/v1",
            "offsetUnit": "utf-16-code-units",
            "canonicalText": canonical,
            "units": [
                {
                    "u": unit["u"],
                    "unit": unit_id,
                    "text": unit["text"],
                    "spans": [{"start": lo, "endExclusive": hi}],
                }
                for unit, unit_id, (lo, hi) in zip(session["units"], ids, spans)
            ],
        },
    }
    return json.dumps(study_bundle.check(bundle)) + "\n"


def marked_pack(pack):
    """Plant a marker in every prompt, every reply and every unit's text of the pack.

    The index's prompt hashes and the cache's keys are made again for the new prompts, so the
    pack is still one the command takes. The transcript descriptor is left as it was: only the
    Scala reader checks it, and no test runs that.
    """
    export, cache = pack / "export", pack / "cache"
    index = read_json(export / "index.json")
    (entry,) = index["sessions"]
    session = read_json(export / entry["file"])
    for unit in session["units"]:
        unit["text"] += " " + UNIT_MARKER
    for chunk, tries in zip(session["chunks"], TRIES):
        old = chunk["prompt"]
        chunk["prompt"] = old + "\n" + PROMPT_MARKER
        for attempt in range(tries):
            record = read_json(cache / record_name(index, old, attempt))
            os.remove(cache / record_name(index, old, attempt))
            record["promptSha"] = sha(asked(index, chunk["prompt"], attempt))
            record["result"] = REPLY_MARKER + "\n" + record["result"]
            write_json(cache / record_name(index, chunk["prompt"], attempt), record)
    entry["promptSha256"] = [sha(chunk["prompt"]) for chunk in session["chunks"]]
    write_json(export / entry["file"], session)
    write_json(export / "index.json", index)


def executable(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\n{text}", encoding="utf-8")
    path.chmod(0o755)
    return path


def git(directory, *arguments):
    """Run git in a test's own repository, with nobody's configuration and no hooks."""
    quiet = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    settings = ["user.name=test", "user.email=test@example.invalid"]
    settings += ["core.hooksPath=" + os.devnull, "commit.gpgsign=false"]
    command = ["git", "-C", str(directory)]
    for setting in settings:
        command += ["-c", setting]
    done = subprocess.run(
        command + list(arguments), env=quiet, capture_output=True, text=True
    )
    if done.returncode:
        raise AssertionError(f"git {arguments[0]} failed: {done.stderr}")
    return done.stdout.strip()


class Workspace:
    """A temporary directory holding a miniature checkout, the stubs, a pack and no OUT yet.

    The directory's name holds a space, so every path the command handles holds one.
    """

    def __init__(self):
        self.temp = tempfile.TemporaryDirectory(prefix="run study ")
        self.root = pathlib.Path(self.temp.name)
        self.checkout = self.root / "checkout"
        self.script = self.copy_tool("tools/preview/run_study.py")
        self.copy_tool("tools/preview/installed_runtime.py")
        for name in TOOLS:
            self.copy_tool(f"tools/agentmapping/{name}.py")
        (self.checkout / "build.sbt").write_text("")
        self.bin = self.root / "bin"
        executable(self.bin / "claude", STUB_CLIENT)
        self.sbt = executable(self.root / "stub-sbt", STUB_SBT)
        self.pack, self.out = self.root / "pack", self.root / "out"
        self.partial = self.root / "out.partial"
        self.tmp = self.root / "tmp"
        shutil.copytree(FIXTURE / "export", self.pack / "export")
        shutil.copytree(FIXTURE / "cache", self.pack / "cache")
        self.export, self.cache = self.pack / "export", self.pack / "cache"
        self.sbt_log, self.client_log = (
            self.root / "sbt-starts.jsonl",
            self.root / "client-starts.jsonl",
        )
        self.sbt_plan = {"log": str(self.sbt_log), "say": SBT_MARKER}
        self.sbt_plan["bundles"] = {BUNDLE: stand_in_bundle(self.export)}
        self.client_plan = {"model": MODEL, "replies": {}, "noise": CLIENT_MARKER}
        self.client_plan["log"] = str(self.client_log)
        self.variables = {}

    def close(self):
        self.temp.cleanup()

    def copy_tool(self, name):
        target = self.checkout / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / name, target)
        return target

    def break_tool(self, name, replacement):
        """Put a defect in the checkout's copy of a tool: a later definition replaces one."""
        with open(self.checkout / "tools/agentmapping" / name, "a") as handle:
            handle.write("\n\n" + replacement)

    def index(self):
        return read_json(self.export / "index.json")

    def chunks(self):
        (entry,) = self.index()["sessions"]
        return read_json(self.export / entry["file"])["chunks"]

    def record(self, chunk, attempt):
        """The cache file of one try of one chunk."""
        prompt = self.chunks()[chunk]["prompt"]
        return self.cache / record_name(self.index(), prompt, attempt)

    def take_retry(self):
        """Take the second chunk's retry out of the cache: (what it answers, its reply)."""
        missing = self.record(1, 1)
        reply = read_json(missing)["result"]
        os.remove(missing)
        return asked(self.index(), self.chunks()[1]["prompt"], 1), reply

    def answer_as(self, model):
        """Take the retry out, and have the client answer for it as `model`."""
        sent, reply = self.take_retry()
        self.client_plan.update(model=model, replies={sha(sent): reply})

    def edit(self, name, change):
        """Change one JSON file of the export in place."""
        doc = read_json(self.export / name)
        change(doc)
        write_json(self.export / name, doc)

    def run(self, *extra, sbt=True, out=None, cwd=None, verify=None):
        """Run the script as typed, from `cwd`; the stubbed sbt is named unless `sbt` is False.

        With `verify`, the command checks the saved run there in place of making OUT, and its
        temporary directory is made under `self.tmp`.
        """
        write_json(self.root / "sbt-plan.json", self.sbt_plan)
        write_json(self.root / "client-plan.json", self.client_plan)
        env = {k: v for k, v in os.environ.items() if k not in client.ROUTING_VARIABLES}
        # The stubs, then the system's own directories: nowhere a real client is installed.
        env["PATH"] = os.pathsep.join([str(self.bin), "/usr/bin", "/bin"])
        env["STUB_SBT_PLAN"] = str(self.root / "sbt-plan.json")
        env["STUB_CLAUDE_PLAN"] = str(self.root / "client-plan.json")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env.update(self.variables)
        argv = [sys.executable, str(self.script), str(self.pack), str(out or self.out)]
        if verify is not None:
            self.tmp.mkdir(exist_ok=True)
            env["TMPDIR"] = str(self.tmp)
            argv = [
                sys.executable,
                str(self.script),
                str(self.pack),
                "--verify",
                str(verify),
            ]
        argv += ["--sbt", str(self.sbt)] if sbt else []
        # Something is typed at the command, so a stub that is handed its input would read it.
        return subprocess.run(
            argv + list(extra),
            env=env,
            input="typed at the command\n",
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=300,
        )

    def lines(self, path):
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines()]

    def sbt_starts(self):
        return [entry for entry in self.lines(self.sbt_log) if "commands" in entry]

    def client_starts(self):
        return self.lines(self.client_log)

    def receipt(self):
        return read_json(self.out / "receipt.json")

    def table(self):
        return bundle_table.read_table(self.out / "units.tsv")

    def cache_bytes(self):
        return {path.name: path.read_bytes() for path in sorted(self.cache.iterdir())}


class Case(unittest.TestCase):
    """One workspace for each test."""

    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.close)

    def assertRefused(self, done, why, first=""):
        """Exit 2 with one line saying why; nothing written and neither stub started.

        `first` is what the driver said before it, when the refusal is the driver's.
        """
        ws = self.ws
        found = (
            done.returncode,
            done.stderr,
            ws.out.exists() or ws.partial.exists(),
            len(ws.sbt_starts()) + len(ws.client_starts()),
        )
        self.assertEqual(found, (2, f"{first}refused: {why}\n", False, 0))

    def assertFailed(self, done, why, partial, first=""):
        """Exit 3 with one line saying why; OUT absent, and the partial directory as said.

        `first` is what the driver said before it, when the failure is the driver's.
        """
        ws = self.ws
        left = f"; OUT was not written, and what was built is in {ws.partial}"
        expected = f"{first}failed: {why}{left if partial else ''}\n"
        found = (done.returncode, done.stderr, ws.out.exists(), ws.partial.is_dir())
        self.assertEqual(found, (3, expected, False, partial))


class Scenario(unittest.TestCase):
    """One run shared by a class's tests, each of which asserts one thing about it."""

    arguments = ()

    @classmethod
    def prepare(cls, ws):
        pass

    @classmethod
    def setUpClass(cls):
        cls.ws = Workspace()
        cls.addClassCleanup(cls.ws.close)
        cls.prepare(cls.ws)
        cls.before = cls.ws.cache_bytes()
        cls.done = cls.ws.run(*cls.arguments)


class MessagesReplay(Case):
    provider = "anthropic-messages-v1"

    def setUp(self):
        super().setUp()
        # A missing exchange in these subprocess tests must never see a real credential.
        self.ws.variables["ANTHROPIC_API_KEY"] = ""
        self.ws.variables["ANTHROPIC_BASE_URL"] = "https://invalid.invalid"

    def api_pack(self):
        for path in list(self.ws.cache.glob("*.json")):
            rec = read_json(path)
            path.unlink()
            rec.pop("cliVersion", None)
            rec.update(provider=self.provider, apiVersion="2026-10-21", maxTokens=8192,
                       responseText=rec.pop("result"), stopReason="end_turn", modelUsage=[MODEL])
            name = run_export.messages_api.key_from_hashes(MODEL, rec["systemSha"], rec["promptSha"])
            write_json(self.ws.cache / (name + ".json"), rec)
        write_json(self.ws.pack / "pack-receipt.json", {"provider": self.provider})

    def test_api_replay_binds_provider_and_verifies_without_credentials(self):
        self.api_pack()
        result = self.ws.run("--offline", "--provider", self.provider)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        receipt = self.ws.receipt()
        self.assertEqual((receipt["provider"], receipt["modelCalls"]), (self.provider, 0))
        self.assertEqual(self.ws.run(verify=self.ws.out).returncode, 0)
        self.assertEqual(self.ws.client_starts(), [])
        self.assertEqual([item["commands"][-1][-2] for item in self.ws.sbt_starts()],
                         [self.provider, self.provider])

    def test_missing_api_record_does_not_switch_to_subscription(self):
        self.api_pack()
        for p in self.ws.cache.glob("*.json"):
            p.unlink()
        self.assertRefused(self.ws.run(),
            "select the provider named in pack-receipt.json with --provider")

    def test_api_selection_refuses_subscription_cache(self):
        done = self.ws.run("--provider", self.provider)
        self.assertEqual(done.returncode, 2)
        self.assertIn("recorded provider", done.stderr)
        self.assertEqual((self.ws.client_starts(), self.ws.sbt_starts()), ([], []))

    def test_api_record_under_wrong_name_cannot_shadow_an_exchange(self):
        self.api_pack()
        path = next(self.ws.cache.glob("*.json"))
        shutil.copyfile(path, self.ws.cache / "extra.json")
        done = self.ws.run("--provider", self.provider)
        self.assertEqual(done.returncode, 2)
        self.assertIn("file name differs", done.stderr)
        self.assertEqual((self.ws.client_starts(), self.ws.sbt_starts()), ([], []))

    def test_offline_sbt_child_has_no_api_key(self):
        self.ws.variables["ANTHROPIC_API_KEY"] = "invented-key"
        self.ws.sbt_plan["refuseKey"] = True
        self.assertEqual(self.ws.run("--offline").returncode, 0)
        self.assertEqual(len(self.ws.sbt_starts()), 1)


class OfflineWithEveryReplyRecorded(Scenario):
    arguments = ("--offline",)

    def test_it_exits_0_and_says_nothing_on_standard_error(self):
        self.assertEqual((self.done.returncode, self.done.stderr), (0, ""))

    def test_the_client_is_never_started(self):
        self.assertEqual(self.ws.client_starts(), [])

    def test_sbt_is_started_once(self):
        self.assertEqual(len(self.ws.sbt_starts()), 1)

    def test_the_one_sbt_start_imports_the_cache_and_then_builds_the_bundles(self):
        ws = self.ws
        recordings = str(ws.partial / "work/recordings")
        run = ["pipeline/runMain"]
        expected = [
            run + [MAIN + "agentHarnessImport", str(ws.cache), recordings],
            run
            + [MAIN + "agentStudyBundle"]
            + [str(ws.export / "source.csv"), str(ws.export / "parts.json")]
            + [str(ws.export), recordings, "claude-code-cli"]
            + [str(ws.partial / "bundles")],
        ]
        self.assertEqual(ws.sbt_starts()[0]["commands"], expected)

    def test_every_path_given_to_sbt_holds_a_space_and_is_still_one_argument(self):
        (start,) = self.ws.sbt_starts()
        paths = [word for command in start["commands"] for word in command[2:]]
        paths.remove("claude-code-cli")
        self.assertEqual([" " in path for path in paths], [True] * 7)

    def test_sbt_is_run_in_batch_mode(self):
        self.assertEqual(self.ws.sbt_starts()[0]["options"], ["-batch"])

    def test_sbt_is_run_from_the_repository_root(self):
        started = self.ws.sbt_starts()[0]["cwd"]
        self.assertEqual(started, os.path.realpath(self.ws.checkout))

    def test_sbt_is_given_no_input_to_wait_on_not_even_what_is_typed_at_the_command(
        self,
    ):
        self.assertEqual(self.ws.sbt_starts()[0]["input"], "")

    def test_what_sbt_prints_goes_to_the_log_in_out(self):
        log = (self.ws.out / "sbt.log").read_text()
        self.assertEqual(log, f"{SBT_MARKER}\n{SBT_MARKER}\n")

    def test_it_prints_the_counts_where_the_log_is_and_what_it_made_and_no_more(self):
        said = re.sub(r"after [0-9.]+ s", "after N s", self.done.stdout)
        expected = [
            f"pack: sessions=1 prompts=2 recorded=2 missing=0 model={MODEL}",
            "sbt: importing the cache and building bundles, sessions=1",
            f"sbt: log {self.ws.partial / 'sbt.log'}",
            "sbt: exit 0 after N s",
            "table: rows=3 unresolved=0",
            f"done: bundles=1 rows=3 calls=0 offline=yes out={self.ws.out}",
        ]
        self.assertEqual(said.splitlines(), expected)

    def test_it_prints_how_long_sbt_took(self):
        took = [line for line in self.done.stdout.splitlines() if "after" in line]
        self.assertRegex(took[0], r"^sbt: exit 0 after [0-9]+\.[0-9] s$")

    def test_the_driver_is_not_run(self):
        self.assertNotIn("driver:", self.done.stdout)

    def test_out_holds_the_bundles_the_table_the_log_and_the_receipt_only(self):
        found = sorted(
            str(path.relative_to(self.ws.out)) for path in self.ws.out.rglob("*")
        )
        expected = ["bundles", f"bundles/{BUNDLE}", "receipt.json", "sbt.log"]
        self.assertEqual(found, expected + ["units.tsv"])

    def test_no_partial_directory_is_left(self):
        self.assertFalse(self.ws.partial.exists())

    def test_the_pack_is_left_as_it_was(self):
        self.assertEqual(self.ws.cache_bytes(), self.before)

    def test_the_table_has_one_row_for_each_unit(self):
        self.assertEqual([row["u"] for row in self.ws.table()], [1, 2, 3])

    def test_the_receipt_names_its_schema_and_version(self):
        self.assertEqual(
            self.ws.receipt()["schema"], "storymodel4s.preview.run-study-receipt/v1"
        )

    def test_the_receipt_says_the_run_was_offline(self):
        self.assertIs(self.ws.receipt()["offline"], True)

    def test_the_receipt_says_no_model_call_was_made(self):
        self.assertEqual(self.ws.receipt()["modelCalls"], 0)

    def test_the_receipt_names_the_model_and_the_provider(self):
        receipt = self.ws.receipt()
        self.assertEqual(
            (receipt["model"], receipt["provider"]), (MODEL, "claude-code-cli")
        )

    def test_the_receipt_identifies_the_export_by_its_indexs_checksum(self):
        raw = (FIXTURE / "export/index.json").read_bytes()
        self.assertEqual(
            self.ws.receipt()["export"]["indexSha256"], hashlib.sha256(raw).hexdigest()
        )

    def test_the_receipt_gives_the_checksums_of_the_source_and_the_parts(self):
        export, index = self.ws.receipt()["export"], self.ws.index()
        self.assertEqual(
            (export["sourceSha256"], export["partsSha256"]),
            (index["sourceSha256"], index["partsSha256"]),
        )

    def test_the_receipt_counts_the_prompts_and_those_recorded_before_the_run(self):
        receipt = self.ws.receipt()
        counts = [
            receipt[key] for key in ("prompts", "recordedBefore", "missingBefore")
        ]
        self.assertEqual(counts, [2, 2, 0])

    def test_the_receipt_counts_the_exchanges_the_replay_reads(self):
        self.assertEqual(self.ws.receipt()["exchanges"], 3)

    def test_the_receipt_names_the_retried_chunk(self):
        receipt = self.ws.receipt()
        retried = [{"chunk": 1, "lo": 3, "hi": 3, "attempts": 2}]
        self.assertEqual(
            (receipt["retriedChunks"], receipt["sessions"][0]["retried"]), (1, retried)
        )

    def test_the_receipt_reports_no_failed_chunk(self):
        receipt = self.ws.receipt()
        self.assertEqual(
            (receipt["failedChunks"], receipt["sessions"][0]["failed"]), (0, [])
        )

    def test_the_receipt_names_each_session(self):
        named = [
            (s["participant"], s["session"]) for s in self.ws.receipt()["sessions"]
        ]
        self.assertEqual(named, [("synthetic", "trial")])

    def test_the_receipt_gives_each_bundles_file_name_and_checksum(self):
        raw = (self.ws.out / "bundles" / BUNDLE).read_bytes()
        expected = {
            "file": f"bundles/{BUNDLE}",
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
        self.assertEqual(self.ws.receipt()["sessions"][0]["bundle"], expected)

    def test_the_receipt_counts_the_tables_rows_and_gives_its_checksum(self):
        raw = (self.ws.out / "units.tsv").read_bytes()
        expected = {
            "file": "units.tsv",
            "sha256": hashlib.sha256(raw).hexdigest(),
            "rows": 3,
            "unresolvedRows": 0,
            "problems": {},
        }
        self.assertEqual(self.ws.receipt()["table"], expected)

    def test_the_receipt_holds_these_fields_and_no_time(self):
        expected = "schema offline model provider export prompts recordedBefore"
        expected += " missingBefore modelCalls exchanges retriedChunks failedChunks"
        expected += " sessions table repository"
        self.assertEqual(list(self.ws.receipt()), expected.split())


class OfflineWithARetryNotRecorded(Scenario):
    """The second chunk's first reply is recorded and does not parse; its retry is missing."""

    arguments = ("--offline",)

    @classmethod
    def prepare(cls, ws):
        os.remove(ws.record(1, 1))
        cls.kept = ws.cache_bytes()

    def test_it_exits_2(self):
        self.assertEqual(self.done.returncode, 2)

    def test_it_says_how_many_replies_are_missing_and_names_the_session(self):
        self.assertEqual(
            self.done.stderr,
            "refused: prompts with no recorded reply: 1 of 2, in 1 of 1 sessions "
            f"({SESSION}); run without --offline to ask for them\n",
        )

    def test_out_is_not_created(self):
        self.assertFalse(self.ws.out.exists())

    def test_no_partial_directory_is_created(self):
        self.assertFalse(self.ws.partial.exists())

    def test_the_client_is_not_started(self):
        self.assertEqual(self.ws.client_starts(), [])

    def test_sbt_is_not_started(self):
        self.assertEqual(self.ws.sbt_starts(), [])

    def test_the_cache_is_left_as_it_was(self):
        self.assertEqual(self.ws.cache_bytes(), self.kept)


class LiveWithOneReplyMissing(Scenario):
    """The retry of the second chunk is not recorded, and the run may ask for it."""

    @classmethod
    def prepare(cls, ws):
        missing = ws.record(1, 1)
        cls.name, cls.reply = missing.name, read_json(missing)["result"]
        os.remove(missing)
        cls.sent = asked(ws.index(), ws.chunks()[1]["prompt"], 1)
        ws.client_plan["replies"] = {sha(cls.sent): cls.reply}

    def test_it_exits_0(self):
        self.assertEqual(self.done.returncode, 0)

    def test_the_client_is_asked_its_version_and_the_one_missing_exchange(self):
        self.assertEqual(
            self.ws.client_starts(), [{"version": True}, {"promptSha": sha(self.sent)}]
        )

    def test_the_driver_records_the_reply_in_the_packs_cache(self):
        self.assertEqual(read_json(self.ws.cache / self.name)["result"], self.reply)

    def test_the_replies_already_recorded_are_left_as_they_were(self):
        kept = {n: raw for n, raw in self.ws.cache_bytes().items() if n != self.name}
        self.assertEqual(kept, self.before)

    def test_the_receipt_counts_the_call(self):
        self.assertEqual(self.ws.receipt()["modelCalls"], 1)

    def test_the_receipt_says_the_run_was_not_offline(self):
        self.assertIs(self.ws.receipt()["offline"], False)

    def test_the_receipt_counts_the_reply_that_was_missing_before_the_run(self):
        receipt = self.ws.receipt()
        counts = [
            receipt[key] for key in ("prompts", "recordedBefore", "missingBefore")
        ]
        self.assertEqual(counts, [2, 1, 1])

    def test_the_receipt_says_which_session_lacked_it(self):
        self.assertEqual(self.ws.receipt()["sessions"][0]["missingBefore"], 1)

    def test_sbt_imports_the_cache_with_the_new_record_in_it(self):
        self.assertIn({"imported": 3}, self.ws.lines(self.ws.sbt_log))

    def test_the_drivers_own_summary_is_passed_on(self):
        self.assertIn(
            "driver: sessions=1 chunks=2 accepted=2 failed=0 exchanges=3 calls=1 "
            f"model={MODEL}",
            self.done.stdout.splitlines(),
        )

    def test_it_says_the_run_was_not_offline(self):
        self.assertEqual(
            self.done.stdout.splitlines()[-1],
            f"done: bundles=1 rows=3 calls=1 offline=no out={self.ws.out}",
        )


class LiveWithNothingMissing(Scenario):
    """No `--offline`, and every reply is recorded: the run makes no call."""

    def test_it_exits_0(self):
        self.assertEqual(self.done.returncode, 0)

    def test_the_client_is_not_started_even_for_its_version(self):
        self.assertEqual(self.ws.client_starts(), [])

    def test_the_receipt_says_no_call_and_not_offline(self):
        receipt = self.ws.receipt()
        self.assertEqual((receipt["modelCalls"], receipt["offline"]), (0, False))


class MissingReplies(Case):
    def test_a_first_reply_that_is_not_recorded_is_missing(self):
        os.remove(self.ws.record(0, 0))
        self.assertRefused(
            self.ws.run("--offline"),
            "prompts with no recorded reply: 1 of 2, in 1 of 1 sessions "
            f"({SESSION}); run without --offline to ask for them",
        )

    def test_a_pack_with_no_cache_has_every_reply_missing(self):
        shutil.rmtree(self.ws.cache)
        self.assertRefused(
            self.ws.run("--offline"),
            "prompts with no recorded reply: 2 of 2, in 1 of 1 sessions "
            f"({SESSION}); run without --offline to ask for them",
        )

    def test_a_variable_that_reroutes_calls_does_not_stop_a_run_that_makes_none(self):
        self.ws.variables["ANTHROPIC_BASE_URL"] = "https://elsewhere.invalid"
        self.assertEqual(self.ws.run().returncode, 0)

    def test_the_drivers_refusal_is_a_refusal_of_the_run_and_its_reason_is_passed_on(
        self,
    ):
        self.ws.take_retry()
        self.ws.variables["ANTHROPIC_BASE_URL"] = "https://elsewhere.invalid"
        self.assertRefused(
            self.ws.run(),
            "the driver refused to start; no call was made",
            "driver: refused: ANTHROPIC_BASE_URL is set; calls must use the "
            "subscription\n",
        )


class Refusals(Case):
    def test_an_out_that_exists_is_refused(self):
        self.ws.out.mkdir()
        done = self.ws.run("--offline")
        found = (done.returncode, done.stderr, list(self.ws.out.iterdir()))
        expected = "refused: OUT exists; a run is never written over another\n"
        self.assertEqual(found, (2, expected, []))

    def test_an_out_that_exists_starts_neither_sbt_nor_the_client(self):
        self.ws.out.write_text("kept")
        self.ws.run()
        self.assertEqual(self.ws.sbt_starts() + self.ws.client_starts(), [])

    def test_a_partial_directory_left_by_a_failed_run_is_refused(self):
        self.ws.partial.mkdir()
        done = self.ws.run("--offline")
        found = (done.returncode, done.stderr, self.ws.out.exists())
        expected = (
            f"refused: {self.ws.partial} exists, left by a run that failed; remove it, "
            "or name another OUT\n"
        )
        self.assertEqual(found, (2, expected, False))

    def test_an_out_whose_parent_does_not_exist_is_refused_and_no_parent_is_made(self):
        parent = self.ws.root / "absent"
        done = self.ws.run("--offline", out=parent / "out")
        found = (done.returncode, done.stderr, parent.exists())
        expected = "refused: the directory OUT is to be made in does not exist\n"
        self.assertEqual(found, (2, expected, False))

    def test_a_path_that_holds_a_control_character_is_refused(self):
        done = self.ws.run("--offline", out=self.ws.root / "o\nut")
        self.assertEqual(
            (done.returncode, done.stderr),
            (2, "refused: a path holds a control character\n"),
        )

    def test_a_pack_path_that_holds_a_control_character_is_refused(self):
        odd = self.ws.root / "pa\tck"
        os.rename(self.ws.pack, odd)
        self.ws.pack = odd
        done = self.ws.run("--offline")
        self.assertEqual(
            (done.returncode, done.stderr),
            (2, "refused: a path holds a control character\n"),
        )

    def test_an_out_that_is_a_dangling_symbolic_link_is_refused(self):
        self.ws.out.symlink_to(self.ws.root / "nowhere")
        done = self.ws.run("--offline")
        found = (done.returncode, done.stderr, self.ws.out.is_symlink())
        expected = "refused: OUT exists; a run is never written over another\n"
        self.assertEqual(found, (2, expected, True))

    def test_jobs_must_be_positive(self):
        done = self.ws.run("--jobs", "0")
        self.assertEqual((done.returncode, self.ws.out.exists()), (2, False))


class MalformedPacks(Case):
    def refused(self, why):
        self.assertRefused(self.ws.run("--offline"), why)

    def test_a_pack_with_no_export_is_refused(self):
        shutil.rmtree(self.ws.export)
        self.refused("the pack's export cannot be run: cannot read index.json")

    def test_an_index_that_is_not_json_is_refused(self):
        (self.ws.export / "index.json").write_text("{")
        self.refused("the pack's export cannot be run: index.json is not JSON")

    def test_a_prompt_without_its_recorded_hash_is_refused(self):
        def change(session):
            session["chunks"][1]["prompt"] += " "

        self.ws.edit("session-0.json", change)
        self.refused(
            "the pack's export cannot be run: session-0.json: a prompt does not have its "
            "recorded hash"
        )

    def test_a_system_prompt_without_its_recorded_hash_is_refused(self):
        self.ws.edit("index.json", lambda index: index.update(system="Another."))
        self.refused(
            "the pack's export cannot be run: the system prompt does not have its "
            "recorded hash"
        )

    def test_an_unusable_retry_rule_is_refused(self):
        self.ws.edit("index.json", lambda index: index.update(attempts=0))
        self.refused(
            "the pack's export cannot be run: the export's retry rule is unusable"
        )

    def test_an_index_the_table_cannot_use_is_refused_before_sbt_is_started(self):
        def change(index):
            index["sessions"][0]["participant"] = "syn thetic"

        self.ws.edit("index.json", change)
        self.ws.edit("session-0.json", lambda s: s.update(participant="syn thetic"))
        self.refused(
            "the pack's export cannot be run: the export's index.json is not a study "
            "export's index"
        )

    def test_an_export_with_no_sessions_is_refused(self):
        self.ws.edit("index.json", lambda index: index.update(sessions=[]))
        self.refused("the pack's export lists no sessions")

    def test_a_pack_without_the_source_table_is_refused(self):
        os.remove(self.ws.export / "source.csv")
        self.refused("the pack's export has no readable source.csv")

    def test_a_pack_without_the_parts_file_is_refused(self):
        os.remove(self.ws.export / "parts.json")
        self.refused("the pack's export has no readable parts.json")

    def test_a_source_table_without_its_recorded_hash_is_refused(self):
        with open(self.ws.export / "source.csv", "a") as handle:
            handle.write("\n")
        self.refused("source.csv does not have the hash the index records")

    def test_a_parts_file_without_its_recorded_hash_is_refused(self):
        with open(self.ws.export / "parts.json", "a") as handle:
            handle.write("\n")
        self.refused("parts.json does not have the hash the index records")

    def test_a_manifest_without_its_recorded_hash_is_refused(self):
        with open(self.ws.export / "manifest.json", "a") as handle:
            handle.write("\n")
        self.refused("manifest.json does not have the hash the index records")

    def test_an_export_that_holds_no_manifest_is_taken(self):
        os.remove(self.ws.export / "manifest.json")
        self.assertEqual(self.ws.run("--offline").returncode, 0)

    def test_an_index_that_records_no_source_hash_is_taken_and_the_receipt_gives_one(
        self,
    ):
        raw = (self.ws.export / "source.csv").read_bytes() + b"\n"
        (self.ws.export / "source.csv").write_bytes(raw)
        self.ws.edit("index.json", lambda index: index.pop("sourceSha256"))
        self.ws.run("--offline")
        self.assertEqual(
            self.ws.receipt()["export"]["sourceSha256"], hashlib.sha256(raw).hexdigest()
        )

    def test_a_cache_that_is_not_a_directory_is_refused(self):
        shutil.rmtree(self.ws.cache)
        self.ws.cache.write_text("{}")
        self.refused("the pack's cache is not a directory")

    def test_a_cache_file_that_is_not_json_is_refused_though_no_prompt_needs_it(self):
        (self.ws.cache / "stray.json").write_text("{")
        self.refused("the cache file stray.json cannot be read as JSON")

    def test_a_cache_file_the_import_would_refuse_is_refused(self):
        record = read_json(self.ws.record(0, 0))
        del record["usage"]
        write_json(self.ws.cache / "stray.json", record)
        self.refused(
            "the cache file stray.json is not a record the import takes: its usage has "
            "no input_tokens count"
        )

    def test_an_export_that_holds_text_that_is_not_unicode_is_refused(self):
        def change(session):
            session["chunks"][0]["prompt"] += "\ud800"

        self.ws.edit("session-0.json", change)
        self.refused("the pack's export holds text that is not valid Unicode")

    def test_a_retry_suffix_that_is_not_unicode_is_refused(self):
        self.ws.edit(
            "index.json", lambda index: index.update(retrySuffix="\ud800 {attempt}")
        )
        self.refused("the pack's export holds text that is not valid Unicode")

    def stray(self, change):
        """Add a record of the first exchange as `stray.json`, changed by `change`."""
        record = read_json(self.ws.record(0, 0))
        change(record)
        write_json(self.ws.cache / "stray.json", record)

    def refused_stray(self, why):
        self.refused(
            f"the cache file stray.json is not a record the import takes: {why}"
        )

    def test_a_cache_record_that_names_no_model_is_refused(self):
        self.stray(lambda record: record.pop("model"))
        self.refused_stray("it names no model")

    def test_a_cache_record_whose_model_is_not_text_is_refused(self):
        self.stray(lambda record: record.update(model=None))
        self.refused_stray("it names no model")

    def test_a_cache_record_with_no_system_hash_is_refused(self):
        self.stray(lambda record: record.pop("systemSha"))
        self.refused_stray("its systemSha is not 64 lowercase hexadecimal digits")

    def test_a_cache_record_with_an_uppercase_system_hash_is_refused(self):
        self.stray(lambda record: record.update(systemSha=record["systemSha"].upper()))
        self.refused_stray("its systemSha is not 64 lowercase hexadecimal digits")

    def test_a_cache_record_with_a_short_prompt_hash_is_refused(self):
        self.stray(lambda record: record.update(promptSha=record["promptSha"][1:]))
        self.refused_stray("its promptSha is not 64 lowercase hexadecimal digits")

    def test_a_cache_record_with_a_count_beyond_the_largest_long_is_refused(self):
        self.stray(lambda record: record["usage"].update(output_tokens=2**63))
        self.refused_stray("its usage has no output_tokens count")

    def test_a_cache_record_with_the_largest_long_as_a_count_is_taken(self):
        self.stray(lambda record: record["usage"].update(output_tokens=2**63 - 1))
        self.assertEqual(self.ws.run("--offline").returncode, 0)

    def test_a_cache_record_with_a_duration_too_large_for_a_double_is_refused(self):
        self.stray(lambda record: record.update(seconds=10**400))
        self.refused_stray("it has no duration")

    def test_a_cache_record_with_a_number_that_overflows_to_infinity_is_refused(self):
        self.stray(lambda record: record.update(seconds=0))
        text = (
            (self.ws.cache / "stray.json")
            .read_text()
            .replace('"seconds": 0', '"seconds": 1e400')
        )
        (self.ws.cache / "stray.json").write_text(text)
        self.refused_stray("it holds a number that is not finite")

    def test_a_cache_record_that_holds_nan_anywhere_is_refused(self):
        for constant in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(constant):
                text = self.ws.record(0, 0).read_text().rstrip()
                text = text[:-1] + f', "noted": [{constant}]}}'
                (self.ws.cache / "stray.json").write_text(text)
                self.refused("the cache file stray.json cannot be read as JSON")

    def test_a_cache_file_nested_too_deep_to_read_is_refused_and_is_not_a_crash(self):
        # Python 3.12 cannot read it (RecursionError); 3.14 reads it, and it is no record.
        depth = 100000
        (self.ws.cache / "stray.json").write_text("[" * depth + "]" * depth)
        done = self.ws.run("--offline")
        said = (
            "refused: the cache file stray.json cannot be read as JSON\n",
            "refused: the cache file stray.json is not a record the import takes: it is "
            "not an object\n",
        )
        self.assertEqual((done.returncode, done.stderr in said), (2, True))

    def test_a_pack_with_no_prompt_and_no_cache_is_refused(self):
        def change(session):
            session["chunks"] = []

        self.ws.edit("session-0.json", change)
        self.ws.edit(
            "index.json", lambda index: index["sessions"][0].update(promptSha256=[])
        )
        shutil.rmtree(self.ws.cache)
        self.refused("the pack has no cache directory, and the import needs one")

    def test_a_cache_record_that_cannot_be_read_during_the_walk_is_refused(self):
        self.ws.break_tool(
            "subscription_cli.py",
            "def call(*arguments, **settings):\n    raise PermissionError('denied')\n",
        )
        self.refused("a cache record cannot be read (PermissionError)")

    def test_a_record_that_vanishes_during_the_walk_starts_no_client(self):
        # Each record vanishes after the driver has seen that it exists, before it is read.
        self.ws.break_tool(
            "subscription_cli.py",
            "_call = call\n\n\n"
            "def call(model, prompt, system, cache_dir, version, **settings):\n"
            "    path = os.path.join(cache_dir, cache_key(model, system, prompt) + '.json')\n"
            "    if version is None and os.path.exists(path):\n"
            "        os.rename(path, path + '.gone')\n"
            "    return _call(model, prompt, system, cache_dir, version, **settings)\n",
        )
        self.refused(
            "prompts with no recorded reply: 2 of 2, in 1 of 1 sessions "
            f"({SESSION}); run without --offline to ask for them"
        )

    def test_a_cache_file_that_records_another_exchange_is_refused(self):
        first, second = self.ws.record(0, 0), self.ws.record(1, 0)
        shutil.copyfile(first, second)
        self.refused(
            f"the pack's cache cannot be used: the record {second.name} is unusable: "
            "it records another exchange"
        )

    def test_a_cache_file_that_is_not_a_record_file_is_left_alone(self):
        (self.ws.cache / "notes.txt").write_text("not a record")
        self.assertEqual(self.ws.run("--offline").returncode, 0)


class Checkouts(Case):
    """Where sbt can build, and what the receipt says of the checkout."""

    def sbt_on_the_path(self):
        executable(self.ws.bin / "sbt", STUB_SBT)

    def test_a_linked_worktree_is_refused(self):
        self.sbt_on_the_path()
        (self.ws.checkout / ".git").write_text("gitdir: /elsewhere/.git/worktrees/x\n")
        self.assertRefused(
            self.ws.run("--offline", sbt=False),
            "this checkout is a linked git worktree (its .git is a file), where sbt "
            "cannot load the build (jgit raises NoWorkTreeException); run from a normal "
            "clone or a `git archive` export, or name an sbt that works here with --sbt",
        )

    def test_a_linked_worktree_is_taken_when_an_sbt_is_named(self):
        (self.ws.checkout / ".git").write_text("gitdir: /elsewhere/.git/worktrees/x\n")
        self.assertEqual(self.ws.run("--offline").returncode, 0)

    def test_a_clone_is_built_with_the_sbt_on_the_path(self):
        self.sbt_on_the_path()
        (self.ws.checkout / ".git").mkdir()
        done = self.ws.run("--offline", sbt=False)
        self.assertEqual((done.returncode, len(self.ws.sbt_starts())), (0, 1))

    def test_an_export_with_no_git_metadata_is_built(self):
        self.sbt_on_the_path()
        done = self.ws.run("--offline", sbt=False)
        self.assertEqual((done.returncode, len(self.ws.sbt_starts())), (0, 1))

    def test_a_directory_with_no_build_is_refused(self):
        self.sbt_on_the_path()
        os.remove(self.ws.checkout / "build.sbt")
        self.assertRefused(
            self.ws.run("--offline", sbt=False),
            "there is no build.sbt two directories above this script; run it from its "
            "storymodel4s checkout",
        )

    def test_a_search_path_with_no_sbt_is_refused(self):
        self.assertRefused(
            self.ws.run("--offline", sbt=False), "cannot find the executable sbt"
        )

    def test_a_named_sbt_that_does_not_exist_is_refused(self):
        self.ws.sbt = self.ws.root / "absent-sbt"
        self.assertRefused(
            self.ws.run("--offline"), f"cannot find the executable {self.ws.sbt}"
        )

    def test_a_named_sbt_given_relative_to_where_the_command_is_run_is_run(self):
        done = self.ws.run(
            "--offline", "--sbt", "./stub-sbt", sbt=False, cwd=self.ws.root
        )
        self.assertEqual((done.returncode, len(self.ws.sbt_starts())), (0, 1))

    def test_without_git_metadata_a_commit_file_gives_the_commit_and_says_so(self):
        (self.ws.checkout / "COMMIT").write_text("ab" * 20 + "\n")
        self.ws.run("--offline")
        self.assertEqual(
            self.ws.receipt()["repository"],
            {"commit": "ab" * 20, "dirty": None, "state": "commit-file"},
        )

    def test_a_commit_file_that_names_no_commit_gives_no_commit_and_says_so(self):
        (self.ws.checkout / "COMMIT").write_text("the tip of main\n")
        self.ws.run("--offline")
        self.assertEqual(
            self.ws.receipt()["repository"],
            {"commit": None, "dirty": None, "state": "commit-file-unreadable"},
        )

    def test_without_git_metadata_the_receipt_gives_no_commit_and_says_why(self):
        self.ws.run("--offline")
        self.assertEqual(
            self.ws.receipt()["repository"],
            {"commit": None, "dirty": None, "state": "no-git"},
        )


@unittest.skipUnless(shutil.which("git", path="/usr/bin:/bin"), "needs git")
class Repositories(Case):
    """The commit in the receipt is read from git, and only for this checkout."""

    def commit(self, directory):
        git(directory, "init", "-q")
        (pathlib.Path(directory) / ".gitignore").write_text("__pycache__/\n")
        git(directory, "add", "-A")
        git(directory, "commit", "-q", "-m", "a checkout")
        return git(directory, "rev-parse", "HEAD")

    def test_the_receipt_gives_the_checkouts_commit(self):
        commit = self.commit(self.ws.checkout)
        self.ws.run("--offline")
        self.assertEqual(
            self.ws.receipt()["repository"],
            {"commit": commit, "dirty": False, "state": "git"},
        )

    def test_a_commit_file_is_not_read_where_git_names_the_commit(self):
        (self.ws.checkout / "COMMIT").write_text("ab" * 20 + "\n")
        commit = self.commit(self.ws.checkout)
        self.ws.run("--offline")
        self.assertEqual(
            self.ws.receipt()["repository"],
            {"commit": commit, "dirty": False, "state": "git"},
        )

    def test_the_receipt_says_when_the_checkout_differs_from_its_commit(self):
        self.commit(self.ws.checkout)
        (self.ws.checkout / "build.sbt").write_text("// changed\n")
        self.ws.run("--offline")
        self.assertIs(self.ws.receipt()["repository"]["dirty"], True)

    def test_an_export_inside_another_repository_is_not_given_that_repositorys_commit(
        self,
    ):
        self.commit(self.ws.root)
        self.ws.run("--offline")
        self.assertEqual(
            self.ws.receipt()["repository"],
            {"commit": None, "dirty": None, "state": "no-git"},
        )

    def test_metadata_git_cannot_read_gives_no_commit_from_an_enclosing_repository(
        self,
    ):
        self.commit(self.ws.root)
        (self.ws.checkout / ".git").mkdir()
        self.ws.run("--offline")
        self.assertEqual(
            self.ws.receipt()["repository"],
            {"commit": None, "dirty": None, "state": "git-unreadable"},
        )


class Failures(Case):
    def test_an_import_that_sbt_fails_leaves_no_out_and_a_partial_directory(self):
        self.ws.sbt_plan["fail"] = "import"
        log = self.ws.partial / "sbt.log"
        self.assertFailed(
            self.ws.run("--offline"), f"sbt exited 1; {log} says why", True
        )

    def test_a_bundle_command_that_fails_leaves_no_out_and_a_partial_directory(self):
        self.ws.sbt_plan["fail"] = "bundle"
        log = self.ws.partial / "sbt.log"
        self.assertFailed(
            self.ws.run("--offline"), f"sbt exited 1; {log} says why", True
        )

    def test_what_a_failed_sbt_printed_is_in_the_partial_directorys_log(self):
        self.ws.sbt_plan["fail"] = "import"
        self.ws.run("--offline")
        log = (self.ws.partial / "sbt.log").read_text()
        self.assertIn(f"[error] refused: {SBT_MARKER}", log)

    def test_a_nonzero_exit_fails_the_run_though_every_output_is_there(self):
        self.ws.sbt_plan["exit"] = 1
        log = self.ws.partial / "sbt.log"
        self.assertFailed(
            self.ws.run("--offline"), f"sbt exited 1; {log} says why", True
        )

    def test_an_sbt_that_exits_0_without_importing_fails_the_run(self):
        self.ws.sbt_plan["skipRecordings"] = True
        self.assertFailed(
            self.ws.run("--offline"), "sbt exited 0 and imported no recordings", True
        )

    def test_fewer_bundles_than_sessions_fails_the_run_and_names_the_session(self):
        self.ws.sbt_plan["bundles"] = {}
        self.assertFailed(
            self.ws.run("--offline"),
            f"sbt exited 0 and wrote 0 of 1 bundles; none for {SESSION}",
            True,
        )

    def test_an_sbt_that_cannot_be_started_fails_the_run(self):
        self.ws.sbt.write_text("not a program")
        self.assertFailed(
            self.ws.run("--offline"), f"cannot start {self.ws.sbt} (OSError)", True
        )

    def test_a_table_command_that_refuses_fails_the_run(self):
        self.ws.sbt_plan["plantTable"] = True
        said = self.ws.partial / "table.log"
        self.assertFailed(
            self.ws.run("--offline"),
            f"bundle_table.py wrote no table (exit 2); what it said is in {said}",
            True,
        )

    def test_what_the_table_command_said_is_kept_in_the_partial_directory(self):
        self.ws.sbt_plan["plantTable"] = True
        self.ws.run("--offline")
        said = (self.ws.partial / "table.log").read_text()
        self.assertEqual(said, "refused: the output exists\n")

    def test_an_out_that_appears_during_the_run_is_not_written_over(self):
        self.ws.sbt_plan["makeOut"] = True
        done = self.ws.run("--offline")
        found = (done.returncode, list(self.ws.out.iterdir()), self.ws.partial.is_dir())
        self.assertEqual(found, (3, [], True))

    def test_a_run_that_fails_at_its_last_check_leaves_no_receipt(self):
        self.ws.sbt_plan["makeOut"] = True
        self.ws.run("--offline")
        left = sorted(path.name for path in self.ws.partial.iterdir())
        self.assertEqual(left, ["bundles", "sbt.log", "units.tsv"])

    def test_a_driver_that_stops_fails_the_run_and_its_reason_is_passed_on(self):
        self.ws.answer_as("another-model")
        self.assertFailed(
            self.ws.run(),
            "the driver stopped (exit 1); the replies it recorded are kept in the pack's "
            "cache, and the next run asks only for the rest",
            False,
            "driver: failed: the CLI reported models ['another-model'], not "
            f"{MODEL}\n",
        )

    def test_a_driver_that_stops_starts_no_sbt(self):
        self.ws.answer_as("another-model")
        self.ws.run()
        self.assertEqual(self.ws.sbt_starts(), [])

    def test_a_driver_that_stops_records_nothing(self):
        self.ws.answer_as("another-model")
        before = self.ws.cache_bytes()
        self.ws.run()
        self.assertEqual(self.ws.cache_bytes(), before)

    def test_the_driver_is_given_the_exports_model_and_the_jobs_asked_for(self):
        self.ws.take_retry()
        seen = self.ws.root / "driver-arguments.json"
        self.ws.break_tool(
            "run_export.py",
            "def main(argv, environ=None):\n"
            f"    with open({str(seen)!r}, 'w') as handle:\n"
            "        json.dump(argv[:6], handle)\n"
            "    return 2\n",
        )
        self.ws.run("--jobs", "3")
        expected = [str(self.ws.export), str(self.ws.cache), "--model", MODEL]
        self.assertEqual(read_json(seen), expected + ["--jobs", "3"])

    def test_a_driver_that_finishes_with_a_reply_unrecorded_fails_the_run(self):
        self.ws.take_retry()
        self.ws.break_tool(
            "run_export.py",
            "def main(argv, environ=None):\n"
            "    with open(arguments(argv).receipt, 'w') as handle:\n"
            "        json.dump({'newCalls': 0}, handle)\n"
            "    return 0\n",
        )
        self.assertFailed(
            self.ws.run(),
            "the driver finished and a reply is still not recorded",
            False,
        )

    def test_an_error_nobody_foresaw_is_named_by_its_kind_and_place_only(self):
        self.ws.break_tool(
            "bundle_table.py",
            f"def main(argv=None):\n    raise KeyError('{UNIT_MARKER}')\n",
        )
        done = self.ws.run("--offline")
        self.assertRegex(
            done.stderr,
            r"^failed: an unexpected KeyError at bundle_table\.py:[0-9]+; OUT was not "
            + re.escape(f"written, and what was built is in {self.ws.partial}\n")
            + "$",
        )

    def test_an_error_nobody_foresaw_exits_3(self):
        self.ws.break_tool(
            "bundle_table.py", "def main(argv=None):\n    raise KeyError('x')\n"
        )
        self.assertEqual(self.ws.run("--offline").returncode, 3)


class UnresolvedRows(Scenario):
    """The bundle sbt wrote is of another condition, so the table cannot resolve its rows."""

    arguments = ("--offline",)

    @classmethod
    def prepare(cls, ws):
        text = stand_in_bundle(ws.export, condition="another-condition")
        ws.sbt_plan["bundles"] = {BUNDLE: text}

    def test_it_exits_1(self):
        self.assertEqual(self.done.returncode, 1)

    def test_out_is_whole(self):
        self.assertTrue((self.ws.out / "receipt.json").is_file())

    def test_it_says_how_many_rows_are_unresolved_and_why(self):
        self.assertEqual(
            self.done.stderr,
            "finding: unresolved table rows: 3 of 3 (bundle-not-from-export=3)\n",
        )

    def test_the_receipt_counts_the_unresolved_rows_by_problem(self):
        table = self.ws.receipt()["table"]
        self.assertEqual(
            (table["unresolvedRows"], table["problems"]),
            (3, {"bundle-not-from-export": 3}),
        )


class AChunkThatNeverParsed(Scenario):
    """Every recorded try of the second chunk is a reply that does not parse."""

    arguments = ("--offline",)

    @classmethod
    def prepare(cls, ws):
        index, prompt = ws.index(), ws.chunks()[1]["prompt"]
        unparsed = read_json(ws.record(1, 0))
        os.remove(ws.record(1, 1))
        for attempt in (1, 2):
            record = dict(unparsed, promptSha=sha(asked(index, prompt, attempt)))
            write_json(ws.record(1, attempt), record)
        text = stand_in_bundle(ws.export, answers={**ANSWERS, 3: None})
        ws.sbt_plan["bundles"] = {BUNDLE: text}

    def test_it_exits_1(self):
        self.assertEqual(self.done.returncode, 1)

    def test_it_names_the_failed_chunk(self):
        self.assertEqual(
            self.done.stderr,
            "finding: chunks with no reply that parsed: 1 "
            f"({SESSION} chunk 1, units 3-3)\n",
        )

    def test_the_receipt_names_the_failed_chunk_and_its_tries(self):
        receipt = self.ws.receipt()
        failed = [{"chunk": 1, "lo": 3, "hi": 3, "attempts": 3}]
        self.assertEqual(
            (receipt["failedChunks"], receipt["sessions"][0]["failed"]), (1, failed)
        )

    def test_the_receipt_counts_the_failed_chunk_as_retried(self):
        receipt = self.ws.receipt()
        retried = [{"chunk": 1, "lo": 3, "hi": 3, "attempts": 3}]
        self.assertEqual(
            (receipt["retriedChunks"], receipt["sessions"][0]["retried"]), (1, retried)
        )

    def test_the_table_is_written_and_none_of_its_rows_is_unresolved(self):
        self.assertEqual(self.ws.receipt()["table"]["unresolvedRows"], 0)


class OddPaths(Case):
    def test_a_path_that_holds_a_quote_and_a_backslash_reaches_sbt_as_one_argument(
        self,
    ):
        odd = self.ws.root / 'pa"ck \\ one; {two}'
        os.rename(self.ws.pack, odd)
        self.ws.pack = odd
        self.ws.export, self.ws.cache = odd / "export", odd / "cache"
        self.ws.run("--offline")
        (start,) = self.ws.sbt_starts()
        self.assertEqual(start["commands"][0][2], str(odd / "cache"))


class NothingQuoted(Case):
    """No path of the command prints, or writes to its receipt, a word of study text.

    The pack's prompts, replies and unit texts each hold a marker, and so does everything the
    stubbed sbt and the stubbed client print.
    """

    def setUp(self):
        super().setUp()
        marked_pack(self.ws.pack)
        self.ws.sbt_plan["bundles"] = {BUNDLE: stand_in_bundle(self.ws.export)}

    def assertNothingQuoted(self, done, status):
        said = done.stdout + done.stderr
        receipt = self.ws.out / "receipt.json"
        said += receipt.read_text() if receipt.exists() else ""
        self.assertEqual((done.returncode, MARKED in said), (status, False))

    def test_the_markers_are_where_the_command_reads_and_writes(self):
        done = self.ws.run("--offline")
        held = {
            "prompt": PROMPT_MARKER in self.ws.chunks()[0]["prompt"],
            "reply": REPLY_MARKER in read_json(self.ws.record(0, 0))["result"],
            "unit": UNIT_MARKER in self.ws.table()[0]["text"],
            "bundle": UNIT_MARKER in (self.ws.out / "bundles" / BUNDLE).read_text(),
            "sbt": SBT_MARKER in (self.ws.out / "sbt.log").read_text(),
        }
        self.assertEqual((done.returncode, held), (0, dict.fromkeys(held, True)))

    def test_an_offline_run_that_completes(self):
        self.assertNothingQuoted(self.ws.run("--offline"), 0)

    def test_a_live_run_that_asks_for_a_reply(self):
        sent, reply = self.ws.take_retry()
        self.ws.client_plan["replies"] = {sha(sent): reply}
        self.assertNothingQuoted(self.ws.run(), 0)

    def test_a_refusal_for_a_missing_reply(self):
        self.ws.take_retry()
        self.assertNothingQuoted(self.ws.run("--offline"), 2)

    def test_a_refusal_for_an_out_that_exists(self):
        self.ws.out.mkdir()
        self.assertNothingQuoted(self.ws.run("--offline"), 2)

    def test_a_refusal_for_a_prompt_without_its_hash(self):
        def change(session):
            session["chunks"][0]["prompt"] += " " + PROMPT_MARKER

        self.ws.edit("session-0.json", change)
        self.assertNothingQuoted(self.ws.run("--offline"), 2)

    def test_a_refusal_for_a_cache_record_of_another_exchange(self):
        shutil.copyfile(self.ws.record(0, 0), self.ws.record(1, 0))
        self.assertNothingQuoted(self.ws.run("--offline"), 2)

    def test_a_refusal_for_a_cache_file_that_is_not_a_record(self):
        (self.ws.cache / "stray.json").write_text(json.dumps([REPLY_MARKER]))
        self.assertNothingQuoted(self.ws.run("--offline"), 2)

    def test_a_refusal_in_a_linked_worktree(self):
        (self.ws.checkout / ".git").write_text("gitdir: /elsewhere\n")
        self.assertNothingQuoted(self.ws.run("--offline", sbt=False), 2)

    def test_a_refusal_by_the_driver(self):
        self.ws.take_retry()
        self.ws.variables["ANTHROPIC_AUTH_TOKEN"] = "set"
        self.assertNothingQuoted(self.ws.run(), 2)

    def test_a_driver_stopped_by_a_client_that_fails(self):
        self.ws.take_retry()
        self.assertNothingQuoted(self.ws.run(), 3)

    def test_a_driver_stopped_by_a_reply_from_another_model(self):
        self.ws.answer_as("another-model")
        self.assertNothingQuoted(self.ws.run(), 3)

    def test_an_sbt_that_fails(self):
        self.ws.sbt_plan["fail"] = "bundle"
        self.assertNothingQuoted(self.ws.run("--offline"), 3)

    def test_fewer_bundles_than_sessions(self):
        self.ws.sbt_plan["bundles"] = {}
        self.assertNothingQuoted(self.ws.run("--offline"), 3)

    def test_a_table_command_that_refuses(self):
        self.ws.sbt_plan["plantTable"] = True
        self.assertNothingQuoted(self.ws.run("--offline"), 3)

    def test_an_error_nobody_foresaw(self):
        self.ws.break_tool(
            "bundle_table.py",
            f"def main(argv=None):\n    raise KeyError('{UNIT_MARKER}')\n",
        )
        self.assertNothingQuoted(self.ws.run("--offline"), 3)

    def test_a_run_with_unresolved_rows(self):
        text = stand_in_bundle(self.ws.export, condition="another-condition")
        self.ws.sbt_plan["bundles"] = {BUNDLE: text}
        self.assertNothingQuoted(self.ws.run("--offline"), 1)

    def test_a_run_with_a_chunk_that_never_parsed(self):
        sent, _ = self.ws.take_retry()
        index, prompt = self.ws.index(), self.ws.chunks()[1]["prompt"]
        unparsed = read_json(self.ws.record(1, 0))["result"]
        self.ws.client_plan["replies"] = {
            sha(asked(index, prompt, attempt)): unparsed for attempt in (1, 2)
        }
        text = stand_in_bundle(self.ws.export, answers={**ANSWERS, 3: None})
        self.ws.sbt_plan["bundles"] = {BUNDLE: text}
        self.assertNothingQuoted(self.ws.run(), 1)


def tree(path):
    """{relative path: SHA-256 of the file, or "dir"} of everything under `path`."""
    root = pathlib.Path(path)
    return {
        str(p.relative_to(root)): "dir"
        if p.is_dir()
        else hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
    }


# The unit the altered recording answers otherwise, and the bundle the stubbed sbt makes then.
ALTERED_UNIT = 2
ALTERED_ANSWERS = {**ANSWERS, ALTERED_UNIT: 10}
UNIT_2_REPLIED = '{"u": 2, "narrative": 30, "narrative_film": null, "referent": 30'
UNIT_2_ALTERED = '{"u": 2, "narrative": 10, "narrative_film": null, "referent": 10'


class Verifying(Case):
    """`--verify SAVED`: the saved run is made again offline and compared byte for byte."""

    def setUp(self):
        super().setUp()
        self.saved = self.ws.root / "saved"

    def save(self, offline=True):
        """Make the saved run: offline, or live when `offline` is False."""
        done = self.ws.run(*(["--offline"] if offline else []), out=self.saved)
        self.assertEqual(done.returncode, 0, done.stderr)

    def verify(self, saved=None, sbt=True):
        return self.ws.run(sbt=sbt, verify=self.saved if saved is None else saved)

    def alter_recording(self):
        """Change unit 2's answer in the first chunk's recorded reply; the key stays."""
        path = self.ws.record(0, 0)
        record = read_json(path)
        self.assertIn(UNIT_2_REPLIED, record["result"])
        record["result"] = record["result"].replace(UNIT_2_REPLIED, UNIT_2_ALTERED)
        write_json(path, record)
        text = stand_in_bundle(self.ws.export, answers=ALTERED_ANSWERS)
        digest = recordings_digest(self.ws.cache)
        self.ws.sbt_plan["byRecordings"] = {digest: {BUNDLE: text}}

    def alter_saved_row(self, u, column, value):
        rows = bundle_table.read_table(self.saved / "units.tsv")
        (row,) = [row for row in rows if row["u"] == u]
        row[column] = value
        (self.saved / "units.tsv").write_text(
            bundle_table.to_tsv(rows), encoding="utf-8"
        )

    def differences(self, done):
        return [
            line
            for line in done.stderr.splitlines()
            if not line.startswith("verify: SAVED is not reproduced")
        ]

    def assertVerifyRefused(self, done, why):
        """Exit 2 with one line; sbt not started again, the client never, no temporary left."""
        found = (
            done.returncode,
            done.stderr,
            len(self.ws.sbt_starts()),
            self.ws.client_starts(),
            list(self.ws.tmp.iterdir()),
        )
        self.assertEqual(found, (2, f"refused: {why}\n", 1, [], []))


class AnUnalteredSavedRun(Verifying):
    def test_it_is_reproduced_exit_0_and_nothing_on_standard_error(self):
        self.save()
        done = self.verify()
        last = done.stdout.splitlines()[-1]
        expected = (
            "verify: SAVED is reproduced: bundles=1 identical, table identical, rows=3"
        )
        self.assertEqual((done.returncode, done.stderr, last), (0, "", expected))

    def test_it_is_made_again_with_sbt_and_never_starts_the_client(self):
        self.save()
        self.verify()
        self.assertEqual((len(self.ws.sbt_starts()), self.ws.client_starts()), (2, []))

    def test_no_client_need_be_on_the_search_path(self):
        self.save()
        os.remove(self.ws.bin / "claude")
        self.assertEqual(self.verify().returncode, 0)

    def test_saved_and_the_pack_are_left_as_they_were_byte_for_byte(self):
        self.save()
        before = (tree(self.saved), tree(self.ws.pack))
        self.verify()
        self.assertEqual((tree(self.saved), tree(self.ws.pack)), before)

    def test_the_temporary_run_is_removed(self):
        self.save()
        self.verify()
        self.assertEqual(list(self.ws.tmp.iterdir()), [])

    def test_a_saved_run_that_made_a_model_call_is_reproduced_offline(self):
        sent, reply = self.ws.take_retry()
        self.ws.client_plan["replies"] = {sha(sent): reply}
        self.save(offline=False)
        receipt = read_json(self.saved / "receipt.json")
        self.assertEqual((receipt["modelCalls"], receipt["offline"]), (1, False))
        done = self.verify()
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_a_run_checked_from_another_commit_is_reproduced_and_both_are_named(self):
        self.save()
        (self.ws.checkout / "COMMIT").write_text("ab" * 20 + "\n")
        done = self.verify()
        said = [line for line in done.stdout.splitlines() if "made at" in line]
        expected = [
            "verify: SAVED was made at no commit (no-git)",
            f"verify: this run was made at {'ab' * 20}",
        ]
        self.assertEqual((done.returncode, said), (0, expected))


class AlteredSavedRuns(Verifying):
    def test_an_altered_recording_fails_and_names_the_session_and_the_unit(self):
        self.save()
        self.alter_recording()
        done = self.verify()
        expected = [
            f"difference: session {SESSION}: bundle differs: interpretations",
            f"difference: session {SESSION} unit 2: unit differs: narrative, referent",
            f"difference: session {SESSION} unit 2: table row differs: "
            "narrative_scene, narrative_scene_label, narrative_stated, referent_scene, "
            "referent_scene_label, referent_stated",
            "difference: session -: receipt field table differs",
            f"difference: session {SESSION}: receipt session differs: bundle",
        ]
        self.assertEqual((done.returncode, self.differences(done)), (1, expected))

    def test_an_altered_recording_is_counted(self):
        self.save()
        self.alter_recording()
        last = self.verify().stderr.splitlines()[-1]
        self.assertEqual(last, "verify: SAVED is not reproduced: 5 differences")

    def test_an_altered_saved_row_fails_and_names_the_session_the_unit_and_the_column(
        self,
    ):
        self.save()
        self.alter_saved_row(3, "narrative_scene", 10)
        done = self.verify()
        expected = [
            f"difference: session {SESSION} unit 3: table row differs: narrative_scene"
        ]
        self.assertEqual((done.returncode, self.differences(done)), (1, expected))

    def test_an_altered_saved_bundle_fails_and_names_the_unit(self):
        self.save()
        text = stand_in_bundle(self.ws.export, answers=ALTERED_ANSWERS)
        (self.saved / "bundles" / BUNDLE).write_text(text, encoding="utf-8")
        done = self.verify()
        expected = [
            f"difference: session {SESSION}: bundle differs: interpretations",
            f"difference: session {SESSION} unit 2: unit differs: narrative, referent",
        ]
        self.assertEqual((done.returncode, self.differences(done)), (1, expected))

    def test_a_missing_saved_bundle_is_a_difference(self):
        self.save()
        os.remove(self.saved / "bundles" / BUNDLE)
        done = self.verify()
        expected = [
            f"difference: session {SESSION}: bundle only in the regenerated run",
        ]
        self.assertEqual((done.returncode, self.differences(done)), (1, expected))

    def test_an_extra_saved_bundle_is_a_difference(self):
        self.save()
        shutil.copyfile(
            self.saved / "bundles" / BUNDLE,
            self.saved / "bundles/other_trial.bundle.json",
        )
        done = self.verify()
        expected = ["difference: session other_trial: bundle only in SAVED"]
        self.assertEqual((done.returncode, self.differences(done)), (1, expected))

    def test_an_extra_session_in_the_saved_receipt_is_a_difference(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        receipt["sessions"].append(receipt["sessions"][0])
        write_json(self.saved / "receipt.json", receipt)
        done = self.verify()
        expected = ["difference: session -: receipt sessions differ in number"]
        self.assertEqual((done.returncode, self.differences(done)), (1, expected))

    def test_a_planted_receipt_field_is_not_named(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        receipt["sessions"][0]["plantedField"] = 1
        receipt["plantedField"] = 1
        write_json(self.saved / "receipt.json", receipt)
        done = self.verify()
        expected = [
            "difference: session -: receipt field unnamed differs",
            f"difference: session {SESSION}: receipt session differs: unnamed",
        ]
        self.assertEqual((done.returncode, self.differences(done)), (1, expected))

    def test_a_saved_run_with_findings_is_reproduced_with_exit_0(self):
        text = stand_in_bundle(self.ws.export, condition="another-condition")
        self.ws.sbt_plan["bundles"] = {BUNDLE: text}
        self.assertEqual(self.ws.run("--offline", out=self.saved).returncode, 1)
        done = self.verify()
        findings = [
            line for line in done.stderr.splitlines() if line.startswith("finding:")
        ]
        self.assertEqual((done.returncode, len(findings)), (0, 1))

    def test_the_regenerated_runs_done_line_is_not_printed(self):
        self.save()
        said = [
            line
            for line in self.verify().stdout.splitlines()
            if line.startswith("done:")
        ]
        self.assertEqual(said, [])

    def test_an_altered_receipt_count_is_a_difference(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        receipt["exchanges"] = 2
        write_json(self.saved / "receipt.json", receipt)
        done = self.verify()
        expected = ["difference: session -: receipt field exchanges differs"]
        self.assertEqual((done.returncode, self.differences(done)), (1, expected))

    def test_a_retry_count_changed_to_a_boolean_is_a_difference(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        self.assertEqual(receipt["retriedChunks"], 1)
        receipt["retriedChunks"] = True
        write_json(self.saved / "receipt.json", receipt)
        done = self.verify()
        expected = ["difference: session -: receipt field retriedChunks differs"]
        self.assertEqual((done.returncode, self.differences(done)), (1, expected))

    def test_a_sessions_retried_chunk_number_changed_to_a_boolean_is_a_difference(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        (note,) = receipt["sessions"][0]["retried"]
        self.assertEqual(note["chunk"], 1)
        note["chunk"] = True
        write_json(self.saved / "receipt.json", receipt)
        done = self.verify()
        expected = [f"difference: session {SESSION}: receipt session differs: retried"]
        self.assertEqual((done.returncode, self.differences(done)), (1, expected))

    def test_a_field_the_regenerated_receipt_lacks_is_a_difference_though_null(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        receipt["plantedNull"] = None
        write_json(self.saved / "receipt.json", receipt)
        done = self.verify()
        expected = ["difference: session -: receipt field unnamed differs"]
        self.assertEqual((done.returncode, self.differences(done)), (1, expected))

    def test_a_difference_leaves_saved_and_the_pack_as_they_were(self):
        self.save()
        self.alter_recording()
        before = (tree(self.saved), tree(self.ws.pack))
        self.verify()
        self.assertEqual((tree(self.saved), tree(self.ws.pack)), before)

    def test_a_difference_removes_the_temporary_run(self):
        self.save()
        self.alter_recording()
        self.verify()
        self.assertEqual(list(self.ws.tmp.iterdir()), [])


class VerifyRefusals(Verifying):
    def test_a_pack_whose_index_differs_from_the_receipt_is_refused(self):
        self.save()
        write_json(self.ws.export / "index.json", self.ws.index())
        self.ws.edit("index.json", lambda index: index.update(note="another export"))
        self.assertVerifyRefused(
            self.verify(),
            "the pack is not the one SAVED's receipt names; these differ from the "
            "receipt: index.json",
        )

    def test_a_receipt_whose_source_checksum_differs_from_the_pack_is_refused(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        receipt["export"]["sourceSha256"] = "0" * 64
        write_json(self.saved / "receipt.json", receipt)
        self.assertVerifyRefused(
            self.verify(),
            "the pack is not the one SAVED's receipt names; these differ from the "
            "receipt: source.csv",
        )

    def test_a_receipt_whose_parts_checksum_differs_from_the_pack_is_refused(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        receipt["export"]["partsSha256"] = "0" * 64
        write_json(self.saved / "receipt.json", receipt)
        self.assertVerifyRefused(
            self.verify(),
            "the pack is not the one SAVED's receipt names; these differ from the "
            "receipt: parts.json",
        )

    def test_a_receipt_of_another_model_is_refused(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        receipt["model"] = "another-model"
        write_json(self.saved / "receipt.json", receipt)
        self.assertVerifyRefused(
            self.verify(),
            "the pack is not the one SAVED's receipt names; these differ from the "
            "receipt: model",
        )

    def test_a_missing_recording_is_refused_and_no_client_is_started(self):
        self.save()
        self.ws.take_retry()
        self.assertVerifyRefused(
            self.verify(),
            f"prompts with no recorded reply: 1, in 1 of 1 sessions ({SESSION}); a saved "
            "run cannot be checked offline without them",
        )

    def test_a_saved_directory_with_no_receipt_is_refused(self):
        self.save()
        os.remove(self.saved / "receipt.json")
        self.assertVerifyRefused(
            self.verify(),
            "SAVED holds no readable receipt.json: it is not a completed run",
        )

    def test_a_receipt_of_another_schema_is_refused(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        receipt["schema"] = "another/v1"
        write_json(self.saved / "receipt.json", receipt)
        self.assertVerifyRefused(
            self.verify(),
            "SAVED's receipt.json is not a storymodel4s.preview.run-study-receipt/v1 receipt",
        )

    def test_a_saved_path_that_is_not_a_directory_is_refused(self):
        self.save()
        self.assertVerifyRefused(
            self.verify(saved=self.ws.root / "absent"), "SAVED is not a directory"
        )

    def test_a_linked_worktree_is_refused_without_a_named_sbt(self):
        self.save()
        executable(self.ws.bin / "sbt", STUB_SBT)
        (self.ws.checkout / ".git").write_text("gitdir: /elsewhere/.git/worktrees/x\n")
        done = self.verify(sbt=False)
        self.assertEqual((done.returncode, len(self.ws.sbt_starts())), (2, 1))

    def test_a_saved_run_with_no_table_is_refused(self):
        self.save()
        os.remove(self.saved / "units.tsv")
        self.assertVerifyRefused(
            self.verify(), "SAVED holds no units.tsv: it is not a completed run"
        )

    def test_a_saved_run_whose_bundles_are_not_in_bundles_is_refused(self):
        """The bundles moved up into SAVED, and no table: never compared as identical."""
        self.save()
        os.rename(self.saved / "bundles" / BUNDLE, self.saved / BUNDLE)
        os.rmdir(self.saved / "bundles")
        os.remove(self.saved / "units.tsv")
        self.assertVerifyRefused(
            self.verify(), "SAVED holds no bundles directory: it is not a completed run"
        )

    def test_a_receipt_of_another_provider_is_refused(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        receipt["provider"] = "another-provider"
        write_json(self.saved / "receipt.json", receipt)
        self.assertVerifyRefused(
            self.verify(),
            "the pack is not the one SAVED's receipt names; these differ from the "
            "receipt: provider",
        )

    def test_a_receipt_of_another_condition_is_refused(self):
        self.save()
        receipt = read_json(self.saved / "receipt.json")
        receipt["export"]["condition"] = "another-condition"
        write_json(self.saved / "receipt.json", receipt)
        self.assertVerifyRefused(
            self.verify(),
            "the pack is not the one SAVED's receipt names; these differ from the "
            "receipt: export condition",
        )

    def test_a_saved_path_that_holds_a_control_character_is_refused(self):
        self.save()
        odd = self.ws.root / "sa\tved"
        os.rename(self.saved, odd)
        self.assertVerifyRefused(
            self.verify(saved=odd), "a path holds a control character"
        )

    def test_verify_with_offline_is_a_usage_error(self):
        self.save()
        done = self.ws.run("--offline", verify=self.saved)
        said = "--verify is always offline; --offline is not needed"
        self.assertEqual(
            (done.returncode, said in done.stderr, len(self.ws.sbt_starts())),
            (2, True, 1),
        )

    def test_verify_with_jobs_is_a_usage_error(self):
        self.save()
        done = self.ws.run("--jobs", "2", verify=self.saved)
        said = "--verify asks for nothing; --jobs does not apply"
        self.assertEqual(
            (done.returncode, said in done.stderr, len(self.ws.sbt_starts())),
            (2, True, 1),
        )

    def test_out_and_verify_together_are_refused(self):
        self.save()
        done = self.ws.run("--verify", str(self.saved))
        self.assertEqual((done.returncode, len(self.ws.sbt_starts())), (2, 1))

    def test_a_failure_part_way_keeps_the_temporary_run_and_names_it(self):
        self.save()
        self.ws.sbt_plan["fail"] = "bundle"
        done = self.verify()
        (kept,) = list(self.ws.tmp.iterdir())
        partial = kept / "run.partial"
        said = done.stderr.splitlines()[-1]
        self.assertEqual(
            (done.returncode, said.endswith(f"what was built is in {partial}")),
            (3, True),
        )


class VerifyQuotesNothing(Verifying):
    """Verify prints no prompt, reply or unit text, whatever it finds."""

    def setUp(self):
        super().setUp()
        marked_pack(self.ws.pack)
        self.ws.sbt_plan["bundles"] = {BUNDLE: stand_in_bundle(self.ws.export)}

    def assertNothingQuoted(self, done, status):
        said = done.stdout + done.stderr
        self.assertEqual((done.returncode, MARKED in said), (status, False))

    def test_the_markers_are_in_the_saved_bundles_and_table(self):
        self.save()
        held = [
            UNIT_MARKER in (self.saved / "bundles" / BUNDLE).read_text(),
            UNIT_MARKER in (self.saved / "units.tsv").read_text(),
        ]
        self.assertEqual(held, [True, True])

    def test_a_saved_run_that_is_reproduced(self):
        self.save()
        self.assertNothingQuoted(self.verify(), 0)

    def test_an_altered_recording(self):
        self.save()
        self.alter_recording()
        self.assertNothingQuoted(self.verify(), 1)

    def test_an_altered_saved_row(self):
        self.save()
        self.alter_saved_row(1, "text", UNIT_MARKER + " altered")
        self.assertNothingQuoted(self.verify(), 1)

    def test_a_missing_recording(self):
        self.save()
        self.ws.take_retry()
        self.assertNothingQuoted(self.verify(), 2)

    def test_a_failure_part_way(self):
        self.save()
        self.ws.sbt_plan["fail"] = "bundle"
        self.assertNothingQuoted(self.verify(), 3)


class CommandLine(Case):
    def test_help_names_the_arguments_the_pack_and_the_exit_statuses(self):
        done = self.ws.run("--help")
        named = [
            word in done.stdout
            for word in ("PACK OUT", "PACK/export/", "PACK/cache/", "Exit status:")
        ]
        self.assertEqual((done.returncode, named), (0, [True] * 4))

    def test_help_distinguishes_rehearsed_replay_from_simulated_live_calls(self):
        said = " ".join(self.ws.run("--help").stdout.split())
        named = [
            "no live client call has yet been made through this command" in said,
            "tested only with a stub client" in said,
            "offline path has been rehearsed on recorded development sessions" in said,
        ]
        self.assertEqual(named, [True] * 3)


class DetailExportCount(unittest.TestCase):
    """The walk that counts recorded prompts judges a detail export's replies as the driver does.

    The export is the committed one with its protocol named `detail-inventory/v1`; the replies
    are invented stub records written straight into a cache. The walk is run in this process.
    """

    def setUp(self):
        sys.path.insert(0, str(HERE))
        self.addCleanup(sys.path.remove, str(HERE))
        import run_study

        self.run_study = run_study
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.export = os.path.join(work.name, "export")
        self.cache = os.path.join(work.name, "cache")
        shutil.copytree(FIXTURE / "export", self.export)
        os.mkdir(self.cache)

    def protocol(self, name):
        path = os.path.join(self.export, "index.json")
        write_json(path, dict(read_json(path), replyProtocol=name))

    def record(self, index, prompt, attempt, text):
        doc = {
            "model": MODEL,
            "cliVersion": "stub",
            "systemSha": sha(index["system"]),
            "promptSha": sha(asked(index, prompt, attempt)),
            "seconds": 1.0,
            "usage": {"input_tokens": 1, "output_tokens": 1},
            "modelUsage": [MODEL],
            "result": text,
        }
        write_json(os.path.join(self.cache, record_name(index, prompt, attempt)), doc)

    def counts(self):
        index, _, sessions = run_export.load_export(self.export)
        attempts, suffix, _ = run_export.retry_rule(index)
        found = self.run_study.recorded_chunks(
            index, sessions, attempts, suffix, self.cache
        )
        return found[0]

    def plant(self, second_try=True):
        """Chunk 0 lawful; chunk 1 prose before its object, then lawful when retried."""
        index = read_json(os.path.join(self.export, "index.json"))
        doc = read_json(os.path.join(self.export, "session-0.json"))
        first, second = (c["prompt"] for c in doc["chunks"])
        both = json.dumps({"units": [{"u": 1, "atoms": []}, {"u": 2, "atoms": []}]})
        third = json.dumps({"units": [{"u": 3, "atoms": []}]})
        self.record(index, first, 0, both)
        self.record(index, second, 0, "Here are the atoms:\n" + third)
        if second_try:
            self.record(index, second, 1, third)

    def test_a_detail_export_counts_the_retry_the_driver_asks_for(self):
        self.plant()
        self.protocol(run_export.DETAIL_PROTOCOL)
        self.assertEqual(self.counts(), [(1, True), (2, True)])
        # The same cache under the scene protocol: the first reply is taken.
        self.protocol("strict-chunked/v1")
        self.assertEqual(self.counts(), [(1, True), (1, True)])

    def test_a_detail_retry_not_recorded_is_a_missing_reply(self):
        self.plant(second_try=False)
        self.protocol(run_export.DETAIL_PROTOCOL)
        self.assertEqual(self.counts(), [(1, True), None])


if __name__ == "__main__":
    unittest.main()
