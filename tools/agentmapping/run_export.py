#!/usr/bin/env python3
"""Send a study export's prompts through the subscription client and record the replies.

Usage:
    run_export.py EXPORT CACHE --model MODEL [--jobs N] [--receipt FILE]

EXPORT is a study export directory (`storymodel4s.agentmapping.study-export/v1` or `/v2`), as
`agentStudyPrepare`, `agentMappingStudyExport` or `tools/filmfestival/ff_export_run.py` writes
it: `index.json` (the model, the system prompt, the retry rule and every prompt's hash) and one
file per participant-session holding its prompts. CACHE is a directory of recorded replies,
created if absent. Both hold study text; keep them outside the repository.

The driver sends every prompt of the export to `claude -p` on the owner's subscription and
records each reply in CACHE, in the cache format the Scala import reads. It knows nothing about
a corpus: the prompts, the system prompt and the retry rule are the export's. Afterwards:

    agentHarnessImport CACHE RECORDINGS
    agentStudyBundle SOURCE.csv PARTS.json EXPORT RECORDINGS claude-code-cli OUTPUT

What it does and what it refuses:

- MODEL is required and must be the export's model, named exactly: the replay looks a reply up
  by the model the export names. A reply is recorded only if the client reports exactly that
  model. A reply from another model, or one that reports no model, stops the run and is not
  recorded. The first call is made alone, so a client that answers as another model costs one
  call, and the line that says so names the model asked for and the models reported.
- It refuses to start while a variable that would route calls away from the subscription is
  set (ANTHROPIC_AUTH_TOKEN, ANTHROPIC_BASE_URL, CLAUDE_CODE_USE_BEDROCK,
  CLAUDE_CODE_USE_VERTEX). The API key is removed from the client's environment.
- The export is checked before the first call: the system prompt and every prompt must have
  the hash the index records.
- A reply the replay would not accept is asked for again under the export's retry rule:
  `attempts` tries in all, each retry adding `retrySuffix`. To be accepted a reply must parse,
  read as `AgentReplay.parseReply` reads it, to an object with a `units` array. An export that
  declares no rule gets the harnesses' rule, two retries. Every reply is recorded as it came,
  including one that did not parse. A chunk whose every try failed is reported as failed and
  nothing is repaired: the replay marks its units `unparsable-chunk`.
- A record is keyed by its content (model, system prompt, prompt), so a run can be stopped and
  repeated. A recorded exchange is never asked for again, and a second run over the same
  export and cache starts the client not once, not even for its version. A prompt that two
  chunks share is asked once. A record is written whole or not at all.

It prints one summary line, and one line per failed chunk on standard error. `--receipt FILE`
also writes what each chunk took: its tries, whether a reply was accepted, and the cache keys
used. Nothing it prints and nothing in the receipt holds prompt or reply text, or anything the
client wrote to its standard error: a client error is described by its exit status, its
`is_error` flag and the reply's length. A refusal before any call exits 2 and a failure
during the run exits 1, each with one line saying why; a chunk that failed every try is a
result, not a failure of the run. Replies recorded before a failure stay in the cache.
"""

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import subscription_cli as client  # noqa: E402

SCHEMAS = (
    "storymodel4s.agentmapping.study-export/v1",
    "storymodel4s.agentmapping.study-export/v2",
)
RECEIPT_SCHEMA = "storymodel4s.agentmapping.run-export-receipt/v1"
# The provider label the Scala import gives these records (TextExchange.SubscriptionCliProvider).
PROVIDER = "claude-code-cli"
# The largest token count the import reads (a Scala Long).
LONG_MAX = 2**63 - 1


class ExportError(ValueError):
    """The export cannot be run as it stands."""


def is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def parse(raw, name):
    try:
        return json.loads(raw)
    except ValueError:
        raise ExportError(f"{name} is not JSON") from None


def read(path, name):
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError:
        raise ExportError(f"cannot read {name}") from None


def retry_rule(index):
    """(tries in all, the suffix a retry adds, whether the export declared them)."""
    if "attempts" not in index and "retrySuffix" not in index:
        return client.ATTEMPTS, client.SUFFIX, False
    attempts, suffix = index.get("attempts"), index.get("retrySuffix")
    usable = is_int(attempts) and attempts > 0
    if not (usable and isinstance(suffix, str) and "{attempt}" in suffix):
        raise ExportError("the export's retry rule is unusable")
    return attempts, suffix, True


