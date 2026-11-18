#!/usr/bin/env python3
"""Capture exact parser wire bytes emitted by ParserReplayJvmEvidence from an sbt log."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


SCHEMAS = {
    "storymodel4s.parser.request/v1": "request.json",
    "storymodel4s.parser.result/v2": "result.json",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("log", type=Path)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent)
    args = parser.parse_args()

    found: dict[str, bytes] = {}
    for raw_line in args.log.read_bytes().splitlines():
        line = raw_line.removeprefix(b"[info] ")
        if not line.startswith(b'{"schema":"storymodel4s.parser.'):
            continue
        decoded = json.loads(line)
        schema = decoded.get("schema")
        if schema not in SCHEMAS:
            continue
        if schema in found:
            raise SystemExit(f"duplicate emitted {schema}")
        found[schema] = line

    if set(found) != set(SCHEMAS):
        missing = sorted(set(SCHEMAS) - set(found))
        raise SystemExit(f"missing emitted parser schema(s): {', '.join(missing)}")

    for schema, filename in SCHEMAS.items():
        (args.out / filename).write_bytes(found[schema])


if __name__ == "__main__":
    main()
