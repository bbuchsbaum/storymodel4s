"""Run one versioned cross-film request list via the existing subscription driver.

No call without --live. Each pass has its own cache and pins its input before
the first call. A partial tuning run can resume against the identical list.
Replay reads the recordings offline and refuses missing or mismatched records.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
import os
from pathlib import Path
import re
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import subscription_cli as client  # noqa: E402

SCHEMA = "storymodel4s.agentmapping.cross-film-requests/v1"
RECIPE = "cross-film/v1"
BASE = "prior-scene-reader/v1"
CONSERVATIVE = "cross-film/conservative-v1"
HEX = re.compile("[0-9a-f]{64}")
ERROR = client.ProtocolFailure


def distinct(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def invalid_constant(_):
    raise ValueError("non-finite number")


def parse(text):
    return json.loads(text, object_pairs_hook=distinct, parse_constant=invalid_constant)


def read(path):
    try:
        return parse(path.read_text(encoding="utf-8"))
    except (UnicodeError, ValueError) as e:
        raise ERROR("invalid JSON input") from e


def write(path, value):
    with path.open("x", encoding="utf-8") as fp:
        json.dump(value, fp, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        fp.write("\n")


def key(model, system, prompt, binding):
    return client.sha(
        "\n".join((model, client.sha(system), client.sha(prompt), binding))
    )


def check_requests(doc):
    if (
        not isinstance(doc, dict)
        or doc.get("schema") != SCHEMA
        or doc.get("recipe") not in (RECIPE, BASE, CONSERVATIVE)
        or doc.get("attempts") != client.ATTEMPTS
        or not isinstance(doc.get("requests"), list)
        or not isinstance(doc.get("model"), str)
        or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9._-]*", doc["model"])
        or not isinstance(doc.get("system"), str)
        or not doc["system"].strip()
    ):
        raise ERROR("invalid cross-film request header")
    seen = set()
    for job in doc["requests"]:
        if (
            not isinstance(job, dict)
            or not isinstance(job.get("binding"), str)
            or not HEX.fullmatch(job["binding"])
            or not isinstance(job.get("prompt"), str)
            or not 0 < len(job["prompt"]) <= 400_000
            or not isinstance(job.get("units"), list)
            or not job["units"]
            or not all(
                isinstance(n, int) and not isinstance(n, bool) for n in job["units"]
            )
            or len(set(job["units"])) != len(job["units"])
            or job.get("key")
            != key(doc["model"], doc["system"], job["prompt"], job["binding"])
            or job["key"] in seen
        ):
            raise ERROR("invalid, modified or repeated job")
        seen.add(job["key"])
    return doc


def items(text):
    """Mirror Scala's whole-object parser. Never rewrite quoted row identifiers."""
    # Accept one complete Markdown code block, with no commentary on either side.
    # Split on LF in both languages. In particular U+2028 inside a quote is data.
    text = text.strip(" \t\r\n")
    lines = text.split("\n")
    if (
        len(lines) >= 3
        and lines[0].rstrip("\r") in ("```", "```json")
        and lines[-1] == "```"
    ):
        text = "\n".join(lines[1:-1])
    try:
        obj = parse(text)
    except (ValueError, RecursionError):
        return None
    return (
        obj["units"]
        if isinstance(obj, dict) and isinstance(obj.get("units"), list)
        else None
    )


def check_record(record, model, system, prompt, binding):
    if (
        not isinstance(record, dict)
        or record.get("model") != model
        or record.get("modelUsage") != [model]
        or record.get("systemSha") != client.sha(system)
        or record.get("promptSha") != client.sha(prompt)
        or record.get("binding") != binding
        or not isinstance(record.get("result"), str)
        or type(record.get("seconds")) not in (int, float)
        or not math.isfinite(record["seconds"])
        or record["seconds"] < 0
    ):
        raise ERROR("recording does not match its request")


def reserve(cache, name):
    """Durable before launch. No repeated resumption can reset the transport limit."""
    folder = cache / "attempts"
    folder.mkdir(exist_ok=True)
    for i in range(3):
        path = folder / f"{name}.{i}.start"
        if not path.exists():
            with path.open("x", encoding="utf-8") as fp:
                fp.write(str(time.time_ns()) + "\n")
                fp.flush()
                os.fsync(fp.fileno())
            return i
    raise ERROR("transport attempts exhausted for this request")