def load_export(directory):
    """The export as checked: (index, SHA-256 of index.json, sessions).

    A session is (index entry, chunks). What is checked here is what decides which prompts are
    sent and under which keys they are recorded: the schema, the system prompt's hash, each
    session file's identity and each prompt's hash. Whether a prompt shows its units and asks
    about the ones it claims is the replay's check (`StudyReplay.validate`).
    """
    raw = read(os.path.join(directory, "index.json"), "index.json")
    index = parse(raw, "index.json")
    if not isinstance(index, dict) or index.get("schema") not in SCHEMAS:
        raise ExportError("not a study export")
    model, system, entries = (index.get(k) for k in ("model", "system", "sessions"))
    if not (isinstance(model, str) and model and isinstance(system, str)):
        raise ExportError("index.json names no model or no system prompt")
    if client.sha(system) != index.get("systemSha256"):
        raise ExportError("the system prompt does not have its recorded hash")
    if not isinstance(entries, list):
        raise ExportError("index.json lists no sessions")
    sessions = []
    for entry in entries:
        named = isinstance(entry, dict) and all(
            isinstance(entry.get(k), str) for k in ("participant", "session", "file")
        )
        if not named:
            raise ExportError("index.json is malformed")
        name = entry["file"]
        doc = parse(read(os.path.join(directory, name), name), name)
        chunks = doc.get("chunks") if isinstance(doc, dict) else None
        well_formed = isinstance(chunks, list) and all(
            isinstance(c, dict)
            and isinstance(c.get("prompt"), str)
            and is_int(c.get("lo"))
            and is_int(c.get("hi"))
            for c in chunks
        )
        if not well_formed:
            raise ExportError(f"{name} is malformed")
        if (doc.get("participant"), doc.get("session")) != (
            entry["participant"],
            entry["session"],
        ):
            raise ExportError(f"{name} is not the session the index names")
        if [client.sha(c["prompt"]) for c in chunks] != entry.get("promptSha256"):
            raise ExportError(f"{name}: a prompt does not have its recorded hash")
        sessions.append((entry, chunks))
    return index, hashlib.sha256(raw).hexdigest(), sessions


def accepted(text):
    """Whether the replay will take this reply (see `StudyReplay.session`).

    It must parse to an object with a `units` array. Where the Python and Scala readers could
    differ this is the stricter, so that the driver never stops at a reply the replay goes on
    from: the replay would then need an exchange that was never made, and refuse the session.
    """
    try:
        units = client.parse_json(text, strict=True)["units"]
    except (ValueError, LookupError, TypeError, RecursionError):
        return False
    return isinstance(units, list)


def finite(doc):
    """Whether every number in a parsed JSON document is finite.

    The Scala reader refuses `NaN` and `Infinity` anywhere in a record; Python's takes them,
    and reads a number too large for a double as an infinity. The walk keeps its own stack, so
    a deeply nested document cannot exhaust Python's.
    """
    stack = [doc]
    while stack:
        value = stack.pop()
        if isinstance(value, float) and not math.isfinite(value):
            return False
        if isinstance(value, dict):
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)
    return True


def import_refusal(record):
    """Why `agentHarnessImport` would refuse a cache record, or None.

    Rule by rule as `HarnessCacheImport.record` (provider-agent's `TextExchange.scala`) reads a
    record, after its parse, which refuses `NaN` and `Infinity`: `model` a string; `systemSha`
    and `promptSha` each 64 lowercase hexadecimal digits; `result` a string; `seconds` a number
    that is finite as a double and not negative; `usage.input_tokens` and
    `usage.output_tokens` each a whole number from 0 to the largest Long. Where the readers
    differ this is the stricter: a number given as a string, a count written as `1.0` and a
    non-finite number in a field the import does not read are refused here and taken there.
    """
    if not isinstance(record, dict):
        return "it is not an object"
    if not finite(record):
        return "it holds a number that is not finite"
    if not isinstance(record.get("model"), str):
        return "it names no model"
    for name in ("systemSha", "promptSha"):
        value = record.get(name)
        if not (isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)):
            return f"its {name} is not 64 lowercase hexadecimal digits"
    if not isinstance(record.get("result"), str):
        return "it has no reply text"
    seconds = record.get("seconds")
    timed = isinstance(seconds, (int, float)) and not isinstance(seconds, bool)
    try:
        # The import reads it as a double: an integer too large for one is an infinity there.
        timed = timed and math.isfinite(float(seconds)) and seconds >= 0
    except OverflowError:
        timed = False
    if not timed:
        return "it has no duration"
    usage = record.get("usage")
    for name in ("input_tokens", "output_tokens"):
        count = usage.get(name) if isinstance(usage, dict) else None
        if not (is_int(count) and 0 <= count <= LONG_MAX):
            return f"its usage has no {name} count"
    return None


