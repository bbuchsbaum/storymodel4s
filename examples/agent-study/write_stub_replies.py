#!/usr/bin/env python3
"""Write the example's recorded replies: hand-written stubs, not model output.

Usage (from the repository root):
    python3 examples/agent-study/write_stub_replies.py CACHE

CACHE is a directory to create; it must not exist. One record is written for each chunk prompt
of `examples/agent-study/export`, under the name and in the format that
`tools/agentmapping/run_export.py` gives a reply it records, so that `run_study.py --offline`
finds a reply for every prompt and starts no client. The answers below were written by hand for
the invented ferry story; no model and no client was run. Each record says so in `cliVersion`
and `note`, and records zero seconds and zero tokens.

`examples/agent-study/cache` is this command's output, and
`tools/test_preview_quickstart.py` checks that it still is, byte for byte.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "tools", "agentmapping"))

import subscription_cli as client  # noqa: E402

EXPORT = os.path.join(HERE, "export")
# (narrative scene, referent scene) per participant and unit; None is "no scene of the source".
# Scenes are the groups of export/source.csv: 1 departure, 2 the crate, 3 arrival.
ANSWERS = {
    "demo01": {1: (1, 1), 2: (1, 1), 3: (2, 2), 4: (2, 2), 5: (3, 3)},
    "demo02": {1: (1, 1), 2: (2, 2), 3: (3, 3), 4: (None, None)},
    "demo03": {1: (1, 1), 2: (1, 1), 3: (3, 3), 4: (3, 3), 5: (None, None)},
}
STUB = "hand-written stub; no client was run"
NOTE = "Hand-written stub reply for the quickstart example; no model was called."


def records(export):
    """{file name: record} for every chunk prompt of the export."""
    with open(os.path.join(export, "index.json"), encoding="utf-8") as handle:
        index = json.load(handle)
    model, system = index["model"], index["system"]
    written = {}
    for entry in index["sessions"]:
        with open(os.path.join(export, entry["file"]), encoding="utf-8") as handle:
            session = json.load(handle)
        answers = ANSWERS[entry["participant"]]
        for chunk in session["chunks"]:
            units = [
                {
                    "u": u,
                    "narrative": answers[u][0],
                    "narrative_film": None,
                    "referent": answers[u][1],
                    "referent_film": None,
                }
                for u in range(chunk["lo"], chunk["hi"] + 1)
            ]
            prompt = chunk["prompt"]
            key = client.cache_key(model, system, prompt)
            written[key + ".json"] = {
                "model": model,
                "cliVersion": STUB,
                "systemSha": client.sha(system),
                "promptSha": client.sha(prompt),
                "seconds": 0.0,
                "usage": {"input_tokens": 0, "output_tokens": 0},
                "modelUsage": [model],
                "note": NOTE,
                "result": json.dumps({"units": units}),
            }
    return written


def main(argv):
    if len(argv) != 1:
        sys.stderr.write("usage: write_stub_replies.py CACHE\n")
        return 2
    cache = argv[0]
    if os.path.lexists(cache):
        sys.stderr.write("refused: CACHE exists\n")
        return 2
    os.makedirs(cache)
    written = records(EXPORT)
    for name, record in sorted(written.items()):
        with open(os.path.join(cache, name), "w", encoding="utf-8") as handle:
            json.dump(record, handle)
            handle.write("\n")
    print(f"records={len(written)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