def request(doc, job, cache, version=None):
    model, system, binding = doc["model"], doc["system"], job["binding"]
    results = []
    for i in range(client.ATTEMPTS):
        prompt = job["prompt"] + client.suffix(i)
        name = key(model, system, prompt, binding)
        path = cache / f"{name}.json"
        if not path.is_file():
            if version is None:
                raise ERROR(f"missing recording {name}")

            prior = reserve(cache, name)

            def bind(record):
                record["previousAttempts"] = prior
                record["binding"] = binding

            client.call(
                model, prompt, system, cache, version, key=name, check=bind, retries=0
            )
        record = read(path)
        check_record(record, model, system, prompt, binding)
        prior = record.get("previousAttempts")
        if prior is not None:
            history = {p.name for p in (cache / "attempts").glob(f"{name}.*.start")}
            if (
                isinstance(prior, bool)
                or not isinstance(prior, int)
                or not 0 <= prior < 3
                or history != {f"{name}.{i}.start" for i in range(prior + 1)}
            ):
                raise ERROR("attempt ledger differs from the recording")
        results.append((name, record))
        parsed = items(record["result"])
        if parsed is not None:
            return parsed, results
    return None, results


def accounting(records):
    def measure(k):
        xs = [(r.get("usage") or {}).get(k) for r in records]
        return (
            sum(xs)
            if all(
                isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in xs
            )
            else None
        )

    failed = sum(r.get("previousAttempts", 0) for r in records)
    known = {
        "client_seconds": round(math.fsum(r["seconds"] for r in records), 3),
        **{
            k: measure(k)
            for k in (
                "input_tokens",
                "output_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
            )
        },
    }
    return {
        "calls": len(records) + failed,
        "recorded": len(records),
        "prior_transport_failures": failed,
        "usage_complete": failed == 0 and None not in known.values(),
        **{k: None if failed else v for k, v in known.items()},
        **({"successful_calls_only": known} if failed else {}),
    }


def run(path, cache, *, live=False, resume=False, jobs=1):
    if not 1 <= jobs <= 4:
        raise ERROR("jobs must be 1 to 4")
    doc = check_requests(read(path))
    digest = client.sha(path.read_text(encoding="utf-8"))
    marker = cache / "requests.sha256"
    version = None
    if live:
        refusal = client.routing_refusal(os.environ)
        if refusal:
            raise ERROR(refusal)
        if not resume:
            cache.mkdir(parents=True, exist_ok=False)
            with marker.open("x", encoding="utf-8") as fp:
                fp.write(digest + "\n")
    if not marker.is_file() or marker.read_text().strip() != digest:
        raise ERROR("wrong or unreserved request list")
    if live and doc["requests"]:
        version = client.cli_version()
    start = time.monotonic()
    halt = threading.Event()

    def execute(job):
        if halt.is_set():
            raise ERROR("cancelled after earlier failure")
        try:
            return request(doc, job, cache, version)
        except BaseException:
            halt.set()
            raise

    all_results = []
    with ThreadPoolExecutor(jobs) as pool:
        pending = [pool.submit(execute, job) for job in doc["requests"]]
        try:
            for i, future in enumerate(as_completed(pending), 1):
                all_results.append(future.result())
                if live and i % 10 == 0:
                    print(f"verified {i}/{len(pending)} requests", flush=True)
        except BaseException:
            halt.set()
            for fut in pending:
                fut.cancel()
            raise
    records = [r for _, rs in all_results for _, r in rs]
    names = {name for _, rs in all_results for name, _ in rs}
    starts = {p.name.split(".")[0] for p in (cache / "attempts").glob("*.start")}
    if starts != {
        name
        for _, rs in all_results
        for name, record in rs
        if "previousAttempts" in record
    }:
        raise ERROR("orphan or missing invocation ledger")
    if {p.stem for p in cache.glob("*.json")} != names:
        raise ERROR("unexpected recording in pass cache")
    return {
        "requestsSha256": digest,
        "requests": len(all_results),
        "retries": len(records) - len(all_results),
        "unparsable": sum(x is None for x, _ in all_results),
        "elapsed_seconds": round(time.monotonic() - start, 2),
        "mode": "live" if live else "replay",
        **({"resumed": resume} if live else {}),
        **accounting(records),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("requests", type=Path)
    p.add_argument("cache", type=Path)
    p.add_argument("--live", action="store_true")
    p.add_argument(
        "--resume",
        action="store_true",
        help="resume an interrupted development pass with matching input",
    )
    p.add_argument("--jobs", type=int, default=1)
    args = p.parse_args()
    os.umask(0o077)
    try:
        print(
            json.dumps(
                run(
                    args.requests,
                    args.cache,
                    live=args.live,
                    resume=args.resume,
                    jobs=args.jobs,
                ),
                sort_keys=True,
            )
        )
    except Exception as exc:
        # Command exceptions can hold the system prompt. Never echo subprocess arguments or output.
        reason = str(exc) if isinstance(exc, ERROR) else type(exc).__name__
        print(f"refused: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
