"""Direct Messages transport for exported prompts. No CLI, redirects or HTTP retries.

The v1 profile fixes the endpoint, API version, token limit and one user message.
Changing that contract requires another provider identity in both readers.
"""
import contextlib
import http.client
import json
import os
from pathlib import Path
import tempfile
import time

from subscription_cli import ProtocolFailure, sha

PROVIDER = "anthropic-messages-v1"
API_VERSION = "2026-10-21"
MAX_TOKENS = 8192
MAX_BYTES = 16 * 1024 * 1024
MARKERS = frozenset(("provider", "apiVersion", "maxTokens", "stopReason", "responseText"))


class MissingKey(ValueError):
    """No authorization for the first missing exchange."""


def key_from_hashes(model, system_hash, prompt_hash):
    return sha(json.dumps([PROVIDER, API_VERSION, MAX_TOKENS, model, system_hash, prompt_hash]))


def cache_key(model, system, prompt):
    return key_from_hashes(model, sha(system), sha(prompt))


def metadata_error(record):
    """The same profile that HarnessCacheImport admits. Common fields are checked separately."""
    if (record.get("provider") != PROVIDER or record.get("apiVersion") != API_VERSION
            or type(record.get("maxTokens")) is not int or record["maxTokens"] != MAX_TOKENS
            or record.get("stopReason") != "end_turn"
            or record.get("modelUsage") != [record.get("model")]
            or "cliVersion" in record or "result" in record):
        return "the recorded provider, profile, model or stop reason differs"
    text = record.get("responseText")
    if not isinstance(text, str) or not text.strip():
        return "the recorded reply is empty"
    try:
        text.encode("utf-8")
    except UnicodeError:
        return "the recorded reply is not valid Unicode"
    if isinstance(record.get("usage"), dict) and "cache_read_input_tokens" in record["usage"]:
        value = record["usage"]["cache_read_input_tokens"]
        if type(value) is not int or not 0 <= value < 2**63:
            return "invalid cache token count"
    return None


def distinct(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate field")
    return obj


def invalid(_):
    raise ValueError("non-finite number")


def decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=distinct, parse_constant=invalid)


def authorize(environ):
    """Return an in-process sender only when an unrecorded exchange needs one."""
    key = environ.get("ANTHROPIC_API_KEY", "")
    if not key or any(not 33 <= ord(c) <= 126 for c in key):
        raise MissingKey("set ANTHROPIC_API_KEY through a secret manager to use the Messages API")

    def send(model, system, prompt):
        body = json.dumps(dict(model=model, system=system, max_tokens=MAX_TOKENS,
                               messages=[dict(role="user", content=prompt)], stream=False))
        headers = {"Content-Type": "application/json", "anthropic-version": API_VERSION,
                   "Authorization": "Bearer " + key}
        try:
            with contextlib.closing(
                http.client.HTTPSConnection("api.anthropic.com", timeout=600)
            ) as connection:
                connection.request("POST", "/v1/messages", body.encode("utf-8"), headers)
                response = connection.getresponse()
                if response.status != 200:
                    raise ProtocolFailure(f"Messages API returned HTTP {response.status}")
                raw = response.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES:
                    raise ProtocolFailure("Messages API reply exceeds the size limit")
                return decode(raw)
        except (http.client.HTTPException, OSError, ValueError, RecursionError):
            # Provider errors can contain the original text, URLs or authorization headers.
            raise ProtocolFailure("Messages API request failed or returned invalid JSON") from None

    return send


def recording(doc, model, system, prompt, seconds):
    if (not isinstance(doc, dict) or doc.get("type") != "message" or doc.get("role") != "assistant"
            or doc.get("model") != model or doc.get("stop_reason") != "end_turn"
            or not isinstance(doc.get("usage"), dict) or not isinstance(doc.get("content"), list)):
        raise ProtocolFailure("Messages API reply is incomplete or from another model")
    # Never persist reasoning, tools, arbitrary response metadata or error bodies.
    blocks = doc["content"]
    if any(not isinstance(b, dict) or b.get("type") not in ("text", "thinking", "redacted_thinking")
           for b in blocks):
        raise ProtocolFailure("unexpected Messages API content")
    texts = [b.get("text") for b in blocks if b["type"] == "text"]
    if len(texts) != 1:
        raise ProtocolFailure("expected one Messages API text block")
    counts = ("input_tokens", "output_tokens", "cache_read_input_tokens")
    return dict(provider=PROVIDER, apiVersion=API_VERSION, maxTokens=MAX_TOKENS,
                model=model, modelUsage=[doc["model"]], stopReason=doc["stop_reason"],
                systemSha=sha(system), promptSha=sha(prompt), seconds=seconds,
                usage={k: doc["usage"][k] for k in counts if k in doc["usage"]},
                responseText=texts[0])


def call(model, prompt, system, cache_dir, sender, *, check):
    """A missing read-only entry can never create a connection, even if a file disappears."""
    path = Path(cache_dir) / (cache_key(model, system, prompt) + ".json")
    if path.is_symlink():
        raise ProtocolFailure("redirected Messages cache entry")
    if path.exists():
        if sender is not None:
            raise ProtocolFailure("Messages recording changed during a concurrent run")
        try:
            return decode(path.read_bytes())
        except (ValueError, RecursionError):
            raise ProtocolFailure("invalid Messages cache entry") from None
    if sender is None:
        raise ProtocolFailure("Messages recording disappeared during replay")
    # Lock before sending. An uncertain delivery must never silently charge a second time.
    pending = path.with_suffix(".pending")
    try:
        pending.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        raise ProtocolFailure(f"check uncertain delivery before retrying {pending.name}") from None
    if path.exists():
        pending.unlink()
        raise ProtocolFailure("Messages recording changed during a concurrent run")
    started = time.monotonic()
    doc = sender(model, system, prompt)
    record = recording(doc, model, system, prompt, round(time.monotonic() - started, 3))
    check(record)
    with tempfile.NamedTemporaryFile(dir=cache_dir, delete=False) as handle:
        partial = Path(handle.name)
        try:
            handle.write(json.dumps(record).encode("utf-8"))
            handle.close()
            os.replace(partial, path)
        finally:
            partial.unlink(missing_ok=True)
    pending.unlink()
    return record