def checker(model, system, prompt):
    """The check every record passes before it is used, whether new or read back.

    The record must be one the import will take, and must be the record of this exchange: the
    import keys it by the model and the two hashes it states, not by its file name.
    """
    stated = {
        "model": model,
        "systemSha": client.sha(system),
        "promptSha": client.sha(prompt),
    }

    def check(record):
        why = import_refusal(record)
        if why is None and any(record.get(k) != v for k, v in stated.items()):
            why = "it records another exchange"
        if why is not None:
            key = client.cache_key(model, system, prompt)
            raise client.ProtocolFailure(f"the record {key}.json is unusable: {why}")

    return check


class Version:
    """The client's version, asked for once and only when a call is about to be made."""

    def __init__(self):
        self._lock = threading.Lock()
        self._value = None

    def __call__(self):
        with self._lock:
            if self._value is None:
                self._value = client.cli_version()
            return self._value


class Turns:
    """One lock per cache key: an exchange another chunk is asking for is waited for.

    Two chunks can hold the same prompt. Without this both would find it unrecorded and both
    would ask; with it the second waits, then reads the first's record and makes no call.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._turns = {}

    def __call__(self, key):
        with self._lock:
            return self._turns.setdefault(key, threading.Lock())


def exchange(model, system, prompt, cache_dir, version, turns):
    """(record, whether a call was made) for one exchange.

    A recorded exchange is read back and never asked for again; it then needs no client version
    either, so a run that finds everything recorded does not start the client.
    """
    key = client.cache_key(model, system, prompt)
    check = checker(model, system, prompt)
    with turns(key):
        recorded = os.path.exists(os.path.join(cache_dir, f"{key}.json"))
        stamp = None if recorded else version()
        try:
            record = client.call(model, prompt, system, cache_dir, stamp, check=check)
        except ValueError:
            if not recorded:
                raise
            raise client.ProtocolFailure(f"the record {key}.json is not JSON") from None
    if recorded:
        check(record)
    return record, not recorded


def run_chunk(model, system, prompt, attempts, suffix, cache_dir, version, turns):
    """One prompt's tries, as the replay repeats them: (cache keys used, accepted, calls made).

    Try 0 sends the prompt; try n sends it with the suffix for n. The first reply the replay
    will accept ends the chunk. Nothing is kept but the cache records themselves.
    """
    keys, calls = [], 0
    for attempt in range(attempts):
        asked = prompt + (suffix.replace("{attempt}", str(attempt)) if attempt else "")
        record, called = exchange(model, system, asked, cache_dir, version, turns)
        keys.append(client.cache_key(model, system, asked))
        calls += called
        if accepted(record["result"]):
            return keys, True, calls
    return keys, False, calls


def run(model, system, sessions, attempts, suffix, cache_dir, jobs):
    """Every chunk's outcome, in the export's order, per session.

    Chunks are taken one at a time until one has made a call, and only then several at once:
    the first reply shows which model the client answers as, so a client that answers as
    another model costs one call, not one for every chunk in flight.

    One failure ends the run. The chunk that fails says so before its worker takes another, so
    a chunk not yet started is never asked. The failure reported is a chunk's own, never the
    stopping of a later one, because results are read in the order the chunks were started.
    """
    version, turns = Version(), Turns()
    failed = threading.Event()
    prompts = [chunk["prompt"] for _, chunks in sessions for chunk in chunks]

    def one(prompt):
        if failed.is_set():
            raise client.ProtocolFailure("the run stopped at another chunk's failure")
        try:
            return run_chunk(
                model, system, prompt, attempts, suffix, cache_dir, version, turns
            )
        except BaseException:
            failed.set()
            raise

    outcomes = []
    for prompt in prompts:
        outcomes.append(one(prompt))
        if outcomes[-1][2]:
            break
    with ThreadPoolExecutor(jobs) as pool:
        later = [pool.submit(one, prompt) for prompt in prompts[len(outcomes) :]]
        outcomes += [future.result() for future in later]
    each = iter(outcomes)
    return [[next(each) for _ in chunks] for _, chunks in sessions]


def receipt(index, index_sha, sessions, outcomes, attempts, suffix, declared):
    """What the run took, without any prompt or reply text."""
    return {
        "schema": RECEIPT_SCHEMA,
        "provider": PROVIDER,
        "model": index["model"],
        "indexSha256": index_sha,
        "systemSha256": client.sha(index["system"]),
        "attempts": attempts,
        "retrySuffix": suffix,
        "retryRuleDeclared": declared,
        "newCalls": sum(calls for session in outcomes for _, _, calls in session),
        "sessions": [
            {
                "participant": entry["participant"],
                "session": entry["session"],
                "chunks": [
                    {
                        "chunk": i,
                        "lo": chunk["lo"],
                        "hi": chunk["hi"],
                        "attempts": len(keys),
                        "accepted": ok,
                        "exchanges": keys,
                    }
                    for i, (chunk, (keys, ok, _)) in enumerate(zip(chunks, session))
                ],
            }
            for (entry, chunks), session in zip(sessions, outcomes)
        ],
    }


def arguments(argv):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("export", metavar="EXPORT", help="the study export directory")
    parser.add_argument(
        "cache", metavar="CACHE", help="the directory of recorded replies"
    )
    parser.add_argument(
        "--model",
        required=True,
        help="the model to ask, named exactly; it must be the export's model",
    )
    parser.add_argument(
        "--jobs", type=int, default=4, help="chunks asked at once (default 4)"
    )
    parser.add_argument(
        "--receipt", metavar="FILE", help="write what each chunk took to FILE"
    )
    args = parser.parse_args(argv)
    if args.jobs <= 0:
        parser.error("--jobs must be positive")
    return args


def main(argv, environ=None):
    args = arguments(argv)

    def stop(kind, code, why):
        print(f"{kind}: {why}", file=sys.stderr)
        return code

    routed = client.routing_refusal(os.environ if environ is None else environ)
    if routed:
        return stop("refused", 2, routed)
    try:
        index, index_sha, sessions = load_export(args.export)
        attempts, suffix, declared = retry_rule(index)
        # A retry must be text that can be sent, as each prompt must.
        client.sha(suffix)
    except ExportError as error:
        return stop("refused", 2, error)
    except UnicodeError:
        # A lone surrogate, written as an escape, cannot be hashed or sent.
        return stop("refused", 2, "the export holds text that is not valid Unicode")
    model, system = index["model"], index["system"]
    if args.model != model:
        return stop(
            "refused", 2, f"the export names the model {model}, not {args.model}"
        )
    try:
        os.makedirs(args.cache, exist_ok=True)
        outcomes = run(model, system, sessions, attempts, suffix, args.cache, args.jobs)
    except client.ProtocolFailure as error:
        return stop("failed", 1, error)
    except subprocess.TimeoutExpired:
        return stop("failed", 1, "the client did not answer in time")
    except OSError as error:
        return stop("failed", 1, f"cannot run the client or write the cache ({error})")
    except ValueError as error:
        # Its message could quote what it failed on, so only its kind is said.
        kind = type(error).__name__
        return stop("failed", 1, f"cannot read what the client printed ({kind})")
    doc = receipt(index, index_sha, sessions, outcomes, attempts, suffix, declared)
    if args.receipt:
        try:
            with open(args.receipt, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(doc, indent=1) + "\n")
        except OSError as error:
            return stop("failed", 1, f"cannot write the receipt ({error})")
    chunks = [c for s in doc["sessions"] for c in s["chunks"]]
    failed = 0
    for session in doc["sessions"]:
        for chunk in session["chunks"]:
            if not chunk["accepted"]:
                failed += 1
                print(
                    f"failed chunk: {session['participant']}_{session['session']} "
                    f"chunk {chunk['chunk']} (units {chunk['lo']}-{chunk['hi']}): "
                    f"no reply parsed in {chunk['attempts']} tries",
                    file=sys.stderr,
                )
    print(
        f"sessions={len(sessions)} chunks={len(chunks)} accepted={len(chunks) - failed} "
        f"failed={failed} exchanges={sum(c['attempts'] for c in chunks)} "
        f"calls={doc['newCalls']} model={model}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
