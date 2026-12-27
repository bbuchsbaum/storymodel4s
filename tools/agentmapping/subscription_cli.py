"""Cached calls to the subscription command-line client (`claude -p`), and reading its replies.

One implementation for every driver that sends prompts through the owner's subscription:
`tools/filmfestival/ff_map.py`, `tools/filmfestival/ff_caption.py` and
`tools/agentmapping/run_export.py`. The code was moved here from `ff_map.py`, so a corpus's
driver and the generic driver call the client, check the model and record replies the same way.
The additions are `routing_refusal`, the `strict` reading in `parse_json`, and a failure message
that quotes nothing of a reply (`client_error`).

Each exchange is recorded whole, before it is parsed, in one file named by the SHA-256 of
(model, system, prompt). The record is the cache format `agentHarnessImport` reads (see
`HarnessCacheImport` in provider-agent's `TextExchange.scala`): `model`, `systemSha`,
`promptSha`, `seconds`, `usage`, `modelUsage` and `result`, with the client's version beside
them. The import keys a record by its model and the two hashes, not by its file name.
"""

import contextlib
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time

CLI_FLAGS = ["--tools", "", "--no-session-persistence", "--setting-sources", ""]
CLI_FLAGS += ["--strict-mcp-config", "--output-format", "json"]
# Variables that would route a call away from the owner's subscription.
ROUTING_VARIABLES = ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL")
ROUTING_VARIABLES += ("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX")
# The retry rule of both research harnesses (`AgentReplay.Attempts` and `AgentReplay.suffix` on
# the Scala side): a reply that does not parse is asked for again, with this suffix.
ATTEMPTS = 3
SUFFIX = "\n\nReply with strictly valid JSON only (attempt {attempt})."


class ProtocolFailure(RuntimeError):
    """The run cannot continue as frozen; nothing is scored from a run that raised this."""


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def suffix(attempt):
    return "" if attempt == 0 else SUFFIX.format(attempt=attempt)


class _Constant(ValueError):
    """`NaN` or `Infinity` in a reply that is read strictly."""


def _refuse_constant(name):
    raise _Constant(f"{name} is not JSON")


def parse_json(text, bare_rows=True, strict=False):
    """The first JSON object (else array) in a reply, as the Sherlock harness extracted it.

    `bare_rows` rewrites unquoted row ids (r114) as numbers, which the annotation-assisted reply
    may contain. A caller whose reply holds free text switches it off.

    `strict` refuses `NaN` and `Infinity`. Python's reader takes them and the Scala reader
    (`AgentReplay.parseReply`) does not, so a caller that must agree with a replay asks for it.
    """
    s = text.strip()
    if s.startswith("```"):
        if "\n" not in s:
            raise ValueError("a code fence with no line break")
        s = s.split("\n", 1)[1].rsplit("```", 1)[0]
    if bare_rows:
        s = re.sub(r"(?<=[\[,\s])r(\d+)(?=[\],\s])", r"\1", s)
    constant = _refuse_constant if strict else None
    for opener, closer in (("{", "}"), ("[", "]")):
        i, j = s.find(opener), s.rfind(closer)
        if i != -1 and j > i:
            try:
                return json.loads(s[i : j + 1], parse_constant=constant)
            except (json.JSONDecodeError, _Constant):
                pass
    raise ValueError("no JSON in reply")


def routing_refusal(environ):
    """Why calls from this environment would not use the subscription, or None."""
    routed = [v for v in ROUTING_VARIABLES if environ.get(v)]
    if routed:
        return f"{routed[0]} is set; calls must use the subscription"
    return None


def child_environment(environ):
    """The CLI's environment: everything but the API key, so calls use the subscription."""
    return {k: v for k, v in environ.items() if k != "ANTHROPIC_API_KEY"}


def cache_key(model, system, prompt):
    return sha(json.dumps([model, system, prompt]))


def client_error(doc, returncode):
    """Why a reply cannot be used, said without any of its text.

    A driver prints this, and what a driver prints must hold no prompt or reply text. Only the
    exit status, `is_error`, a `subtype` that reads as one of the client's own labels and the
    reply's length are named.
    """
    flagged = "true" if doc.get("is_error") else "false"
    said = [f"exit {returncode}", f"is_error {flagged}"]
    subtype = doc.get("subtype")
    if isinstance(subtype, str) and re.fullmatch(r"[a-z_]{1,40}", subtype):
        said.append(f"subtype {subtype}")
    result = doc.get("result")
    if isinstance(result, str):
        said.append(f"a result of {len(result)} characters")
    else:
        said.append("no result text")
    return f"an unusable reply ({', '.join(said)})"


def cli_version():
    done = subprocess.run(
        ["claude", "--version"], capture_output=True, text=True, timeout=60,
        env=child_environment(os.environ),
    )
    if done.returncode or not done.stdout.strip():
        raise ProtocolFailure("cannot read the CLI version")
    return done.stdout.strip()


def read_stream(text):
    """A `--output-format stream-json` reply: (result object, tool uses, event-type counts).

    The stream is one JSON object per line. The last object of type `result` is the same object
    the `json` format prints (`result`, `is_error`, `usage`, `modelUsage`). Every `tool_use`
    block inside an `assistant` event's message is a tool the model called, with its input.
    Its outcome is the `tool_result` block with the same `tool_use_id` inside a `user` event's
    message: `ok` is true only when that block exists and is not marked `is_error`. A tool use
    with no result block did not succeed as far as the stream shows.
    Raises ValueError for a line that is not a JSON object or a stream with no result.
    """
    result, tool_uses, event_types, outcomes = None, [], {}, {}
    for line in text.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if not isinstance(event, dict):
            raise ValueError("a stream line is not an object")
        kind = str(event.get("type"))
        event_types[kind] = event_types.get(kind, 0) + 1
        if kind == "result":
            result = event
        message = event.get("message") if kind in ("assistant", "user") else None
        content = message.get("content") if isinstance(message, dict) else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if kind == "assistant" and block.get("type") == "tool_use":
                tool_uses.append(
                    {
                        "id": block.get("id"),
                        "name": block.get("name"),
                        "input": block.get("input"),
                    }
                )
            if kind == "user" and block.get("type") == "tool_result":
                failed = block.get("is_error") is True
                key = block.get("tool_use_id")
                # A tool use reported twice succeeded only if no report is an error.
                outcomes[key] = outcomes.get(key, True) and not failed
    if result is None:
        raise ValueError("the stream holds no result")
    for use in tool_uses:
        use["ok"] = use["id"] is not None and outcomes.get(use["id"], False)
    return result, tool_uses, event_types


def call(
    model,
    prompt,
    system,
    cache_dir,
    version,
    timeout=1800,
    retries=2,
    flags=None,
    cwd=None,
    key=None,
    check=None,
):
    """One cached subscription-CLI call; returns its record.

    A reply is recorded only if the CLI reports exactly the frozen model; anything else is a
    protocol failure. The record is written whole or not at all: under another name first, then
    renamed, so a write that fails leaves nothing under the record's name. Its `seconds` are
    measured on the monotonic clock, which a change of the wall clock cannot make negative.
    A failure's message holds none of the reply's text (see `client_error`).

    Every caller shares this path. `flags` replaces the mapper's CLI flags (the frame describer
    needs the Read tool), `cwd` replaces the empty working directory, and `key` replaces the
    cache key of (model, system, prompt) for a caller whose prompt does not identify its input.

    When the flags ask for `--output-format stream-json`, the reply is read from the event
    stream and the record also holds the tools the model used (`toolUses`) and how many events
    of each type were seen (`eventTypes`). `check(record)` may then refuse the call by raising
    ProtocolFailure; a refused call is not recorded.
    """
    path = os.path.join(cache_dir, f"{key or cache_key(model, system, prompt)}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    cmd = ["claude", "-p", "--model", model, "--system-prompt", system]
    cmd += CLI_FLAGS if flags is None else flags
    streamed = "stream-json" in cmd
    last = None
    for attempt in range(retries + 1):
        with tempfile.TemporaryDirectory() as empty:
            started = time.monotonic()
            done = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                env=child_environment(os.environ),
                cwd=empty if cwd is None else cwd,
                timeout=timeout,
            )
        try:
            if streamed:
                doc, tool_uses, event_types = read_stream(done.stdout)
            else:
                doc = json.loads(done.stdout)
        except ValueError:
            last = f"non-json stdout (exit {done.returncode})"
            continue
        if not isinstance(doc, dict):
            last = f"stdout is not a JSON object (exit {done.returncode})"
            continue
        if (
            doc.get("is_error")
            or done.returncode
            or not isinstance(doc.get("result"), str)
        ):
            last = client_error(doc, done.returncode)
            time.sleep(10 * (attempt + 1))
            continue
        usage_by_model = doc.get("modelUsage") or {}
        if not isinstance(usage_by_model, dict):
            raise ProtocolFailure("the CLI did not report its models as an object")
        reported = sorted(usage_by_model)
        if reported != [model]:
            raise ProtocolFailure(f"the CLI reported models {reported}, not {model}")
        record = {
            "model": model,
            "cliVersion": version,
            "systemSha": sha(system),
            "promptSha": sha(prompt),
            "seconds": round(time.monotonic() - started, 1),
            "usage": doc.get("usage"),
            "modelUsage": reported,
            "result": doc["result"],
        }
        if streamed:
            record["toolUses"] = tool_uses
            record["eventTypes"] = event_types
        if check is not None:
            check(record)
        partial = f"{path}.{os.getpid()}.{time.time_ns()}.part"
        try:
            with open(partial, "w", encoding="utf-8") as handle:
                json.dump(record, handle)
            os.replace(partial, path)
        except BaseException:
            # What was written of it is not a record; nothing is left for a later run to read.
            with contextlib.suppress(OSError):
                os.remove(partial)
            raise
        return record
    raise ProtocolFailure(f"a call failed {retries + 1} times: {last}")
